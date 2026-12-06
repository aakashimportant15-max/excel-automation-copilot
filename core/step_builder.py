"""Builds one plan step from the values a form gives (dropdowns, text boxes, checkboxes).

The Streamlit pages call this module only. Parameter lists come from the ops SPECS and the choice
lists come from the same constants the executor checks, so a step built here is a step the executor
accepts. Nothing here runs a step. It reads only column names and kinds, never cell values.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

from core.engine import validate_plan
from core.ops.expr import ExpressionError, validate_expression
from core.ops.transforms import AGGS, CASES, DTYPES, FILL_METHODS, KEEPS, OPERATORS, SPECS
from core.text_utils import parse_bool, parse_number
from core.workflows import signature_of


class StepError(ValueError):
    """The form values do not make a valid step. The message is safe to show the user."""


# Auto Clean has its own switch, describe_data has its own page, and merge needs a lookup table
# (workflows refuse it too), so the custom-step builder does not offer them.
BUILDER_OPS = tuple(name for name in SPECS if name not in ("auto_clean", "describe_data", "merge"))

LABELS = {
    "select_columns": "Keep only these columns",
    "drop_columns": "Remove columns",
    "rename_columns": "Rename columns",
    "filter_rows": "Keep rows that match",
    "drop_duplicates": "Remove duplicate rows",
    "fill_missing": "Fill blank cells",
    "drop_missing": "Remove rows with blanks",
    "standardize_text": "Clean text (spaces, capitals)",
    "parse_dates": "Convert to dates",
    "change_dtype": "Change column type",
    "sort": "Sort rows",
    "group_summary": "Summarise by group",
    "add_column": "Add a calculated column",
}

_CHOICES = {"operator": OPERATORS, "method": FILL_METHODS, "keep": KEEPS, "case": CASES, "dtype": DTYPES}
_KINDS = {
    "columns": "columns", "subset": "columns", "by": "columns",
    "column": "column",
    "operator": "choice", "method": "choice", "keep": "choice", "case": "choice", "dtype": "choice",
    "value": "value", "dayfirst": "bool", "ascending": "bool",
    "mapping": "mapping", "agg": "agg", "name": "text", "expression": "expression",
}
_DEFAULTS = {"dayfirst": False, "ascending": True, "keep": "first", "case": "trim"}
_NUMERIC_AGGS = ("sum", "mean", "median")


@dataclass(frozen=True)
class Field:
    name: str
    kind: str
    required: bool
    choices: tuple[str, ...] = ()
    default: Any = None


def fields_for(op: str) -> list[Field]:
    """The form fields for one op, in the order the executor reads them."""
    if op not in BUILDER_OPS:
        raise StepError(f"'{op}' is not available in the step builder")
    spec = SPECS[op]
    names = [(n, True) for n in spec.required] + [(n, False) for n in spec.optional]
    return [Field(n, _KINDS[n], req, _CHOICES.get(n, ()), _DEFAULTS.get(n)) for n, req in names]


def column_kinds(df: pd.DataFrame) -> dict[str, str]:
    """number, text, date, bool or other, for each column name."""
    return signature_of(df)["kinds"]


def _text(raw: Any) -> str | None:
    if raw is None:
        return None
    text = str(raw).strip()
    return text or None


def _column(name: Any, columns: list[str]) -> str:
    text = _text(name)
    if text is None or text not in columns:
        raise StepError(f"'{name}' is not a column in this file")
    return text


def _convert(text: str, kind: str, column: str) -> Any:
    """Turns a typed value into the column's kind, the same way the executor compares values."""
    if kind == "number":
        number = parse_number(text)
        if number is None:
            raise StepError(f"Type a number for '{column}'.")
        return number
    if kind == "bool":
        flag = parse_bool(text)
        if flag is None:
            raise StepError(f"Type yes or no for '{column}'.")
        return flag
    return text


