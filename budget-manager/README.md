# Personal Budget Manager (Release 2: pandas analysis)

A small command-line budget manager: add, list, summarize, import, undo and back up transactions, with validation at every entry point. Release 1 (add/list/summary/import/undo/backup) uses only the standard library. Release 2 (analyze/filter/export) needs **pandas**.

## Setup

```bash
cd budget-manager
python3 --version        # 3.9 or newer
export PYTHONPATH=src    # Windows PowerShell: $env:PYTHONPATH="src"
pip install -r requirements.txt   # pandas
```

## Run

```bash
python3 -m budget_manager --help
python3 -m budget_manager import data/sample_transactions.csv
python3 -m budget_manager add --date 2026-09-06 --kind expense --category food --amount 12.30
python3 -m budget_manager list
python3 -m budget_manager list --kind expense --category food
python3 -m budget_manager summary
python3 -m budget_manager undo
python3 -m budget_manager backup backup.json
```

Data is stored in `budget.json` in the current folder. Use `--data other.json` (before the command) to choose another file.

## Release 2: pandas analysis

Input is a CSV with the six columns `id,date,kind,category,amount,currency`. Release 1 stores JSON, so `to-csv` is the adapter that converts `budget.json` into a CSV (choice documented in DESIGN.md).

```bash
# Analyse a supplied file (validation report, overview, monthly summary, expense ranking)
python3 -m budget_manager analyze data/transactions_r2.csv

# Filter by year-month and/or category
python3 -m budget_manager filter data/transactions_r2.csv --month 2026-10
python3 -m budget_manager filter data/transactions_r2.csv --month 2026-10 --category food

# Export the monthly summary and category ranking (never overwrites the input; refuses existing reports unless --force)
python3 -m budget_manager export data/transactions_r2.csv --outdir reports

# See how invalid rows and duplicate IDs are reported (nothing is changed in the file)
python3 -m budget_manager analyze data/transactions_invalid_r2.csv

# Adapter from the Release 1 JSON file
python3 -m budget_manager to-csv my_data.csv
```

Totals and percentages are always computed **per currency**. The category share is `category total / total expenses of the same currency`; that denominator is printed in its own column, and shown as `N/A` if it is zero.

Exported files (examples are committed in `reports/`): `monthly_summary.csv` (`currency, month, income, expenses, balance`) and `category_ranking.csv` (`currency, category, total_expenses, share_of_expenses_pct, denominator_total_expenses`).

Data-quality rules: every row is checked (id like `T001`, real date, kind, category, amount > 0 finite with max 2 decimals, currency). Invalid rows are excluded and listed as `Row N: reason` (CSV line number). Duplicate IDs: all copies are excluded and reported. A missing file, an empty file, a header-only file and missing columns each give a clear message and exit code 1.

### One pandas operation and one test explained

*Monthly grouping:* `valid.pivot_table(index=["currency","month"], columns="kind", values="amount", aggfunc="sum", fill_value=0.0)` where `month` is `pd.to_datetime(date).dt.strftime("%Y-%m")`. Each (currency, month) pair becomes one row with an income and an expense column; `fill_value=0.0` turns "no income that month" into 0 instead of NaN, and `balance = income - expense`.

*Test:* `test_monthly_summary_groups_by_currency_and_month` expects EUR 2026-09 to be income 2220.00, expenses 1071.00, balance 1149.00, because September EUR income is 2100 + 120 and the nine September EUR expenses add up to 1071. It also expects USD 2026-09 income to be 0.0 (not NaN).

### Findings and data limitation

See `INTERPRETATION.md`.

### Submitted version

Commit: `<paste the output of: git rev-parse HEAD>`

## Example (Release 1)

```
$ python3 -m budget_manager summary
[EUR] income 2100.00 | expense 870.90 | balance 1229.10
    food            18.50
    rent           850.00
    transport        2.40
[USD] income 0.00 | expense 35.00 | balance -35.00
    leisure         35.00
```

Rejected input gives a specific, locatable message:

```
$ python3 -m budget_manager import data/invalid_transactions.csv
Row 3: amount must be > 0 (got -5).
Row 4: category must be one of food, rent, ... (got 'pets').
...
Import rejected: 8 invalid row(s). Nothing was saved.
```

## Test

```bash
python3 -m unittest discover -s tests -v
```

37 tests (19 Release 1 in `test_budget_manager.py`, 18 Release 2 in `test_analysis.py`). Release 1 tests cover normal cases, boundary cases (negative/zero/too-precise/non-numeric amounts, unknown category/kind/currency, bad dates, missing fields), import, persistence round-trips, corrupt files, and undo.

## Business rules (acceptance criteria)

| Rule | Behavior |
|---|---|
| Amount | Finite number > 0, max 2 decimals. Negatives rejected (use `--kind expense`). |
| Kind | `expense` or `income`. |
| Category | One of: food, rent, transport, utilities, leisure, health, salary, education, investment, other. Unknown ones are rejected, with the allowed list shown. |
| Currency | EUR (default), USD, GBP. Totals are never mixed across currencies. |
| Date | Strict `YYYY-MM-DD`, must be a real date. |
| Normalization | Only whitespace trimming and case-folding of kind/category/currency. Nothing else is silently corrected. |
| Import | All-or-nothing: if any row is invalid, nothing is saved and every bad row is listed. |
| Undo | Removes the latest transaction and rewrites the file immediately. |

## Project layout

```
src/budget_manager/
  models.py      Transaction schema and allowed values
  validation.py  all boundary rules and error messages
  services.py    add, filter, summarize, import, undo (no I/O)
  storage.py     JSON/CSV files, atomic save, backups
  analysis.py    pandas: load/validate CSV, overview, monthly, ranking, filter, export
  cli.py         argparse commands and printing only
tests/           unittest suite
data/            R1: sample_transactions.csv, invalid_transactions.csv
                 R2: transactions_r2.csv (23 valid rows, 2 months, EUR+USD), transactions_invalid_r2.csv
reports/         example exports produced by the export command
```

## Known limitations

- Single-user, single-file storage; no locking if two processes write at once.
- Currencies are tracked separately; there is no conversion.
- After `undo`, the next added transaction reuses the freed ID (e.g. T006 again).
- The category and currency lists are fixed in `models.py`.
- No edit/delete-by-ID commands yet.
- Release 2: invalid rows are reported but not fixed; fix them in the CSV yourself and rerun.
- Release 2: duplicate IDs exclude every copy, even if one copy is the correct one.
- Release 2: no currency conversion, so there is no single grand total.
