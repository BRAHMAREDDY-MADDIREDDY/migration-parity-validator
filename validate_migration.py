"""Audit two typed synthetic order snapshots before a data-platform cutover."""

import argparse
import csv
import json
from pathlib import Path
import re
import sqlite3
import sys

BASE = Path(__file__).resolve().parent
COLUMNS = ("order_id", "billing_month", "market", "status", "amount_cents")
ORDER_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
MONTH = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")
MARKET = re.compile(r"[A-Z]{2}")
STATUS = {"BOOKED", "CANCELLED", "REFUNDED"}
AMOUNT = re.compile(r"[0-9]{1,12}")
TABLES = {"source", "target"}


class ContractError(ValueError):
    """The snapshot is unreadable or cannot satisfy the input contract."""


def parse_snapshot(path):
    """Yield typed rows after a strict schema and domain check."""
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        if tuple(next(reader, ())) != COLUMNS:
            raise ContractError(f"{path.name}: expected header {','.join(COLUMNS)}")
        for row in reader:
            location = f"{path.name}:{reader.line_num}"
            if len(row) != len(COLUMNS) or any(not cell or cell != cell.strip() for cell in row):
                raise ContractError(f"{location}: missing, extra or whitespace-padded field")
            order_id, month, market, status, cents = row
            if ORDER_ID.fullmatch(order_id) is None:
                raise ContractError(f"{location}: invalid order_id")
            if MONTH.fullmatch(month) is None or month.startswith("0000"):
                raise ContractError(f"{location}: invalid billing_month")
            if MARKET.fullmatch(market) is None:
                raise ContractError(f"{location}: market must be two uppercase letters")
            if status not in STATUS:
                raise ContractError(f"{location}: invalid status")
            if AMOUNT.fullmatch(cents) is None:
                raise ContractError(f"{location}: expected 1–12 digits of integer cents")
            yield order_id, month, market, status, int(cents)


def stage(db, table, path):
    # Table names are fixed by the caller; values from CSV use bound parameters.
    if table not in TABLES:
        raise ValueError("unexpected staging table")
    db.execute(f"""CREATE TABLE {table} (
        order_id TEXT NOT NULL, billing_month TEXT NOT NULL,
        market TEXT NOT NULL, status TEXT NOT NULL, amount_cents INTEGER NOT NULL
    )""")
    # No PK at the staging layer: keep duplicates as evidence rather than drop them.
    db.executemany(f"INSERT INTO {table} VALUES (?, ?, ?, ?, ?)", parse_snapshot(path))
    db.execute(f"CREATE INDEX idx_{table}_order ON {table}(order_id)")


def inventory(db, table):
    """Use SQL to find key multiplicity, raw row totals and business-grain totals."""
    if table not in TABLES:
        raise ValueError("unexpected staging table")
    counts = dict(db.execute(
        f"SELECT order_id, COUNT(*) FROM {table} GROUP BY order_id"
    ))
    total = db.execute(
        f"SELECT COUNT(*), COALESCE(SUM(amount_cents), 0) FROM {table}"
    ).fetchone()
    groups = {
        (month, market): {"rows": rows, "amount_cents": amount}
        for month, market, rows, amount in db.execute(
            f"""SELECT billing_month, market, COUNT(*), SUM(amount_cents)
            FROM {table} GROUP BY billing_month, market"""
        )
    }
    return counts, {"rows": total[0], "amount_cents": total[1]}, groups


def unique_values(db, table):
    """Only compare attributes at keys whose cardinality is exactly one."""
    if table not in TABLES:
        raise ValueError("unexpected staging table")
    return {
        row[0]: dict(zip(COLUMNS[1:], row[1:]))
        for row in db.execute(
            f"""SELECT s.* FROM {table} s JOIN (
                SELECT order_id FROM {table} GROUP BY order_id HAVING COUNT(*) = 1
            ) u ON s.order_id = u.order_id"""
        )
    }


def audit(source, target):
    """Return a deterministic JSON-compatible report of schema/grain and parity."""
    db = sqlite3.connect(":memory:")
    try:
        stage(db, "source", source)
        stage(db, "target", target)
        source_counts, source_total, source_groups = inventory(db, "source")
        target_counts, target_total, target_groups = inventory(db, "target")
        if not source_counts:
            raise ContractError("source snapshot contains no data; refusing a vacuous pass")
        source_keys, target_keys = set(source_counts), set(target_counts)
        duplicates = {
            label: [
                {"order_id": key, "rows": count}
                for key, count in sorted(counts.items()) if count > 1
            ]
            for label, counts in [("source", source_counts), ("target", target_counts)]
        }
        missing = sorted(source_keys - target_keys)
        extra = sorted(target_keys - source_keys)
        shared = source_keys & target_keys
        comparable = sorted(
            key for key in shared if source_counts[key] == target_counts[key] == 1
        )
        source_values, target_values = unique_values(db, "source"), unique_values(db, "target")
        changed = []
        for key in comparable:
            fields = {
                name: {"source": source_values[key][name], "target": target_values[key][name]}
                for name in COLUMNS[1:]
                if source_values[key][name] != target_values[key][name]
            }
            if fields:
                changed.append({"order_id": key, "fields": fields})

        zero = {"rows": 0, "amount_cents": 0}
        aggregate_mismatches = []
        all_groups = sorted(set(source_groups) | set(target_groups))
        for month, market in all_groups:
            a = source_groups.get((month, market), zero)
            b = target_groups.get((month, market), zero)
            if a != b:
                aggregate_mismatches.append({
                    "billing_month": month, "market": market,
                    "source": a, "target": b,
                    "delta_target_minus_source": {
                        name: b[name] - a[name] for name in zero
                    }
                })

        checks = {
            "unique_source_grain": not duplicates["source"],
            "unique_target_grain": not duplicates["target"],
            "identical_keysets": not missing and not extra,
            "identical_unique_key_values": not changed,
            "identical_global_totals": source_total == target_total,
            "identical_group_totals": not aggregate_mismatches,
        }
        # Duplicated shared keys are explicitly excluded from the attribute
        # comparison; their failing grain checks still block an overall pass.
        return {
            "verdict": "PASS" if all(checks.values()) else "FAIL",
            "checks": checks,
            "totals": {"source": source_total, "target": target_total},
            "key_counts": {"source": len(source_keys), "target": len(target_keys)},
            "row_comparison": {
                "comparable_shared_keys": len(comparable),
                "skipped_ambiguous_shared_keys": sorted(shared - set(comparable)),
                "duplicates": duplicates,
                "missing_in_target": missing,
                "extra_in_target": extra,
                "changed_unique_keys": changed,
            },
            "aggregation": {
                "grain": ["billing_month", "market"],
                "groups_compared": len(all_groups),
                "mismatches": aggregate_mismatches,
            },
        }
    finally:
        db.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=BASE / "data/source.csv")
    parser.add_argument("--target", type=Path, default=BASE / "data/target_clean.csv")
    args = parser.parse_args(argv)
    try:
        report = audit(args.source, args.target)
    except (OSError, UnicodeError, csv.Error, ContractError, sqlite3.Error) as exc:
        print(f"input error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
