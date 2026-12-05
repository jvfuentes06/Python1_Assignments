"""Command-line interaction only: parse arguments, call the service, print.

Run from the project root:
    PYTHONPATH=src python -m budget_manager --help
"""

import argparse
import sys

from . import analysis, storage
from .analysis import AnalysisError
from .services import BudgetService
from .storage import StorageError
from .validation import ValidationError

DEFAULT_DATA_FILE = "budget.json"


def build_parser():
    parser = argparse.ArgumentParser(prog="budget_manager", description="Personal budget manager")
    parser.add_argument(
        "--data", default=DEFAULT_DATA_FILE, help=f"data file (default: {DEFAULT_DATA_FILE})"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    add = commands.add_parser("add", help="add one transaction")
    add.add_argument("--date", required=True, help="YYYY-MM-DD")
    add.add_argument("--kind", required=True, help="expense or income")
    add.add_argument("--category", required=True)
    add.add_argument("--amount", required=True, help="positive number, max 2 decimals")
    add.add_argument("--currency", default="EUR")

    listing = commands.add_parser("list", help="list transactions")
    listing.add_argument("--kind")
    listing.add_argument("--category")

    commands.add_parser("summary", help="totals per currency and expenses by category")
    commands.add_parser("undo", help="remove the most recent transaction")

    imp = commands.add_parser("import", help="import transactions from a CSV file")
    imp.add_argument("csv_file")

    backup = commands.add_parser("backup", help="copy the data to a new file")
    backup.add_argument("destination")

    # ---- Release 2: pandas analysis ----
    analyze = commands.add_parser("analyze", help="validate a CSV and print the pandas reports")
    analyze.add_argument("csv_file")

    flt = commands.add_parser("filter", help="show valid transactions for a month and/or category")
    flt.add_argument("csv_file")
    flt.add_argument("--month", help="YYYY-MM")
    flt.add_argument("--category")

    export = commands.add_parser("export", help="write monthly_summary.csv and category_ranking.csv")
    export.add_argument("csv_file")
    export.add_argument("--outdir", default="reports", help="folder for the reports (default: reports)")
    export.add_argument("--force", action="store_true", help="overwrite existing report files")

    to_csv = commands.add_parser("to-csv", help="copy the JSON data file to a new CSV")
    to_csv.add_argument("destination")
    return parser


def format_transaction(t):
    return f"{t.id}  {t.date}  {t.kind:<7}  {t.category:<10}  {t.amount:>10.2f} {t.currency}"


ANALYSIS_COMMANDS = ("analyze", "filter", "export", "to-csv")


def load_valid(path):
    """Load + validate a CSV, print what was excluded, return the valid frame."""
    raw = analysis.load_csv(path)
    valid, invalid = analysis.validate(raw)
    print(f"Loaded {len(raw)} row(s): {len(valid)} valid, {len(invalid)} invalid.")
    if not invalid.empty:
        print("Invalid rows (excluded from the analysis; the file was not changed):")
        for _, row in invalid.iterrows():
            print(f"  Row {row['line']}: {row['problems']}")
    if valid.empty:
        raise AnalysisError("no valid transactions left to analyse.")
    return valid


def show(title, frame):
    print(f"\n== {title} ==")
    print(frame.to_string(index=False, na_rep="N/A"))


def run_analysis(args):
    """Release 2 commands (pandas). Returns the process exit code."""
    if args.command == "to-csv":
        count = analysis.json_to_csv(args.data, args.destination)
        print(f"Wrote {count} transaction(s) to {args.destination}")
        return 0

    valid = load_valid(args.csv_file)
    if args.command == "analyze":
        show("Overview (per currency)", analysis.overview(valid))
        show("Monthly summary (per currency)", analysis.monthly_summary(valid))
        show(
            "Expense ranking (share = category total / total expenses of the same currency)",
            analysis.category_ranking(valid),
        )
    elif args.command == "filter":
        view = analysis.filter_view(valid, month=args.month, category=args.category)
        if view.empty:
            print("\nNo valid transactions match that filter.")
        else:
            show("Filtered transactions", view)
            show("Filtered overview (per currency)", analysis.overview(view))
    elif args.command == "export":
        for path in analysis.export_reports(valid, args.outdir, args.csv_file, force=args.force):
            print(f"Wrote {path}")
    return 0


def run(args):
    """Execute one command. Returns the process exit code."""
    if args.command in ANALYSIS_COMMANDS:
        return run_analysis(args)
    transactions = storage.load_transactions(args.data)
    service = BudgetService(transactions)

    if args.command == "add":
        raw = {
            "date": args.date,
            "kind": args.kind,
            "category": args.category,
            "amount": args.amount,
            "currency": args.currency,
        }
        added = service.add(raw)
        storage.save_transactions(args.data, service.all())
        print(f"Added {format_transaction(added)}")

    elif args.command == "list":
        for t in service.filter(kind=args.kind, category=args.category):
            print(format_transaction(t))

    elif args.command == "summary":
        report = service.summary()
        if not report:
            print("No transactions yet.")
        for currency, data in report.items():
            print(f"[{currency}] income {data['income']:.2f} | expense {data['expense']:.2f} | balance {data['balance']:.2f}")
            for category, total in data["expense_by_category"].items():
                print(f"    {category:<10} {total:>10.2f}")

    elif args.command == "undo":
        removed = service.undo_last()
        if removed is None:
            print("Nothing to undo.")
        else:
            storage.save_transactions(args.data, service.all())
            print(f"Undid {format_transaction(removed)}")

    elif args.command == "import":
        rows = storage.read_csv_rows(args.csv_file)
        added, errors = service.import_rows(rows)
        if errors:
            for message in errors:
                print(message, file=sys.stderr)
            print(f"Import rejected: {len(errors)} invalid row(s). Nothing was saved.", file=sys.stderr)
            return 1
        storage.save_transactions(args.data, service.all())
        print(f"Imported {len(added)} transaction(s).")

    elif args.command == "backup":
        storage.backup(args.destination, service.all())
        print(f"Backup written to {args.destination}")

    return 0


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except (ValidationError, StorageError, AnalysisError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
