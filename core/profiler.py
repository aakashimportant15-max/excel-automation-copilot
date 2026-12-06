"""Column type detection: numeric, categorical, datetime, id/code, boolean, text."""

from __future__ import annotations

import re

import pandas as pd

from core.dates import analyse_dates
from core.text_utils import is_bool_word, parse_number

COLUMN_TYPES = ("numeric", "categorical", "datetime", "id", "boolean", "text")

# Names such as customer_id, invoice_no, country_code are identifiers, not quantities.
_ID_NAME_RE = re.compile(r"(^|[_\s])(id|code|sku|pin|zip|postcode|phone|mobile|number|no|ref|reference)($|[_\s])", re.I)


def is_id_name(name) -> bool:
    """True when a column name says it holds identifiers (customer_id, Phone, PIN Code, Ref)."""
    return bool(_ID_NAME_RE.search(str(name)))
# Letters and digits together, no spaces: AB123, P-0042, INV/2024/01.
_CODE_RE = re.compile(r"^(?=.*[A-Za-z])(?=.*\d)[A-Za-z0-9][A-Za-z0-9\-_/]*$")
_EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")  # contact keys: never change case


def detect_column_type(series: pd.Series, name, numeric_ratio: float = 0.9,
                       date_ratio: float = 0.9) -> str:
    if pd.api.types.is_bool_dtype(series):
        return "boolean"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    if pd.api.types.is_numeric_dtype(series):
        return "numeric"

    values = series.dropna()
    if values.empty:
        return "text"
    strs = values.astype(str).str.strip()

    # Yes/No values are a boolean even when the name says "phone" (phone_service).
    # A 0/1-only column named like an identifier (pin_code, ref_no) stays an id.
    binary_digits = strs.isin(["0", "1"]).all()
    if strs.map(is_bool_word).all() and not (is_id_name(name) and binary_digits):
        return "boolean"
    if is_id_name(name):
        return "id"
    if strs.str.fullmatch(_CODE_RE).all():
        return "id"
    if strs.str.fullmatch(_EMAIL_RE).all():
        return "id"
    numeric_share = strs.map(lambda v: parse_number(v) is not None).mean()
    if numeric_share >= numeric_ratio:
        return "numeric"
    dates = analyse_dates(strs)
    if dates.ambiguous or dates.share >= date_ratio:
        return "datetime"
    if strs.nunique() <= max(20, 0.5 * len(strs)):
        return "categorical"
    return "text"


def detect_column_types(df: pd.DataFrame, numeric_ratio: float = 0.9,
                        date_ratio: float = 0.9) -> dict[str, str]:
    return {col: detect_column_type(df[col], col, numeric_ratio, date_ratio) for col in df.columns}
