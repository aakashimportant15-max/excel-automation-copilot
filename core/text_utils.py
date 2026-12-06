"""Small helpers shared by the profiler, Auto Clean and the operation engine."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

import numpy as np

DEFAULT_MISSING_TOKENS = ("na", "n/a", "-", "null", "none", "nan", "")

BOOL_MAP = {
    "y": True, "yes": True, "true": True, "t": True,
    "n": False, "no": False, "false": False, "f": False,
    "1": True, "0": False,
}

_NUMBER_RE = re.compile(r"[-+]?(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?%?|[-+]?\.\d+%?")
_CURRENCY_RE = re.compile(r"(?i)\b(?:rs|inr|usd|eur|gbp)\b\.?|[$₹€£]")
_CAMEL_RE = re.compile(r"([a-z0-9])([A-Z])")


def is_missing(value) -> bool:
    return value is None or (isinstance(value, float) and np.isnan(value))


def parse_number(value) -> float | None:
    """Parse "1,200", "Rs 500", "12%", "(300)" into a float. None if not a number.

    Percent values become fractions ("12%" -> 0.12). Leading-zero codes such as
    "007" are not treated as numbers so that codes do not lose their zeros.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float, np.integer, np.floating)):
        return None if is_missing(value) else float(value)
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not s:
        return None
    negative = s.startswith("(") and s.endswith(")")
    if negative:
        s = s[1:-1].strip()
    s = _CURRENCY_RE.sub("", s).replace(" ", "")
    if not _NUMBER_RE.fullmatch(s):
        return None
    is_percent = s.endswith("%")
    body = s.rstrip("%").replace(",", "")
    if re.fullmatch(r"[-+]?0\d+", body):
        return None
    number = float(body)
    if is_percent:
        number = round(number / 100, 12)
    if negative:
        number = -abs(number)
    return number


def parse_bool(value) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return BOOL_MAP.get(value.strip().lower())
    return None


def is_bool_word(value) -> bool:
    return isinstance(value, str) and value.strip().lower() in BOOL_MAP


def is_missing_token(value, tokens: Iterable[str]) -> bool:
    return isinstance(value, str) and value.strip().lower() in tokens


_WORD_RE = re.compile(r"[A-Za-z][A-Za-z']*")


def title_case_text(text: str, keep_upper=()) -> str:
    """Title-case words. Mixed-case words (iPhone, eBay) and words listed in keep_upper stay as written."""
    keep = {str(k).upper() for k in keep_upper}

    def fix(match: re.Match) -> str:
        word = match.group(0)
        if any(ch.islower() for ch in word) and any(ch.isupper() for ch in word[1:]):
            return word
        if word.isupper() and word in keep:
            return word
        return word.capitalize()

    return _WORD_RE.sub(fix, text)


def is_sentence_case(text: str) -> bool:
    """'Good performer': capital first word, lower-case words after it. Treated as deliberate wording."""
    words = text.split()
    if len(words) < 2:
        return False
    first = words[0]
    return (first[:1].isupper() and first[1:] == first[1:].lower()
            and all(w == w.lower() for w in words[1:]))


def standardize_text_value(value, case: str = "title", keep_upper=()):
    """Trim, collapse inner spaces and apply the case rule. Non-text passes through.

    Title case leaves sentence-case values ('Good performer') as written; only all-lower,
    all-upper or mixed-up values are title-cased.
    """
    if not isinstance(value, str):
        return value
    text = re.sub(r"\s+", " ", value).strip()
    if case == "title":
        return text if is_sentence_case(text) else title_case_text(text, keep_upper)
    if case == "upper":
        return text.upper()
    if case == "lower":
        return text.lower()
    return text


def to_snake(name) -> str:
    text = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    text = _CAMEL_RE.sub(r"\1_\2", text.strip())
    text = re.sub(r"[^0-9A-Za-z]+", "_", text).strip("_").lower()
    return text or "column"


def unique_names(names: list[str]) -> list[str]:
    """Make names unique by appending _2, _3, ... to repeats (never clashing with existing names)."""
    taken = set(names)
    seen: set[str] = set()
    result = []
    for name in names:
        if name not in seen:
            seen.add(name)
            result.append(name)
            continue
        n = 2
        while f"{name}_{n}" in taken:
            n += 1
        new = f"{name}_{n}"
        taken.add(new)
        seen.add(new)
        result.append(new)
    return result
