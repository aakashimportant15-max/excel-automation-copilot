"""Data dictionary: what each column means, its unit and notes. Saved with a workflow.

Shape: {column: {"meaning": str, "unit": str, "notes": str}}. Entries are plain text only.
"""

from __future__ import annotations

import re
from typing import Any

FIELDS = ("meaning", "unit", "notes")
MAX_LENGTH = {"meaning": 200, "unit": 20, "notes": 500}


class DictionaryError(ValueError):
    """Raised with a message that is safe to show the user (no cell values)."""


def clean_entry(column: str, entry: Any) -> dict[str, str]:
    if not isinstance(entry, dict):
        raise DictionaryError(f"Entry for column '{column}' must be an object.")
    unknown = sorted(set(entry) - set(FIELDS))
    if unknown:
        raise DictionaryError(f"Unknown fields for column '{column}': {', '.join(unknown)}.")
    out: dict[str, str] = {}
    for field in FIELDS:
        value = entry.get(field, "")
        if not isinstance(value, str):
            raise DictionaryError(f"'{field}' for column '{column}' must be text.")
        value = " ".join(value.split())  # one line, no stray spaces
        if len(value) > MAX_LENGTH[field]:
            raise DictionaryError(
                f"'{field}' for column '{column}' is longer than {MAX_LENGTH[field]} characters.")
        out[field] = value
    return out


def clean_dictionary(data: Any) -> dict[str, dict[str, str]]:
    """Validates a whole dictionary. Entries with no text at all are dropped."""
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise DictionaryError("The dictionary must map column names to entries.")
    result: dict[str, dict[str, str]] = {}
    for column, entry in data.items():
        if not isinstance(column, str) or not column.strip():
            raise DictionaryError("Column names in the dictionary must be non-empty text.")
        cleaned = clean_entry(column, entry)
        if any(cleaned.values()):
            result[column] = cleaned
    return result


_SPLIT_RE = re.compile(r"([a-z0-9])([A-Z])")


def suggest_meaning(column: str) -> str:
    """A starting point from the column name only. The user confirms or edits it."""
    words = _SPLIT_RE.sub(r"\1 \2", str(column)).replace("_", " ").replace("-", " ")
    words = " ".join(words.split())
    return words[:1].upper() + words[1:].lower() if words else ""


def suggest_dictionary(columns: list[str]) -> dict[str, dict[str, str]]:
    """Suggested entries for every column; meaning only, unit and notes left blank."""
    return {col: {"meaning": suggest_meaning(col), "unit": "", "notes": ""} for col in columns}


def meaning_of(dictionary: dict[str, dict[str, str]], column: str) -> str:
    entry = dictionary.get(column) or {}
    return entry.get("meaning", "")
