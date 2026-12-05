"""pandas analysis (Release 2): load a CSV, check its quality, summarize, export.

Nothing here modifies the input file. Rules for single values (date, kind,
category, amount, currency) are reused from validation.py so Release 1 and
Release 2 can never disagree about what is valid.

Cleaning policy (documented in DESIGN.md):
  * Every column is read as text (dtype=str, no automatic NaN), so pandas never
    guesses: "abc" stays "abc" and is reported instead of becoming NaN.
  * Whitespace trimming and case-folding only (same as Release 1).
  * Invalid rows are EXCLUDED from the analysis and REPORTED with row number and
    reasons. They are never fixed and never deleted from the file.
  * Duplicate IDs: all rows sharing an ID are excluded, because we cannot know
    which copy is the right one.
"""

import re
from pathlib import Path

import pandas as pd

from .models import CATEGORIES, FIELDS
from .storage import load_transactions
from .validation import (
    ValidationError,
    parse_amount,
    parse_category,
    parse_currency,
    parse_date,
    parse_kind,
)

_ID_PATTERN = re.compile(r"^T\d{3,}$")
_MONTH_PATTERN = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_VALUE_PARSERS = {
    "date": parse_date,
    "kind": parse_kind,
    "category": parse_category,
    "amount": parse_amount,
    "currency": parse_currency,
}

OVERVIEW_COLUMNS = ["currency", "transactions", "income", "expenses", "balance"]
MONTHLY_COLUMNS = ["currency", "month", "income", "expenses", "balance"]
RANKING_COLUMNS = [
    "currency",
    "category",
    "total_expenses",
    "share_of_expenses_pct",
    "denominator_total_expenses",
]
NO_EXPENSES_LABEL = "(no expenses)"


class AnalysisError(Exception):
    """The input cannot be analysed. The message tells the user what to fix."""


# ---- 1. loading and validation --------------------------------------------
def load_csv(path):
    """Read the CSV as text. Raises AnalysisError for a missing/empty file or
    missing columns."""
    path = Path(path)
    if not path.exists():
        raise AnalysisError(f"file not found: {path}. Check the path and try again.")
    try:
        frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    except pd.errors.EmptyDataError:
        raise AnalysisError(f"{path} is empty (not even a header row).")
    except (OSError, UnicodeDecodeError, pd.errors.ParserError) as error:
        raise AnalysisError(f"could not read {path}: {error}")
    missing = [column for column in FIELDS if column not in frame.columns]
    if missing:
        raise AnalysisError(
            f"{path} is missing column(s): {', '.join(missing)}. "
            f"Expected columns: {', '.join(FIELDS)}."
        )
    if frame.empty:
        raise AnalysisError(f"{path} has a header but no transactions.")
    return frame[list(FIELDS)]


def _check_row(row):
    """Return (clean_values, problems) for one raw row. Reports ALL problems."""
    problems, clean = [], {}
    transaction_id = row["id"].strip()
    if not transaction_id:
        problems.append("id is required.")
    elif not _ID_PATTERN.match(transaction_id):
        problems.append(f"id must look like T001 (got {transaction_id!r}).")
    clean["id"] = transaction_id
    for column, parser in _VALUE_PARSERS.items():
        if row[column].strip() == "":
            problems.append(f"{column} is required.")
            continue
        try:
            clean[column] = parser(row[column])
        except ValidationError as error:
            problems.append(str(error))
    return clean, problems


def validate(frame):
    """Split a raw frame into (valid, invalid).

    valid:   columns id,date,kind,category,amount(float),currency,line,month
    invalid: the raw columns plus line (CSV line number) and problems (text)
    """
    checked = [(position + 2, *_check_row(row)) for position, row in frame.iterrows()]

    lines_by_id = {}
    for line, clean, _ in checked:
        if clean["id"]:
            lines_by_id.setdefault(clean["id"], []).append(line)
    duplicated = {i: lines for i, lines in lines_by_id.items() if len(lines) > 1}

    valid_rows, invalid_rows = [], []
    for (line, clean, problems), (_, raw) in zip(checked, frame.iterrows()):
        problems = list(problems)
        if clean["id"] in duplicated:
            lines = ", ".join(str(n) for n in duplicated[clean["id"]])
            problems.append(
                f"duplicate id {clean['id']} on rows {lines}; "
                "all copies are excluded until you resolve it."
            )
        if problems:
            invalid_rows.append({**raw.to_dict(), "line": line, "problems": " ".join(problems)})
        else:
            valid_rows.append({**clean, "line": line})

    valid = pd.DataFrame(valid_rows, columns=list(FIELDS) + ["line"])
    if not valid.empty:
        valid["month"] = pd.to_datetime(valid["date"]).dt.strftime("%Y-%m")
    else:
        valid["month"] = pd.Series(dtype=str)
    invalid = pd.DataFrame(invalid_rows, columns=list(FIELDS) + ["line", "problems"])
    return valid, invalid


