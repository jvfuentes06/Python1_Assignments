"""Boundary validation: turn raw, untrusted input into a valid Transaction.

All rules live here, in one place. Other layers call `build_transaction` and
trust what comes back. Errors are specific and say how to fix the problem.

Policies (documented so they are testable):
  * Surrounding whitespace is trimmed; kind, category and currency are
    case-insensitive (" Food " -> "food"). Nothing else is auto-corrected.
  * Amounts must be a finite number > 0 with at most 2 decimal places.
    Negative amounts are rejected (use kind="expense" instead).
  * Unknown categories, kinds and currencies are rejected, with the list of
    allowed values in the error message.
  * Dates must be strictly YYYY-MM-DD and a real calendar date.
"""

import math
import re
from datetime import date as _date
from decimal import Decimal, InvalidOperation

from .models import CATEGORIES, CURRENCIES, DEFAULT_CURRENCY, KINDS, Transaction

_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class ValidationError(ValueError):
    """Raised when input breaks a rule. The message is meant for the user."""


def _clean(value):
    return "" if value is None else str(value).strip()


def parse_date(value):
    text = _clean(value)
    if not _DATE_PATTERN.match(text):
        raise ValidationError(f"date must be YYYY-MM-DD (got {text!r}).")
    try:
        _date.fromisoformat(text)
    except ValueError:
        raise ValidationError(f"date {text!r} is not a real calendar date.")
    return text


def parse_kind(value):
    text = _clean(value).lower()
    if text not in KINDS:
        raise ValidationError(f"kind must be one of {', '.join(KINDS)} (got {text!r}).")
    return text


def parse_category(value):
    text = _clean(value).lower()
    if text not in CATEGORIES:
        raise ValidationError(
            f"category must be one of {', '.join(CATEGORIES)} (got {text!r})."
        )
    return text


def parse_currency(value):
    text = _clean(value).upper() or DEFAULT_CURRENCY
    if text not in CURRENCIES:
        raise ValidationError(
            f"currency must be one of {', '.join(CURRENCIES)} (got {text!r})."
        )
    return text


def parse_amount(value):
    if isinstance(value, bool):
        raise ValidationError("amount must be a number, not true/false.")
    text = _clean(value)
    try:
        number = Decimal(text)
    except InvalidOperation:
        raise ValidationError(f"amount must be a number (got {text!r}).")
    if not number.is_finite():
        raise ValidationError(f"amount must be a finite number (got {text!r}).")
    if number <= 0:
        raise ValidationError(f"amount must be > 0 (got {text}).")
    if number != number.quantize(Decimal("0.01")):
        raise ValidationError(f"amount allows at most 2 decimal places (got {text}).")
    return float(number)


def build_transaction(raw, transaction_id):
    """Validate a raw mapping (from CLI, CSV or JSON) and return a Transaction.

    `raw` needs the keys date, kind, category, amount; currency is optional on
    input and defaults to EUR, but the stored Transaction always has it.
    Raises ValidationError with the first problem found.
    """
    for key in ("date", "kind", "category", "amount"):
        if _clean(raw.get(key)) == "":
            raise ValidationError(f"{key} is required.")
    return Transaction(
        id=transaction_id,
        date=parse_date(raw.get("date")),
        kind=parse_kind(raw.get("kind")),
        category=parse_category(raw.get("category")),
        amount=parse_amount(raw.get("amount")),
        currency=parse_currency(raw.get("currency")),
    )


def transaction_from_stored(record):
    """Validate a record loaded from our own JSON file (id must be present)."""
    transaction_id = _clean(record.get("id"))
    if not transaction_id:
        raise ValidationError("id is required.")
    return build_transaction(record, transaction_id)
