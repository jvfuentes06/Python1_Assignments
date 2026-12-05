"""Domain model: the Transaction record and the allowed values around it.

This module has no I/O and no validation logic. It only defines the contract
that every other layer depends on.
"""

from dataclasses import asdict, dataclass

# Allowed values (the "controlled vocabularies" from the schema slide).
KINDS = ("expense", "income")
CATEGORIES = (
    "food",
    "rent",
    "transport",
    "utilities",
    "leisure",
    "health",
    "salary",
    "education",
    "investment",
    "other",
)
CURRENCIES = ("EUR", "USD", "GBP")
DEFAULT_CURRENCY = "EUR"

# Every transaction always has exactly these fields (no optional fields that
# sometimes disappear).
FIELDS = ("id", "date", "kind", "category", "amount", "currency")


@dataclass(frozen=True)
class Transaction:
    id: str  # e.g. "T001"
    date: str  # ISO format, e.g. "2026-09-04"
    kind: str  # "expense" or "income"
    category: str  # one of CATEGORIES
    amount: float  # always > 0; the sign is carried by `kind`
    currency: str  # ISO code, one of CURRENCIES

    def to_dict(self):
        return asdict(self)
