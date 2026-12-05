"""Release 2 tests: pandas analysis with explicit expected results.

Run from the project root:  python -m unittest discover -s tests -v
Expected numbers were worked out by hand from data/transactions_r2.csv.
"""

import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from budget_manager import analysis, cli  # noqa: E402
from budget_manager.analysis import AnalysisError  # noqa: E402

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
GOOD = DATA_DIR / "transactions_r2.csv"
BAD = DATA_DIR / "transactions_invalid_r2.csv"
HEADER = "id,date,kind,category,amount,currency\n"


def valid_from(path):
    valid, _ = analysis.validate(analysis.load_csv(path))
    return valid


class TempDirCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def write_csv(self, text, name="in.csv"):
        path = self.dir / name
        path.write_text(text)
        return path


class NormalCases(unittest.TestCase):
    def test_sample_file_is_fully_valid_and_large_enough(self):
        raw = analysis.load_csv(GOOD)
        valid, invalid = analysis.validate(raw)
        self.assertEqual((len(raw), len(valid), len(invalid)), (23, 23, 0))

    def test_overview_per_currency_is_never_mixed(self):
        result = analysis.overview(valid_from(GOOD)).set_index("currency")
        # EUR: income 2100+120+2100 = 4320; expenses 1071 (Sep) + 1134 (Oct) = 2205
        self.assertEqual(result.loc["EUR"].to_dict(),
                         {"transactions": 20, "income": 4320.0, "expenses": 2205.0, "balance": 2115.0})
        # USD: income 200; expenses 35 + 60 = 95
        self.assertEqual(result.loc["USD"].to_dict(),
                         {"transactions": 3, "income": 200.0, "expenses": 95.0, "balance": 105.0})

    def test_monthly_summary_groups_by_currency_and_month(self):
        result = analysis.monthly_summary(valid_from(GOOD))
        rows = result.set_index(["currency", "month"])
        self.assertEqual(list(rows.index), [("EUR", "2026-09"), ("EUR", "2026-10"),
                                            ("USD", "2026-09"), ("USD", "2026-10")])
        self.assertEqual(rows.loc[("EUR", "2026-09")].to_dict(),
                         {"income": 2220.0, "expenses": 1071.0, "balance": 1149.0})
        self.assertEqual(rows.loc[("EUR", "2026-10")].to_dict(),
                         {"income": 2100.0, "expenses": 1134.0, "balance": 966.0})
        # USD had no income in September: the missing cell must be 0, not NaN.
        self.assertEqual(rows.loc[("USD", "2026-09")].to_dict(),
                         {"income": 0.0, "expenses": 35.0, "balance": -35.0})

    def test_category_ranking_sorted_with_percentages_and_denominator(self):
        result = analysis.category_ranking(valid_from(GOOD))
        eur = result[result["currency"] == "EUR"]
        self.assertEqual(list(eur["category"]),
                         ["rent", "food", "utilities", "leisure", "health", "transport"])
        self.assertEqual(list(eur["total_expenses"]), [1700.0, 195.1, 135.0, 85.0, 55.0, 34.9])
        self.assertEqual(eur["share_of_expenses_pct"].iloc[0], 77.10)  # 1700 / 2205
        self.assertEqual(set(eur["denominator_total_expenses"]), {2205.0})
        self.assertAlmostEqual(eur["share_of_expenses_pct"].sum(), 100.0, delta=0.05)


class FilterCases(unittest.TestCase):
    def test_filter_by_month_and_category(self):
        view = analysis.filter_view(valid_from(GOOD), month="2026-10", category="Food")
        self.assertEqual(list(view["id"]), ["T014", "T023", "T018", "T020"])  # ordered by date

    def test_filter_without_matches_is_empty_not_an_error(self):
        view = analysis.filter_view(valid_from(GOOD), month="2026-01")
        self.assertTrue(view.empty)

    def test_bad_filter_values_are_rejected(self):
        valid = valid_from(GOOD)
        with self.assertRaises(AnalysisError) as ctx:
            analysis.filter_view(valid, month="2026-13")
        self.assertIn("YYYY-MM", str(ctx.exception))
        with self.assertRaises(AnalysisError) as ctx:
            analysis.filter_view(valid, category="pets")
        self.assertIn("category must be one of", str(ctx.exception))


class BoundaryCases(TempDirCase):
    def test_currency_with_only_income_shows_NA_not_division_by_zero(self):
        path = self.write_csv(HEADER + "T001,2026-09-01,income,salary,100.00,GBP\n")
        ranking = analysis.category_ranking(valid_from(path))
        self.assertEqual(ranking.iloc[0]["category"], analysis.NO_EXPENSES_LABEL)
        self.assertEqual(ranking.iloc[0]["total_expenses"], 0.0)
        self.assertTrue(pd.isna(ranking.iloc[0]["share_of_expenses_pct"]))
        # ...and the exported CSV writes it as the text N/A.
        analysis.export_reports(valid_from(path), self.dir / "out", path)
        text = (self.dir / "out" / "category_ranking.csv").read_text()
        self.assertIn("GBP,(no expenses),0.0,N/A,0.0", text)

    def test_amount_boundaries(self):
        rows = (HEADER
                + "T001,2026-09-01,expense,food,0.01,EUR\n"      # smallest allowed
                + "T002,2026-09-01,expense,food,0,EUR\n"         # zero
                + "T003,2026-09-01,expense,food,0.001,EUR\n")    # 3 decimals
        valid, invalid = analysis.validate(analysis.load_csv(self.write_csv(rows)))
        self.assertEqual(list(valid["id"]), ["T001"])
        self.assertEqual(list(invalid["id"]), ["T002", "T003"])


