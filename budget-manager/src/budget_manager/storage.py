"""Persistence: JSON save/load, CSV reading, backups. No business rules here."""

import csv
import json
import os
import tempfile
from pathlib import Path

from .validation import ValidationError, transaction_from_stored


class StorageError(Exception):
    """The data file or an input file could not be read or written."""


def load_transactions(path):
    """Read transactions from a JSON file. A missing file means no data yet."""
    path = Path(path)
    if not path.exists():
        return []
    try:
        records = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise StorageError(f"{path} is not valid JSON ({error}).")
    if not isinstance(records, list):
        raise StorageError(f"{path} must contain a JSON list of transactions.")
    transactions = []
    for index, record in enumerate(records, start=1):
        try:
            if not isinstance(record, dict):
                raise ValidationError("record must be an object.")
            transactions.append(transaction_from_stored(record))
        except ValidationError as error:
            raise StorageError(f"{path}, record {index}: {error}")
    return transactions


def save_transactions(path, transactions):
    """Write atomically: temp file in the same folder, then replace.

    If the program crashes mid-write, the old file is still intact, so the
    file on disk is always either the previous state or the new state.
    """
    path = Path(path)
    payload = json.dumps([t.to_dict() for t in transactions], indent=2)
    directory = path.parent if str(path.parent) else Path(".")
    try:
        fd, temp_name = tempfile.mkstemp(dir=directory, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    except OSError as error:
        raise StorageError(f"could not write {path}: {error}")


def read_csv_rows(path):
    """Return [(row_number, raw_dict), ...]. Row 1 is the header, so data
    starts at row 2 (matches what the user sees in a spreadsheet)."""
    try:
        with open(path, newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            return [(number, row) for number, row in enumerate(reader, start=2)]
    except OSError as error:
        raise StorageError(f"could not read {path}: {error}")


def backup(path, transactions):
    """Write a new backup file; refuse to overwrite an existing one."""
    path = Path(path)
    if path.exists():
        raise StorageError(f"{path} already exists; choose a new backup name.")
    save_transactions(path, transactions)
