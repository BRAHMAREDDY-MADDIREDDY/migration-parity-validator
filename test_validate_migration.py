import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from validate_migration import BASE, COLUMNS, ContractError, audit

HEADER = ",".join(COLUMNS) + "\n"


class MigrationParityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)

    def fixture(self, name, rows, header=HEADER):
        path = self.directory / name
        path.write_text(header + "".join(row + "\n" for row in rows), encoding="utf-8")
        return path

    def cli(self, source, target):
        return subprocess.run(
            [sys.executable, str(BASE / "validate_migration.py"),
             "--source", str(source), "--target", str(target)],
            capture_output=True, text=True, check=False,
        )

    def test_clean_snapshot_can_be_reordered(self):
        report = audit(BASE / "data/source.csv", BASE / "data/target_clean.csv")
        self.assertEqual(report["verdict"], "PASS")
        self.assertTrue(all(report["checks"].values()))
        self.assertEqual(report["totals"]["target"], {"rows": 6, "amount_cents": 27698})
        self.assertEqual(report["aggregation"]["groups_compared"], 5)

    def test_faulty_fixture_reports_exact_issues(self):
        report = audit(BASE / "data/source.csv", BASE / "data/target_faulty.csv")
        self.assertEqual(report["verdict"], "FAIL")
        keys = report["row_comparison"]
        self.assertEqual(keys["duplicates"]["target"], [{"order_id": "ORD-1001", "rows": 2}])
        self.assertEqual(keys["missing_in_target"], ["ORD-1006"])
        self.assertEqual(keys["extra_in_target"], ["ORD-9999"])
        self.assertEqual(keys["skipped_ambiguous_shared_keys"], ["ORD-1001"])
        self.assertEqual(keys["changed_unique_keys"], [
            {"order_id": "ORD-1002", "fields": {
                "status": {"source": "REFUNDED", "target": "BOOKED"}}},
            {"order_id": "ORD-1005", "fields": {
                "amount_cents": {"source": 7800, "target": 7600}}}
        ])
        self.assertEqual(report["totals"]["target"], {"rows": 7, "amount_cents": 28997})
        self.assertEqual([x["delta_target_minus_source"] for x in report["aggregation"]["mismatches"]],
                         [{"rows": 1, "amount_cents": 1499}, {"rows": 0, "amount_cents": -200}])

    def test_compensating_amount_errors_pass_totals_but_fail_keys(self):
        source = self.fixture("source.csv", [
            "A,2027-01,FR,BOOKED,100", "B,2027-01,FR,BOOKED,200"])
        target = self.fixture("target.csv", [
            "B,2027-01,FR,BOOKED,190", "A,2027-01,FR,BOOKED,110"])
        report = audit(source, target)
        self.assertTrue(report["checks"]["identical_global_totals"])
        self.assertTrue(report["checks"]["identical_group_totals"])
        self.assertFalse(report["checks"]["identical_unique_key_values"])
        self.assertEqual(report["verdict"], "FAIL")

    def test_identical_duplicate_snapshots_still_fail_grain(self):
        rows = ["A,2027-01,FR,BOOKED,100"] * 2
        report = audit(self.fixture("source.csv", rows), self.fixture("target.csv", rows))
        self.assertTrue(report["checks"]["identical_keysets"])
        self.assertTrue(report["checks"]["identical_group_totals"])
        self.assertFalse(report["checks"]["unique_source_grain"])
        self.assertFalse(report["checks"]["unique_target_grain"])
        self.assertEqual(report["row_comparison"]["comparable_shared_keys"], 0)
        self.assertEqual(report["row_comparison"]["skipped_ambiguous_shared_keys"], ["A"])
        self.assertEqual(report["verdict"], "FAIL")

    def test_market_shift_keeps_global_total_but_breaks_groups(self):
        report = audit(
            self.fixture("source.csv", ["A,2027-01,FR,BOOKED,100"]),
            self.fixture("target.csv", ["A,2027-01,DE,BOOKED,100"]))
        self.assertTrue(report["checks"]["identical_global_totals"])
        self.assertFalse(report["checks"]["identical_group_totals"])
        self.assertEqual([x["market"] for x in report["aggregation"]["mismatches"]], ["DE", "FR"])
        self.assertEqual(report["verdict"], "FAIL")

    def test_equal_totals_and_key_count_do_not_hide_missing_extra(self):
        report = audit(
            self.fixture("source.csv", ["A,2027-01,FR,BOOKED,100"]),
            self.fixture("target.csv", ["B,2027-01,FR,BOOKED,100"]))
        self.assertTrue(report["checks"]["identical_global_totals"])
        self.assertTrue(report["checks"]["identical_group_totals"])
        self.assertEqual(report["row_comparison"]["missing_in_target"], ["A"])
        self.assertEqual(report["row_comparison"]["extra_in_target"], ["B"])
        self.assertEqual(report["verdict"], "FAIL")

    def test_empty_source_is_an_input_error(self):
        empty = self.fixture("empty.csv", [])
        with self.assertRaisesRegex(ContractError, "source snapshot contains no data"):
            audit(empty, empty)

    def test_empty_target_is_a_real_parity_failure(self):
        report = audit(self.fixture("source.csv", ["A,2027-01,FR,BOOKED,100"]),
                       self.fixture("target.csv", []))
        self.assertEqual(report["row_comparison"]["missing_in_target"], ["A"])
        self.assertEqual(report["verdict"], "FAIL")

    def test_schema_mismatch_is_not_silently_coerced(self):
        source = self.fixture("source.csv", ["A,2027-01,FR,BOOKED,100"])
        swapped = self.fixture("target.csv", [], "order_id,billing_month,status,market,amount_cents\n")
        with self.assertRaisesRegex(ContractError, "expected header"):
            audit(source, swapped)

    def test_bad_values_and_row_shapes(self):
        source = self.fixture("source.csv", ["A,2027-01,FR,BOOKED,100"])
        for bad in [
            "B,2027-13,FR,BOOKED,100", "B,0000-01,FR,BOOKED,100",
            "B,2027-01,fr,BOOKED,100", "B,2027-01,FR,UNKNOWN,100",
            "B,2027-01,FR,BOOKED,1.25", "B,2027-01,FR,BOOKED,-100",
            "B,2027-01,FR,BOOKED,100,extra", "B,2027-01,FR,BOOKED",
            " B,2027-01,FR,BOOKED,100", "",
        ]:
            with self.subTest(bad=bad):
                with self.assertRaises(ContractError):
                    audit(source, self.fixture("bad.csv", [bad]))

    def test_cli_exit_codes_and_json_diagnostics(self):
        source = BASE / "data/source.csv"
        clean = self.cli(source, BASE / "data/target_clean.csv")
        faulty = self.cli(source, BASE / "data/target_faulty.csv")
        malformed = self.cli(source, self.fixture("bad.csv", ["B,2027-02,FR,BOOKED,1.23"]))
        self.assertEqual(clean.returncode, 0)
        self.assertEqual(json.loads(clean.stdout)["verdict"], "PASS")
        self.assertEqual(faulty.returncode, 1)
        self.assertEqual(json.loads(faulty.stdout)["verdict"], "FAIL")
        self.assertEqual(malformed.returncode, 2)
        self.assertEqual(malformed.stdout, "")
        self.assertIn("input error:", malformed.stderr)

    def test_repeat_runs_are_byte_identical(self):
        source = BASE / "data/source.csv"
        target = BASE / "data/target_faulty.csv"
        self.assertEqual(self.cli(source, target).stdout, self.cli(source, target).stdout)


if __name__ == "__main__":
    unittest.main()
