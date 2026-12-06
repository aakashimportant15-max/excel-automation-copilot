"""Plain-language summary of a table (Data Explainer). Read-only: the table is never changed.

Rules:
- Every number comes from pandas and is stored in a `facts` dict first.
- The text is a fixed template that only formats those facts. No LLM, no guessing.
- Column meanings come from the data dictionary. Missing ones are shown as "no meaning recorded".
- Dates are used only when they are unambiguous (see core/dates.py). Ambiguous dates are skipped.
- Column names are expected to be unique (the engine guarantees this).
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from core.data_dictionary import meaning_of
from core.dates import analyse_dates
from core.profiler import detect_column_types, is_id_name
from core.report import CleanReport
from core.text_utils import parse_number

MAX_CATEGORY_UNIQUE = 50   # more distinct values than this is not a useful "top values" list
MAX_CATEGORY_COLUMNS = 3
TOP_VALUES = 3
MIN_OUTLIER_VALUES = 8     # below this, IQR outliers are noise
OUTLIER_IQR_FACTOR = 1.5   # same default as config outlier_iqr_factor
TOP_MISSING = 5
DATE_SHARE = 0.9           # same default as config dates.min_ratio


def _numbers(series: pd.Series) -> pd.Series:
    """Float values for a column. Text such as "1,20,000" or "12%" goes through parse_number."""
    if pd.api.types.is_numeric_dtype(series):
        return pd.to_numeric(series, errors="coerce").astype("float64")
    return series.map(parse_number).astype("float64")


def _dates(series: pd.Series) -> pd.Series | None:
    """Parsed dates aligned to the series index, or None when the column is not reliably dated."""
    if pd.api.types.is_datetime64_any_dtype(series):
        return series
    analysis = analyse_dates(series)
    if analysis.ambiguous or analysis.share < DATE_SHARE:
        return None
    return analysis.parsed.reindex(series.index)


def _is_quantity(name, kind: str) -> bool:
    return kind == "numeric" and not is_id_name(name)


def describe(df: pd.DataFrame, dictionary: dict | None = None,
             report: CleanReport | None = None) -> dict[str, Any]:
    """Computes the facts. Output is plain JSON-style data (strings, numbers, lists, dicts)."""
    dictionary = dictionary or {}
    types = detect_column_types(df)
    rows = int(len(df))
    facts: dict[str, Any] = {
        "rows": rows,
        "columns": int(df.shape[1]),
        "column_list": [],
        "dates": None,
        "numeric": [],
        "categories": [],
        "trend": None,
        "outliers": [],
        "iqr_factor": OUTLIER_IQR_FACTOR,
        "quality": {},
    }
    for col in df.columns:
        entry = dictionary.get(col) or {}
        facts["column_list"].append({
            "name": str(col), "type": types[col],
            "meaning": meaning_of(dictionary, col), "unit": entry.get("unit", ""),
        })

    dated = _first_dates(df, types)
    if dated is not None:
        name, parsed = dated
        facts["dates"] = {"column": str(name), "start": parsed.min().strftime("%Y-%m-%d"),
                          "end": parsed.max().strftime("%Y-%m-%d")}

    quantities = {}
    for col in df.columns:
        if not _is_quantity(col, types[col]):
            continue
        vals = _numbers(df[col]).dropna()
        if vals.empty:
            continue
        quantities[col] = vals
        facts["numeric"].append({
            "column": str(col), "count": int(len(vals)), "sum": round(float(vals.sum()), 2),
            "mean": round(float(vals.mean()), 2), "min": round(float(vals.min()), 2),
            "max": round(float(vals.max()), 2),
        })

    facts["categories"] = _categories(df, types)
    if dated is not None and quantities:
        facts["trend"] = _trend(df, dated, quantities)
    facts["outliers"] = _outliers(quantities)
    facts["quality"] = _quality(df, rows, report)
    return facts


def _first_dates(df: pd.DataFrame, types: dict[str, str]):
    for col in df.columns:
        if types[col] != "datetime":
            continue
        parsed = _dates(df[col])
        if parsed is not None and parsed.notna().any():
            return col, parsed
    return None


def _categories(df: pd.DataFrame, types: dict[str, str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for col in df.columns:
        if len(out) >= MAX_CATEGORY_COLUMNS:
            break
        if types[col] != "categorical" or is_id_name(col):
            continue
        values = df[col].dropna()
        if values.nunique() > MAX_CATEGORY_UNIQUE or values.empty:
            continue
        counts = values.value_counts()
        total = int(counts.sum())
        top = [{"value": str(val), "count": int(n), "share": round(n / total * 100, 1)}
               for val, n in counts.head(TOP_VALUES).items()]
        out.append({"column": str(col), "unique": int(values.nunique()), "top": top})
    return out


def _trend(df: pd.DataFrame, dated, quantities: dict[str, pd.Series]) -> dict[str, Any] | None:
    """Latest calendar month against the month before it, for the first quantity column."""
    date_col, parsed = dated
    num_col = next(iter(quantities))
    frame = pd.DataFrame({"v": _numbers(df[num_col]), "d": parsed}).dropna()
    if frame.empty:
        return None
    monthly = frame.groupby(frame["d"].dt.to_period("M"))["v"].sum().sort_index()
    if len(monthly) < 2:
        return None
    last, prev = float(monthly.iloc[-1]), float(monthly.iloc[-2])
    change = None if prev == 0 else round((last - prev) / abs(prev) * 100, 1)
    return {"column": str(num_col), "date_column": str(date_col),
            "period": str(monthly.index[-1]), "previous_period": str(monthly.index[-2]),
            "last": round(last, 2), "previous": round(prev, 2), "change_pct": change}


def _outliers(quantities: dict[str, pd.Series]) -> list[dict[str, Any]]:
    out = []
    for col, vals in quantities.items():
        if len(vals) < MIN_OUTLIER_VALUES:
            continue
        q1, q3 = vals.quantile(0.25), vals.quantile(0.75)
        iqr = q3 - q1
        if iqr <= 0:  # nearly constant column: any difference would look like an outlier
            continue
        low, high = q1 - OUTLIER_IQR_FACTOR * iqr, q3 + OUTLIER_IQR_FACTOR * iqr
        count = int(((vals < low) | (vals > high)).sum())
        if count:
            out.append({"column": str(col), "count": count})
    return out


def _quality(df: pd.DataFrame, rows: int, report: CleanReport | None) -> dict[str, Any]:
    missing_counts = df.isna().sum()
    missing = [{"column": str(col), "missing": int(n), "pct": round(n / rows * 100, 1)}
               for col, n in missing_counts.items() if n > 0]
    missing.sort(key=lambda d: (-d["missing"], d["column"]))
    quality: dict[str, Any] = {
        "duplicate_rows": int(df.duplicated().sum()),
        "missing": missing[:TOP_MISSING],
        "missing_columns": len(missing),
    }
    if report is not None:
        quality["auto_clean"] = {
            "changes": int(sum(a.count for a in report.actions)),
            "suggestions": len(report.suggestions),
        }
    return quality


def compare(current: dict[str, Any], previous: dict[str, Any] | None) -> dict[str, Any] | None:
    """Changes since a previous summary of the same data (for example the last run)."""
    if previous is None:
        return None
    prev_numeric = {n["column"]: n for n in previous.get("numeric", [])}
    changes = []
    for item in current["numeric"]:
        before = prev_numeric.get(item["column"])
        if before and before["sum"] != 0:
            changes.append({
                "column": item["column"], "sum": item["sum"], "previous_sum": before["sum"],
                "change_pct": round((item["sum"] - before["sum"]) / abs(before["sum"]) * 100, 1),
            })
    return {"rows": current["rows"] - previous["rows"], "previous_rows": previous["rows"],
            "numeric": changes}


def render(facts: dict[str, Any], comparison: dict[str, Any] | None = None) -> str:
    """Markdown text built only from facts (and the comparison) using fixed sentences."""
    out = ["## Overview",
           f"- {facts['rows']:,} rows and {facts['columns']} columns."]
    if facts["dates"]:
        d = facts["dates"]
        out.append(f"- Dates in '{d['column']}' run from {d['start']} to {d['end']}.")

    out += ["", "## Columns"]
    for col in facts["column_list"]:
        unit = f" [{col['unit']}]" if col["unit"] else ""
        meaning = f": {col['meaning']}" if col["meaning"] else " - no meaning recorded"
        out.append(f"- {col['name']} ({col['type']}){unit}{meaning}")

    if facts["numeric"] or facts["categories"] or facts["trend"]:
        out += ["", "## Key numbers"]
    for n in facts["numeric"]:
        out.append(f"- {n['column']}: total {n['sum']:,.2f}, average {n['mean']:,.2f}, "
                   f"min {n['min']:,.2f}, max {n['max']:,.2f}.")
    for cat in facts["categories"]:
        tops = ", ".join(f"{t['value']} ({t['share']}%)" for t in cat["top"])
        out.append(f"- {cat['column']}: most common values are {tops}.")
    t = facts["trend"]
    if t and t["change_pct"] is not None:
        out.append(f"- {t['column']} in {t['period']} is {t['change_pct']:+.1f}% against "
                   f"{t['previous_period']} ({t['last']:,.2f} vs {t['previous']:,.2f}).")
    for o in facts["outliers"]:
        out.append(f"- {o['column']}: {o['count']} value(s) lie outside the usual range "
                   f"(more than {facts['iqr_factor']} x IQR from the middle half). Check these rows.")

    q = facts["quality"]
    out += ["", "## Data quality",
            f"- {q['duplicate_rows']} exact duplicate row(s)."]
    for m in q["missing"]:
        out.append(f"- Missing values in {m['column']}: {m['missing']} ({m['pct']}%).")
    if "auto_clean" in q:
        ac = q["auto_clean"]
        out.append(f"- Auto Clean made {ac['changes']} change(s) and has "
                   f"{ac['suggestions']} suggestion(s) waiting for review.")

    if comparison:
        out += ["", "## Compared with the previous run",
                f"- Rows: {comparison['rows']:+,} (previous {comparison['previous_rows']:,})."]
        for c in comparison["numeric"]:
            out.append(f"- {c['column']} total: {c['change_pct']:+.1f}% "
                       f"({c['previous_sum']:,.2f} to {c['sum']:,.2f}).")
    return "\n".join(out) + "\n"
