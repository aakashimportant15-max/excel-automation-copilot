"""Date detection. Ambiguous numeric dates (03/04/2026) are never guessed."""

from __future__ import annotations

import re
from dataclasses import dataclass

import pandas as pd

_DMY_RE = re.compile(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2}|\d{4})$")


@dataclass
class DateAnalysis:
    share: float          # fraction of non-blank values that parse as dates
    ambiguous: bool       # True when day/month order cannot be decided from the data
    example: str | None   # an ambiguous value to show the user
    dayfirst: bool
    parsed: pd.Series     # parsed values, indexed like the non-blank input


def analyse_dates(values: pd.Series) -> DateAnalysis:
    strs = values.dropna().astype(str).str.strip()
    empty = pd.Series(dtype="datetime64[ns]", index=strs.index)
    if strs.empty:
        return DateAnalysis(0.0, False, None, False, empty)

    parts = strs.str.extract(_DMY_RE)
    first = pd.to_numeric(parts[0])
    second = pd.to_numeric(parts[1])
    has_parts = first.notna()

    day_first = bool((first > 12).any())
    month_first = bool((second > 12).any())
    differs = has_parts & (first != second)
    ambiguous = (day_first and month_first) or (
        not day_first and not month_first and bool(differs.any())
    )
    if ambiguous:
        example = strs[differs].iloc[0] if differs.any() else strs[has_parts].iloc[0]
        return DateAnalysis(0.0, True, example, False, empty)

    parsed = pd.to_datetime(strs, format="mixed", dayfirst=day_first, errors="coerce")
    return DateAnalysis(float(parsed.notna().mean()), False, None, day_first, parsed)
