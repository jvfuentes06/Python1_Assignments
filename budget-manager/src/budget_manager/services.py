"""Budget logic: add, filter, summarize, undo. No printing, no file access."""

from .validation import ValidationError, build_transaction


class BudgetService:
    def __init__(self, transactions=None):
        self._transactions = list(transactions or [])

    # ---- commands -------------------------------------------------------
    def _next_id(self):
        highest = 0
        for t in self._transactions:
            if t.id[:1] == "T" and t.id[1:].isdigit():
                highest = max(highest, int(t.id[1:]))
        return f"T{highest + 1:03d}"

    def add(self, raw):
        """Validate `raw` and append it. Returns the new Transaction."""
        transaction = build_transaction(raw, self._next_id())
        self._transactions.append(transaction)
        return transaction

    def import_rows(self, rows):
        """Add many raw rows, all-or-nothing.

        `rows` is a list of (row_number, raw_dict). If any row is invalid,
        nothing is added and every problem is returned as "Row N: message".
        Returns (added_transactions, error_messages).
        """
        staged = BudgetService(self._transactions)
        added, errors = [], []
        for row_number, raw in rows:
            try:
                added.append(staged.add(raw))
            except ValidationError as error:
                errors.append(f"Row {row_number}: {error}")
        if errors:
            return [], errors
        self._transactions = staged._transactions
        return added, []

    def undo_last(self):
        """Remove and return the most recent transaction, or None if empty."""
        if not self._transactions:
            return None
        return self._transactions.pop()

    # ---- queries --------------------------------------------------------
    def all(self):
        return list(self._transactions)

    def filter(self, kind=None, category=None):
        result = self._transactions
        if kind:
            result = [t for t in result if t.kind == kind.lower()]
        if category:
            result = [t for t in result if t.category == category.lower()]
        return list(result)

    def summary(self):
        """Totals per currency (we never add EUR to USD).

        Returns {currency: {"income": x, "expense": y, "balance": z}} with
        amounts rounded to 2 decimals, plus a per-category expense breakdown.
        """
        totals = {}
        for t in self._transactions:
            entry = totals.setdefault(
                t.currency, {"income": 0.0, "expense": 0.0, "by_category": {}}
            )
            entry[t.kind] += t.amount
            if t.kind == "expense":
                by_cat = entry["by_category"]
                by_cat[t.category] = by_cat.get(t.category, 0.0) + t.amount
        report = {}
        for currency, entry in sorted(totals.items()):
            report[currency] = {
                "income": round(entry["income"], 2),
                "expense": round(entry["expense"], 2),
                "balance": round(entry["income"] - entry["expense"], 2),
                "expense_by_category": {
                    c: round(v, 2) for c, v in sorted(entry["by_category"].items())
                },
            }
        return report