def _clean(field: Field, raw: Any, step: dict, columns: list[str], kinds: dict[str, str]) -> Any:
    """Returns the cleaned value, or None when the field was left empty."""
    kind = field.kind
    if kind == "column":
        return None if _text(raw) is None else _column(raw, columns)
    if kind == "columns":
        items = [raw] if isinstance(raw, str) else list(raw or [])
        names = [_column(item, columns) for item in items if _text(item) is not None]
        return names or None
    if kind == "choice":
        text = _text(raw)
        if text is None:
            return None
        if text not in field.choices:
            raise StepError(f"'{field.name}' must be one of {', '.join(field.choices)}")
        return text
    if kind == "bool":
        if raw is None:
            return None
        if not isinstance(raw, bool):
            raise StepError(f"'{field.name}' must be yes or no")
        return raw
    if kind == "text":
        return _text(raw)
    if kind == "expression":
        text = _text(raw)
        if text is None:
            return None
        try:
            validate_expression(text, columns)
        except ExpressionError as exc:
            raise StepError(str(exc)) from exc
        return text
    if kind == "mapping":
        if not isinstance(raw, dict):
            raise StepError("'mapping' must be old and new names")
        pairs = {_column(old, columns): _text(new) for old, new in raw.items() if _text(new) is not None}
        if not pairs:
            return None
        new_names = [pairs.get(c, c) for c in columns]
        if len(set(new_names)) != len(new_names):
            raise StepError("Two columns would get the same name.")
        return pairs
    if kind == "agg":
        if not isinstance(raw, dict):
            raise StepError("'agg' must be column and function pairs")
        pairs = {}
        for col, fn in raw.items():
            if _text(fn) is None:
                continue
            column = _column(col, columns)
            if fn not in AGGS:
                raise StepError(f"Pick one of {', '.join(AGGS)}")
            pairs[column] = fn
        return pairs or None
    if kind == "value":
        return _value(raw, step, kinds)
    raise StepError(f"'{field.name}' has no rule")  # unreachable while _KINDS covers SPECS


def _value(raw: Any, step: dict, kinds: dict[str, str]) -> Any:
    text = _text(raw)
    if text is None:
        return None
    column = step.get("column")
    kind = kinds.get(column, "other")
    if step["op"] == "filter_rows":
        operator = step["operator"]
        if kind == "date" and operator in ("contains", "in"):
            raise StepError(f"'{operator}' is not available for date columns; use =, !=, > or <.")
        if operator == "in":
            parts = [p.strip() for p in text.split(",") if p.strip()]
            if not parts:
                raise StepError("Type one or more values, separated by commas.")
            return [_convert(p, kind, column) for p in parts]
    return _convert(text, kind, column)


def _check_types(step: dict, kinds: dict[str, str]) -> None:
    """Checks that numeric functions are used on number columns, as the executor would at run time."""
    if step["op"] == "fill_missing" and step.get("method") in ("mean", "median"):
        if kinds.get(step["column"]) != "number":
            raise StepError(f"'{step['column']}' is not a number column; use mode or a fixed value.")
    if step["op"] == "group_summary":
        for col, fn in step["agg"].items():
            if fn in _NUMERIC_AGGS and kinds.get(col) != "number":
                raise StepError(f"'{col}' is not a number column; {fn} needs numbers.")


def build_step(op: str, values: dict[str, Any], df: pd.DataFrame) -> dict[str, Any]:
    """Returns one plan step for op, built from the form values and checked against df's columns.

    Empty optional fields are left out, so the executor's defaults apply. Raises StepError with a
    message the user can read.
    """
    fields = fields_for(op)
    names = {f.name for f in fields}
    unknown = sorted(k for k, v in values.items() if k not in names and v not in (None, "", [], {}))
    if unknown:
        raise StepError(f"'{op}' has no field(s): {', '.join(unknown)}")
    columns = [str(c) for c in df.columns]
    kinds = column_kinds(df)
    step: dict[str, Any] = {"op": op}
    for field in fields:
        value = _clean(field, values.get(field.name), step, columns, kinds)
        if value is None:
            if field.required:
                raise StepError(f"'{field.name}' is required")
            continue
        step[field.name] = value
    if op == "fill_missing":
        if step.get("method") == "value":
            if "value" not in step:
                raise StepError("Type the value to fill blank cells with.")
        else:
            step.pop("value", None)
    _check_types(step, kinds)
    errors = validate_plan([step])
    if errors:
        raise StepError(errors[0])
    return step
