"""Tests with explicit expected outputs (Think -> Predict -> Test).

Run from the project root:  python -m unittest discover -s tests -v
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from budget_manager import cli, storage  # noqa: E402
from budget_manager.services import BudgetService  # noqa: E402
from budget_manager.storage import StorageError  # noqa: E402
from budget_manager.validation import ValidationError  # noqa: E402

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def raw(**overrides):
    base = {"date": "2026-09-04", "kind": "expense", "category": "food", "amount": "18.50"}
    base.update(overrides)
    return base


class NormalCases(unittest.TestCase):
    def test_add_assigns_id_and_defaults_currency(self):
        service = BudgetService()
        t = service.add(raw())
        self.assertEqual(
            t.to_dict(),
            {"id": "T001", "date": "2026-09-04", "kind": "expense",
             "category": "food", "amount": 18.5, "currency": "EUR"},
        )

    def test_summary_balance_and_category_breakdown(self):
        service = BudgetService()
        service.add(raw(kind="income", category="salary", amount="100"))
        service.add(raw(amount="18.50"))
        service.add(raw(amount="1.50"))
        self.assertEqual(
            service.summary(),
            {"EUR": {"income": 100.0, "expense": 20.0, "balance": 80.0,
                     "expense_by_category": {"food": 20.0}}},
        )

    def test_currencies_are_never_mixed(self):
        service = BudgetService()
        service.add(raw(amount="10"))
        service.add(raw(amount="10", currency="usd"))
        self.assertEqual(set(service.summary()), {"EUR", "USD"})


class BoundaryCases(unittest.TestCase):
    def assertRejected(self, expected_text, **overrides):
        with self.assertRaises(ValidationError) as ctx:
            BudgetService().add(raw(**overrides))
        self.assertIn(expected_text, str(ctx.exception))

    def test_negative_zero_and_too_precise_amounts_rejected(self):
        self.assertRejected("amount must be > 0", amount="-5")
        self.assertRejected("amount must be > 0", amount="0")
        self.assertRejected("at most 2 decimal places", amount="10.505")

    def test_non_numeric_and_non_finite_amounts_rejected(self):
        self.assertRejected("must be a number", amount="abc")
        self.assertRejected("finite", amount="nan")
        self.assertRejected("finite", amount="inf")

    def test_unknown_category_kind_currency_rejected_with_allowed_values(self):
        self.assertRejected("category must be one of", category="pets")
        self.assertRejected("kind must be one of", kind="spend")
        self.assertRejected("currency must be one of", currency="JPY")

    def test_bad_dates_rejected(self):
        self.assertRejected("YYYY-MM-DD", date="04/09/2026")
        self.assertRejected("YYYY-MM-DD", date="20260904")
        self.assertRejected("not a real calendar date", date="2026-02-30")

    def test_missing_field_rejected(self):
        self.assertRejected("amount is required", amount="")

    def test_whitespace_and_case_are_normalised_but_nothing_else(self):
        t = BudgetService().add(raw(category="  Food ", kind="EXPENSE"))
        self.assertEqual((t.category, t.kind), ("food", "expense"))


class ImportCases(unittest.TestCase):
    def test_valid_sample_csv_imports_everything(self):
        service = BudgetService()
        added, errors = service.import_rows(storage.read_csv_rows(DATA_DIR / "sample_transactions.csv"))
        self.assertEqual((len(added), errors), (5, []))

    def test_invalid_csv_reports_every_bad_row_and_adds_nothing(self):
        service = BudgetService()
        added, errors = service.import_rows(storage.read_csv_rows(DATA_DIR / "invalid_transactions.csv"))
        self.assertEqual(added, [])
        self.assertEqual(service.all(), [])
        # Row 2 (first data row) is valid; rows 3-10 are each invalid.
        self.assertEqual(len(errors), 8)
        self.assertTrue(errors[0].startswith("Row 3: amount must be > 0"))


class PersistenceCases(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "budget.json"

    def test_save_load_round_trip(self):
        service = BudgetService()
        service.add(raw())
        service.add(raw(kind="income", category="salary", amount="2000"))
        storage.save_transactions(self.path, service.all())
        self.assertEqual(storage.load_transactions(self.path), service.all())

    def test_missing_file_means_empty(self):
        self.assertEqual(storage.load_transactions(self.path), [])

    def test_corrupt_file_gives_clear_error(self):
        self.path.write_text("{not json")
        with self.assertRaises(StorageError) as ctx:
            storage.load_transactions(self.path)
        self.assertIn("not valid JSON", str(ctx.exception))

    def test_invalid_record_in_file_names_its_position(self):
        self.path.write_text(json.dumps([{"id": "T001", "date": "2026-09-04", "kind": "expense",
                                          "category": "food", "amount": -1, "currency": "EUR"}]))
        with self.assertRaises(StorageError) as ctx:
            storage.load_transactions(self.path)
        self.assertIn("record 1: amount must be > 0", str(ctx.exception))

    def test_backup_refuses_to_overwrite(self):
        target = Path(self.tmp.name) / "backup.json"
        storage.backup(target, [])
        with self.assertRaises(StorageError):
            storage.backup(target, [])


class UndoCases(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = os.path.join(self.tmp.name, "budget.json")

    def run_cli(self, *args):
        return cli.main(["--data", self.data, *args])

    def test_undo_updates_file_and_survives_reload(self):
        self.run_cli("add", "--date", "2026-09-01", "--kind", "expense", "--category", "food", "--amount", "5")
        self.run_cli("add", "--date", "2026-09-02", "--kind", "expense", "--category", "rent", "--amount", "7")
        self.assertEqual(self.run_cli("undo"), 0)
        # A fresh load (as after a crash/restart) must show only the first one.
        remaining = storage.load_transactions(self.data)
        self.assertEqual([t.id for t in remaining], ["T001"])

    def test_undo_on_empty_is_harmless(self):
        self.assertEqual(self.run_cli("undo"), 0)
        self.assertFalse(os.path.exists(self.data))

    def test_failed_add_leaves_file_untouched(self):
        self.run_cli("add", "--date", "2026-09-01", "--kind", "expense", "--category", "food", "--amount", "5")
        before = Path(self.data).read_text()
        self.assertEqual(self.run_cli("add", "--date", "2026-09-01", "--kind", "expense",
                                      "--category", "food", "--amount", "-5"), 1)
        self.assertEqual(Path(self.data).read_text(), before)


if __name__ == "__main__":
    unittest.main()
