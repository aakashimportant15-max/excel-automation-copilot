"""The whitelisted operations. Each op takes a DataFrame and params, returns a new DataFrame.

A plan is a list of {"op": name, ...params}. Only the ops below exist; anything else is rejected.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd

from core.autoclean import auto_clean
from core.ops.expr import evaluate
from core.text_utils import parse_bool, parse_number

AGGS = ("sum", "mean", "count", "min", "max", "median")
CASES = ("title", "upper", "lower", "trim")
DTYPES = ("numeric", "int", "float", "text", "bool", "datetime")
FILL_METHODS = ("value", "mean", "median", "mode")
KEEPS = ("first", "last")
JOINS = ("left", "inner")


@dataclass(frozen=True)
class OpSpec:
    name: str
    required: tuple[str, ...]
    optional: tuple[str, ...]
    run: Callable
    read_only: bool = False


def _cols(df, names, what="columns"):
    if isinstance(names, str):
        names = [names]
    if not isinstance(names, list) or not names:
        raise ValueError(f"'{what}' must be a non-empty list of column names")
    missing = [c for c in names if c not in df.columns]
    if missing:
        raise ValueError(f"column(s) not found: {', '.join(missing)}")
    return names


def _col(df, name):
    return _cols(df, [name], "column")[0]


def select_columns(df, p, ctx):
    return df[_cols(df, p["columns"])].copy()


def drop_columns(df, p, ctx):
    return df.drop(columns=_cols(df, p["columns"]))


def rename_columns(df, p, ctx):
    mapping = p["mapping"]
    if not isinstance(mapping, dict) or not mapping:
        raise ValueError("'mapping' must be a non-empty {old: new} object")
    _cols(df, list(mapping.keys()), "mapping keys")
    new_names = [mapping.get(c, c) for c in df.columns]
    if len(set(new_names)) != len(new_names):
        raise ValueError("rename would create duplicate column names")
    return df.rename(columns=mapping)


_OPS = {
    "==": lambda s, v: s == v,
    "!=": lambda s, v: s != v,
    ">": lambda s, v: s > v,
    ">=": lambda s, v: s >= v,
    "<": lambda s, v: s < v,
    "<=": lambda s, v: s <= v,
    "contains": lambda s, v: s.astype(str).str.contains(str(v), case=False, regex=False),
    "in": lambda s, v: s.isin(v if isinstance(v, list) else [v]),
}


OPERATORS = tuple(_OPS)


def filter_rows(df, p, ctx):
    col = _col(df, p["column"])
    op = p["operator"]  # not "op": that key is the step name in a plan
    if op not in _OPS:
        raise ValueError(f"filter op must be one of {', '.join(_OPS)}")
    mask = _OPS[op](df[col], p["value"]).fillna(False).astype(bool)
    return df[mask].copy()


def drop_duplicates(df, p, ctx):
    subset = _cols(df, p["subset"], "subset") if p.get("subset") else None
    keep = p.get("keep", "first")
    if keep not in KEEPS:
        raise ValueError("keep must be 'first' or 'last'")
    return df.drop_duplicates(subset=subset, keep=keep)


def fill_missing(df, p, ctx):
    col = _col(df, p["column"])
    method = p["method"]
    out = df.copy()
    if method == "value":
        if "value" not in p:
            raise ValueError("fill_missing with method 'value' needs 'value'")
        out[col] = out[col].fillna(p["value"])
    elif method in ("mean", "median"):
        if not pd.api.types.is_numeric_dtype(out[col]):
            raise ValueError(f"'{col}' is not numeric; cannot fill with {method}")
        out[col] = out[col].fillna(getattr(out[col], method)())
    elif method == "mode":
        modes = out[col].mode(dropna=True)
        if modes.empty:
            raise ValueError(f"'{col}' has no non-blank values to take a mode from")
        out[col] = out[col].fillna(modes.iloc[0])
    else:
        raise ValueError("method must be value, mean, median or mode")
    return out


def drop_missing(df, p, ctx):
    subset = _cols(df, p["columns"]) if p.get("columns") else None
    return df.dropna(subset=subset)


def standardize_text(df, p, ctx):
    cols = _cols(df, p["columns"])
    case = p.get("case", "trim")
    if case not in CASES:
        raise ValueError(f"case must be one of {', '.join(CASES)}")
    out = df.copy()
    for col in cols:
        if pd.api.types.is_numeric_dtype(out[col]) or pd.api.types.is_datetime64_any_dtype(out[col]):
            continue
        s = out[col].astype("object").where(out[col].notna(), None)
        s = s.map(lambda v: v if not isinstance(v, str) else _case(v, case))
        out[col] = s
    return out


def _case(text, case):
    import re
    text = re.sub(r"\s+", " ", text).strip()
    return {"title": text.title, "upper": text.upper, "lower": text.lower}.get(case, lambda: text)()


def parse_dates(df, p, ctx):
    col = _col(df, p["column"])
    out = df.copy()
    parsed = pd.to_datetime(out[col], format="mixed", dayfirst=bool(p.get("dayfirst", False)),
                            errors="coerce")
    bad = int((parsed.isna() & out[col].notna()).sum())
    if bad:
        raise ValueError(f"{bad} value(s) in '{col}' are not dates; fix them or drop the rows first")
    out[col] = parsed
    return out


def change_dtype(df, p, ctx):
    col = _col(df, p["column"])
    target = p["dtype"]
    if target not in DTYPES:
        raise ValueError(f"dtype must be one of {', '.join(DTYPES)}")
    out = df.copy()
    s = out[col]
    if target in ("numeric", "float", "int"):
        values = s.map(lambda v: v if isinstance(v, (int, float, np.number)) and not isinstance(v, bool)
                       else parse_number(v))
        bad = int((values.isna() & s.notna()).sum())
        if bad:
            raise ValueError(f"{bad} value(s) in '{col}' are not numbers")
        if target == "int":
            if values.dropna().mod(1).ne(0).any():
                raise ValueError(f"'{col}' has decimals; cannot convert to int")
            out[col] = values.astype("Int64")
        else:
            out[col] = values.astype("float64")
    elif target == "text":
        out[col] = s.map(lambda v: None if pd.isna(v) else str(v))
    elif target == "bool":
        values = s.map(lambda v: None if pd.isna(v) else parse_bool(v))
        bad = int((values.isna() & s.notna()).sum())
        if bad:
            raise ValueError(f"{bad} value(s) in '{col}' are not yes/no values")
        out[col] = values.astype("boolean")
    else:
        return parse_dates(df, {"column": col}, ctx)
    return out


def sort(df, p, ctx):
    by = _cols(df, p["by"], "by")
    asc = p.get("ascending", True)
    return df.sort_values(by=by, ascending=asc, kind="mergesort")


def merge(df, p, ctx):
    right_name = p["right"]
    tables = ctx.get("tables", {})
    if right_name not in tables:
        raise ValueError(f"lookup table '{right_name}' was not provided")
    right = tables[right_name]
    on = p["on"]
    how = p.get("how", "left")
    if how not in JOINS:
        raise ValueError("how must be 'left' or 'inner'")
    _cols(df, on if isinstance(on, list) else [on], "on")
    _cols(right, on if isinstance(on, list) else [on], "on (lookup table)")
    right = right.drop_duplicates(subset=on if isinstance(on, list) else [on])
    merged = df.merge(right, on=on, how=how, suffixes=("", "_lookup"))
    return merged


def group_summary(df, p, ctx):
    by = _cols(df, p["by"], "by")
    agg = p["agg"]
    if not isinstance(agg, dict) or not agg:
        raise ValueError("'agg' must be a non-empty {column: function} object")
    _cols(df, list(agg.keys()), "agg columns")
    for col, fn in agg.items():
        if fn not in AGGS:
            raise ValueError(f"aggregation '{fn}' not allowed (use {', '.join(AGGS)})")
        if fn in ("sum", "mean", "median") and not pd.api.types.is_numeric_dtype(df[col]):
            raise ValueError(f"'{col}' is not numeric; cannot {fn}")
    grouped = df.groupby(by, dropna=False)
    result = grouped.agg(**{f"{c}_{fn}": (c, fn) for c, fn in agg.items()}).reset_index()
    return result


def add_column(df, p, ctx):
    name = p["name"]
    if not isinstance(name, str) or not name.strip():
        raise ValueError("'name' must be a non-empty text")
    out = df.copy()
    out[name] = evaluate(p["expression"], df)
    return out


def describe_data(df, p, ctx):
    ctx.setdefault("outputs", {})["describe"] = df.describe(include="all").reset_index()
    return df


def run_auto_clean(df, p, ctx):
    cleaned, report = auto_clean(df, mode=p.get("mode", "safe"), steps=p.get("steps"))
    ctx.setdefault("outputs", {})["auto_clean_report"] = report
    return cleaned


SPECS: dict[str, OpSpec] = {
    "select_columns": OpSpec("select_columns", ("columns",), (), select_columns),
    "drop_columns": OpSpec("drop_columns", ("columns",), (), drop_columns),
    "rename_columns": OpSpec("rename_columns", ("mapping",), (), rename_columns),
    "filter_rows": OpSpec("filter_rows", ("column", "operator", "value"), (), filter_rows),
    "drop_duplicates": OpSpec("drop_duplicates", (), ("subset", "keep"), drop_duplicates),
    "fill_missing": OpSpec("fill_missing", ("column", "method"), ("value",), fill_missing),
    "drop_missing": OpSpec("drop_missing", (), ("columns",), drop_missing),
    "standardize_text": OpSpec("standardize_text", ("columns",), ("case",), standardize_text),
    "parse_dates": OpSpec("parse_dates", ("column",), ("dayfirst",), parse_dates),
    "change_dtype": OpSpec("change_dtype", ("column", "dtype"), (), change_dtype),
    "sort": OpSpec("sort", ("by",), ("ascending",), sort),
    "merge": OpSpec("merge", ("right", "on"), ("how",), merge),
    "group_summary": OpSpec("group_summary", ("by", "agg"), (), group_summary),
    "add_column": OpSpec("add_column", ("name", "expression"), (), add_column),
    "describe_data": OpSpec("describe_data", (), (), describe_data, read_only=True),
    "auto_clean": OpSpec("auto_clean", (), ("mode", "steps"), run_auto_clean),
}