# ---- 2. analysis -----------------------------------------------------------
def overview(valid):
    """Per currency: number of transactions, income, expenses, balance."""
    rows = []
    for currency, group in valid.groupby("currency"):
        income = group.loc[group["kind"] == "income", "amount"].sum()
        expenses = group.loc[group["kind"] == "expense", "amount"].sum()
        rows.append(
            {
                "currency": currency,
                "transactions": len(group),
                "income": round(income, 2),
                "expenses": round(expenses, 2),
                "balance": round(income - expenses, 2),
            }
        )
    return pd.DataFrame(rows, columns=OVERVIEW_COLUMNS)


def monthly_summary(valid):
    """Income, expenses and balance for each (currency, year-month)."""
    if valid.empty:
        return pd.DataFrame(columns=MONTHLY_COLUMNS)
    table = valid.pivot_table(
        index=["currency", "month"],
        columns="kind",
        values="amount",
        aggfunc="sum",
        fill_value=0.0,
    ).reindex(columns=["income", "expense"], fill_value=0.0)
    table["balance"] = table["income"] - table["expense"]
    result = table.round(2).reset_index().rename(columns={"expense": "expenses"})
    result.columns.name = None
    return result[MONTHLY_COLUMNS]


def category_ranking(valid):
    """Expense totals per (currency, category), highest first, with each
    category's share of the TOTAL EXPENSES OF THE SAME CURRENCY.

    The denominator is shown in its own column. If it is zero the share is NaN
    (shown as N/A); a currency with no expenses gets one "(no expenses)" row.
    """
    expenses = valid[valid["kind"] == "expense"]
    totals = (
        expenses.groupby(["currency", "category"], as_index=False)["amount"]
        .sum()
        .rename(columns={"amount": "total_expenses"})
    )
    totals["denominator_total_expenses"] = totals.groupby("currency")["total_expenses"].transform("sum")
    share = totals["total_expenses"] / totals["denominator_total_expenses"] * 100
    totals["share_of_expenses_pct"] = share.where(totals["denominator_total_expenses"] > 0)

    without_expenses = sorted(set(valid["currency"]) - set(totals["currency"]))
    if without_expenses:
        empty = pd.DataFrame(
            {
                "currency": without_expenses,
                "category": NO_EXPENSES_LABEL,
                "total_expenses": 0.0,
                "denominator_total_expenses": 0.0,
                "share_of_expenses_pct": float("nan"),
            }
        )
        totals = pd.concat([totals, empty], ignore_index=True)

    totals = totals.sort_values(
        ["currency", "total_expenses", "category"], ascending=[True, False, True]
    )
    totals[["total_expenses", "share_of_expenses_pct", "denominator_total_expenses"]] = totals[
        ["total_expenses", "share_of_expenses_pct", "denominator_total_expenses"]
    ].round(2)
    return totals[RANKING_COLUMNS].reset_index(drop=True)


def filter_view(valid, month=None, category=None):
    """Select valid transactions by year-month (YYYY-MM) and/or category."""
    result = valid
    if month is not None:
        month = month.strip()
        if not _MONTH_PATTERN.match(month):
            raise AnalysisError(f"month must be YYYY-MM, e.g. 2026-09 (got {month!r}).")
        result = result[result["month"] == month]
    if category is not None:
        category = category.strip().lower()
        if category not in CATEGORIES:
            raise AnalysisError(
                f"category must be one of {', '.join(CATEGORIES)} (got {category!r})."
            )
        result = result[result["category"] == category]
    return result.sort_values(["date", "id"])[list(FIELDS)].reset_index(drop=True)


# ---- 3. export and adapter -------------------------------------------------
def _refuse_overwrite(target, protected=None, force=False):
    target = Path(target)
    if protected is not None and target.resolve() == Path(protected).resolve():
        raise AnalysisError(f"refusing to overwrite the transaction file {target}.")
    if target.exists() and not force:
        raise AnalysisError(f"{target} already exists; use another folder or --force.")


def export_reports(valid, outdir, input_path, force=False):
    """Write monthly_summary.csv and category_ranking.csv. Returns the paths."""
    outdir = Path(outdir)
    targets = {
        outdir / "monthly_summary.csv": monthly_summary(valid),
        outdir / "category_ranking.csv": category_ranking(valid),
    }
    for target in targets:
        _refuse_overwrite(target, protected=input_path, force=force)
    try:
        outdir.mkdir(parents=True, exist_ok=True)
        for target, frame in targets.items():
            frame.to_csv(target, index=False, na_rep="N/A")
    except OSError as error:
        raise AnalysisError(f"could not write reports to {outdir}: {error}")
    return list(targets)


def json_to_csv(json_path, csv_path):
    """Adapter: Release 1 stores JSON; write the same data as a Release 2 CSV."""
    _refuse_overwrite(csv_path, protected=json_path)
    transactions = load_transactions(json_path)
    frame = pd.DataFrame([t.to_dict() for t in transactions], columns=list(FIELDS))
    try:
        frame.to_csv(csv_path, index=False)
    except OSError as error:
        raise AnalysisError(f"could not write {csv_path}: {error}")
    return len(frame)
