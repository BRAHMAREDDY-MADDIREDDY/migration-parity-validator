# Data-platform migration parity validator

[![Python tests](https://github.com/BRAHMAREDDY-MADDIREDDY/migration-parity-validator/workflows/Python%20tests/badge.svg?branch=main&event=push)](https://github.com/BRAHMAREDDY-MADDIREDDY/migration-parity-validator/actions/workflows/tests.yml)

**A reproducible data engineering portfolio prototype** for validating a source-to-target warehouse migration before cutover. It uses Python and in-memory SQLite, not a live cloud warehouse. All included orders, markets, and amounts are invented fixtures. There is no employer data, affiliation, or production performance claim.

**Provenance:** This learning prototype was implemented with AI assistance for Brahma Reddy Maddireddy's portfolio and practice. It is not a claim of independent implementation or professional deployment.

## What it solves

A warehouse migration can appear successful if the record count and total amount agree, even when individual rows are wrong. This validator checks both the business grain and row-level values, then compares aggregate controls independently. A passing result requires all six parity checks to pass after input validation.

```text
source.csv ───┐
              ├── strict input contract ── SQLite staging (keeps duplicates)
target.csv ───┘                                │
                                    ┌──────────┼──────────┐
                                    grain      keys/rows  totals by month + market
                                    └──────────┼──────────┘
                                           JSON + exit code
```

## Run locally

Requires Python 3.9+ with its standard-library SQLite module; no third-party packages.

```bash
python3 validate_migration.py
python3 validate_migration.py --source data/source.csv --target data/target_faulty.csv
python3 -m unittest discover -v
```

The first command compares the original synthetic extract with a deliberately reordered but identical target. The second runs a faulty migration example. Use the same CLI with your own **authorized synthetic** input matching the contract. The report goes to stdout, so redirect it when useful:

```bash
python3 validate_migration.py --target data/target_faulty.csv > report.json
# A valid but mismatching input returns 1 (not an input-format error).
```

| Exit code | Meaning |
|---|---|
| 0 | PASS: both snapshots meet the input contract and all checks agree. |
| 1 | FAIL: valid snapshots, but one or more parity controls disagree. |
| 2 | Input or database error: no partial report is emitted; diagnostic on stderr. |

## Input contract

Exact UTF-8 CSV header and field order:

```csv
order_id,billing_month,market,status,amount_cents
ORD-1001,2027-01,FR,BOOKED,1299
```

- **Grain:** one row per order ID in each snapshot. An ID is 1–64 ASCII letters, digits, underscores or hyphens, beginning with a letter or digit.
- **Month:** YYYY-MM with years 0001–9999 and months 01–12. A market is two uppercase ASCII letters (not checked against an external market registry).
- **Status:** BOOKED, CANCELLED or REFUNDED. Amount is a nonnegative integer in cents, one to twelve ASCII digits. Integers are compared as numeric values, so leading zeros in amounts do not affect parity. No inferred tax, refund or currency conversion semantics.
- No missing, extra or whitespace-padded fields, blank rows, alternative headers or silently inferred types. A header-only source is rejected rather than giving a vacuous pass; a header-only target is compared and fails when the source has keys.

## Controls and exact fixture results

| Control | Why it matters |
|---|---|
| Source and target key multiplicity | Prevents an ambiguous one-to-many comparison or a false pass with identical duplicates on both sides. |
| Exact key sets | Identifies missing and extra orders. |
| Values at comparable keys | Reports the individual changed fields; never picks an arbitrary duplicate row as the truth. |
| Global row and amount totals | Provides a simple high-level control. |
| Count and amount totals by billing month and market | Reveals redistribution that can leave global totals unchanged. |

**Clean fixture:** 6 rows and 27,698 cents on each side; all six checks pass, 5 month-market groups compared.

**Faulty fixture:** source 6 rows / 27,698 cents; target 7 rows / 28,997 cents. It reports:

- duplicate target order `ORD-1001` (two rows); value comparison is skipped for this ambiguous key;
- missing `ORD-1006` and extra `ORD-9999`;
- `ORD-1002` status REFUNDED → BOOKED and `ORD-1005` amount 7,800 → 7,600 cents;
- two group mismatches: January FR +1 row / +1,499 cents, February DE 0 rows / -200 cents.

The NL group total still matches, although an order ID was replaced. This illustrates why matching aggregates are not proof of row-level parity. Row and group diagnostics are sorted and reports use no timestamps; repeated runs on the same fixtures are byte-identical.

## Design choices

`validate_migration.py` stages all rows, with bound parameters and fixed table names. It uses SQL GROUP BY and HAVING COUNT(*) to count duplicate order IDs and to select only uniquely identified records for attribute comparison. That avoids joining one-to-many records and hiding duplicate errors. Counts and integer-cent sums are computed on the raw staged rows; Python compares both sides' key sets and groups, and produces machine-readable diagnostics. Source and target files are never modified.

## Test coverage

The suite verifies clean and faulty snapshots, row reordering, exact evidence, compensating amount errors with matching aggregate totals, equal-magnitude missing and extra orders, identical duplicate snapshots on both sides, a market move with matching global totals, empty inputs, malformed schema and values, deterministic output, and CLI exit codes.

GitHub Actions is configured for Python 3.11 and 3.12. To reproduce the results, run the suite locally rather than relying on the badge alone.

## Interview practice

1. **Why is matching revenue insufficient?** Two errors can offset each other. Validate grain, compare unique keys and individual values, then reconcile groups independently.
2. **What if one key is duplicated?** Investigate lineage and source extraction first. Report duplication instead of selecting whichever row happens to appear first.
3. **How would you adapt it to Spark and a warehouse cutover?** Agree with business owners on the immutable snapshot cutoff, grain, dimensions and decimal/money semantics. Stage typed DataFrames, test uniqueness with distributed group-by, compare keys with anti-joins, compare attributes with null-safe equality, and reconcile partition totals. Review exception samples and accepted semantic differences before sign-off. Partitioning/skew, file counts and incremental validation need testing on representative authorized data.
4. **What was actually built?** A small, AI-assisted prototype running on synthetic files; it demonstrates controls and tradeoffs, not production Spark/Databricks experience. Run, inspect, and explain it before using it as an interview example.

## Limits

This is intentionally small: in-memory SQLite, fixed schema, full snapshots, no external database connection, no schema mapping or lineage catalog, no multi-currency conversion, no tolerance rules, no distributed execution, and no real cutover decision. Currency semantics and source extraction completeness must be validated independently. Real migration diagnostics can expose sensitive business keys and attributes, so never publish real report outputs unredacted. Very large integer sums outside SQLite's supported range fail closed as database errors; the demo is not a scaling benchmark.

Résumé de la démarche : contrôler le grain, comparer les identifiants et attributs ligne par ligne, puis réconcilier les totaux par mois et marché avant toute bascule. Données synthétiques, projet assisté par IA, pas d'utilisation en production.