class InvalidDataCases(TempDirCase):
    def test_invalid_rows_are_reported_with_line_and_reason(self):
        valid, invalid = analysis.validate(analysis.load_csv(BAD))
        self.assertEqual(list(valid["id"]), ["T001", "T002", "T011"])
        reasons = dict(zip(invalid["line"], invalid["problems"]))
        self.assertEqual(sorted(reasons), [4, 5, 6, 7, 8, 9, 10, 11])
        self.assertIn("duplicate id T003 on rows 4, 5", reasons[4])
        self.assertIn("duplicate id T003 on rows 4, 5", reasons[5])
        self.assertIn("not a real calendar date", reasons[6])
        self.assertIn("amount must be > 0", reasons[7])
        self.assertIn("category must be one of", reasons[8])
        self.assertIn("amount must be a number", reasons[9])
        self.assertIn("currency must be one of", reasons[10])
        self.assertIn("amount is required", reasons[11])

    def test_one_row_with_several_problems_lists_all_of_them(self):
        path = self.write_csv(HEADER + "X1,2026-02-30,spend,pets,-1,JPY\n")
        _, invalid = analysis.validate(analysis.load_csv(path))
        problems = invalid.iloc[0]["problems"]
        for expected in ("id must look like", "not a real calendar date", "kind must be",
                         "category must be", "amount must be > 0", "currency must be"):
            self.assertIn(expected, problems)

    def test_original_file_is_never_modified(self):
        before = BAD.read_bytes()
        analysis.validate(analysis.load_csv(BAD))
        self.assertEqual(BAD.read_bytes(), before)

    def test_missing_file_empty_file_and_missing_columns_have_clear_messages(self):
        with self.assertRaises(AnalysisError) as ctx:
            analysis.load_csv(self.dir / "nope.csv")
        self.assertIn("file not found", str(ctx.exception))
        with self.assertRaises(AnalysisError) as ctx:
            analysis.load_csv(self.write_csv("", "empty.csv"))
        self.assertIn("is empty", str(ctx.exception))
        with self.assertRaises(AnalysisError) as ctx:
            analysis.load_csv(self.write_csv(HEADER, "header_only.csv"))
        self.assertIn("no transactions", str(ctx.exception))
        with self.assertRaises(AnalysisError) as ctx:
            analysis.load_csv(self.write_csv("id,date,kind\nT001,2026-09-01,expense\n", "short.csv"))
        self.assertIn("missing column(s): category, amount, currency", str(ctx.exception))


class ExportCases(TempDirCase):
    def test_export_then_read_back_matches_the_reports(self):
        valid = valid_from(GOOD)
        paths = analysis.export_reports(valid, self.dir / "reports", GOOD)
        self.assertEqual([p.name for p in paths], ["monthly_summary.csv", "category_ranking.csv"])
        monthly = pd.read_csv(paths[0])
        self.assertEqual(list(monthly.columns), ["currency", "month", "income", "expenses", "balance"])
        self.assertEqual(monthly.iloc[0].tolist(), ["EUR", "2026-09", 2220.0, 1071.0, 1149.0])
        ranking = pd.read_csv(paths[1])
        self.assertEqual(ranking.iloc[0].tolist(), ["EUR", "rent", 1700.0, 77.1, 2205.0])
        self.assertEqual(len(monthly), 4)
        self.assertEqual(len(ranking), 8)

    def test_export_never_overwrites_the_input_or_existing_reports(self):
        valid = valid_from(GOOD)
        with self.assertRaises(AnalysisError):
            analysis.export_reports(valid, GOOD.parent, GOOD.parent / "monthly_summary.csv")
        analysis.export_reports(valid, self.dir, GOOD)
        with self.assertRaises(AnalysisError) as ctx:
            analysis.export_reports(valid, self.dir, GOOD)  # files now exist
        self.assertIn("already exists", str(ctx.exception))
        analysis.export_reports(valid, self.dir, GOOD, force=True)  # --force allows it

    def test_json_adapter_round_trips_into_the_analysis(self):
        json_file = self.dir / "budget.json"
        self.assertEqual(cli.main(["--data", str(json_file), "import", str(DATA_DIR / "sample_transactions.csv")]), 0)
        csv_file = self.dir / "from_json.csv"
        self.assertEqual(analysis.json_to_csv(json_file, csv_file), 5)
        overview = analysis.overview(valid_from(csv_file)).set_index("currency")
        self.assertEqual(overview.loc["EUR", "balance"], 1229.10)
        self.assertEqual(overview.loc["USD", "balance"], -35.0)


class CliCases(TempDirCase):
    def test_cli_returns_1_with_message_for_missing_file(self):
        self.assertEqual(cli.main(["analyze", str(self.dir / "nope.csv")]), 1)

    def test_cli_export_writes_files(self):
        out = self.dir / "r"
        self.assertEqual(cli.main(["export", str(GOOD), "--outdir", str(out)]), 0)
        self.assertTrue((out / "monthly_summary.csv").exists())


if __name__ == "__main__":
    unittest.main()
