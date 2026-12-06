"""Plain-language text for each plan step. Template-based: no LLM, and no cell values are read.

Names and values are shown with repr(), so every explanation stays on one line.
"""

from __future__ import annotations

from typing import Any

from core.engine import validate_plan

_OPERATOR_TEXT = {
    "==": "is",
    "!=": "is not",
    ">": "is greater than",
    ">=": "is at least",
    "<": "is less than",
    "<=": "is at most",
    "contains": "contains",
    "in": "is one of",
}
_AGG_TEXT = {"sum": "sum", "mean": "average", "count": "count", "min": "minimum",
             "max": "maximum", "median": "median"}


def _q(value: Any) -> str:
    return repr(value)


def _names(values: Any) -> str:
    if isinstance(values, str):
        values = [values]
    return ", ".join(_q(v) for v in values)


def _select(p):
    return f"Keeps only these columns: {_names(p['columns'])}. Other columns are removed."


def _drop(p):
    return f"Removes these columns: {_names(p['columns'])}."


def _rename(p):
    pairs = ", ".join(f"{_q(old)} -> {_q(new)}" for old, new in p["mapping"].items())
    return f"Renames columns: {pairs}."


def _filter(p):
    if p["operator"] not in _OPERATOR_TEXT:
        raise ValueError(f"filter op must be one of {', '.join(_OPERATOR_TEXT)}")
    text = f"Keeps rows where {_q(p['column'])} {_OPERATOR_TEXT[p['operator']]} {_q(p['value'])}."
    if p["operator"] == "!=":
        return text + " Rows with a blank cell are kept."
    return text + " Rows that do not match, including blanks, are removed."


def _dedupe(p):
    where = f"comparing {_names(p['subset'])}" if p.get("subset") else "comparing all columns"
    keep = "first" if p.get("keep", "first") == "first" else "last"
    return f"Removes repeated rows, {where}; the {keep} copy is kept."


def _fill(p):
    if p["method"] == "value":
        return f"Fills blank cells in {_q(p['column'])} with {_q(p.get('value'))}."
    return f"Fills blank cells in {_q(p['column'])} with the {_q(p['method'])} of the column."


def _drop_missing(p):
    if p.get("columns"):
        return f"Removes rows with a blank in {_names(p['columns'])}."
    return "Removes rows with a blank in any column."


def _standardize(p):
    case = p.get("case", "trim")
    change = "only trims extra spaces" if case == "trim" else f"trims spaces and changes case to {_q(case)}"
    return f"In {_names(p['columns'])} {change}. Numbers and dates are left alone."


def _parse_dates(p):
    day = " (day first)" if p.get("dayfirst") else ""
    return f"Converts {_q(p['column'])} to dates{day}. Stops if any value is not a date."


def _change_dtype(p):
    return f"Changes the type of {_q(p['column'])} to {_q(p['dtype'])}."


def _sort(p):
    asc = p.get("ascending", True)
    order = "ascending" if asc is True else "descending" if asc is False else "mixed order per column"
    return f"Sorts rows by {_names(p['by'])}, {order}."


def _merge(p):
    how = "keeps every row; rows with no match get blanks" if p.get("how", "left") == "left" \
        else "keeps only matching rows"
    return f"Adds columns from lookup table {_q(p['right'])} matched on {_q(p['on'])}; {how}."


def _group(p):
    parts = ", ".join(f"{_AGG_TEXT.get(fn, _q(fn))} of {_q(col)}" for col, fn in p["agg"].items())
    return f"Groups rows by {_names(p['by'])} and calculates {parts}. The result replaces the table."


def _add(p):
    return f"Adds column {_q(p['name'])} = {_q(p['expression'])}."


def _describe(_p):
    return "Shows a summary of every column. The data is not changed."


def _auto_clean(p):
    text = f"Runs Auto Clean in {_q(p.get('mode', 'safe'))} mode."
    if p.get("steps"):
        text += f" Only these steps: {_names(p['steps'])}."
    return text


_EXPLAIN = {
    "select_columns": _select,
    "drop_columns": _drop,
    "rename_columns": _rename,
    "filter_rows": _filter,
    "drop_duplicates": _dedupe,
    "fill_missing": _fill,
    "drop_missing": _drop_missing,
    "standardize_text": _standardize,
    "parse_dates": _parse_dates,
    "change_dtype": _change_dtype,
    "sort": _sort,
    "merge": _merge,
    "group_summary": _group,
    "add_column": _add,
    "describe_data": _describe,
    "auto_clean": _auto_clean,
}

AUTO_CLEAN_FIRST_TEXT = "Runs Auto Clean with the saved settings (safe steps; risky items are only suggested)."


def explain_step(step: dict) -> str:
    """One sentence describing what a validated step does."""
    return _EXPLAIN[step["op"]](step)


def explain_plan(plan: list[dict], auto_clean_first: bool = False) -> list[str]:
    """Numbered sentences for a whole plan. Raises ValueError if the plan is not valid."""
    errors = validate_plan(plan)
    if errors:
        raise ValueError(errors[0])
    lines = []
    if auto_clean_first:
        lines.append(AUTO_CLEAN_FIRST_TEXT)
    lines.extend(explain_step(step) for step in plan)
    return [f"Step {n}: {text}" for n, text in enumerate(lines, start=1)]
