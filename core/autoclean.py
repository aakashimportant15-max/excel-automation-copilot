"""Auto Clean recipe. Safe steps (S1-S8) run on a copy; risky steps (R1-R6) are only suggested.

The input DataFrame is never modified. Each run returns (cleaned_copy, CleanReport).
"""

from __future__ import annotations

import difflib
import re

import numpy as np
import pandas as pd

from core.config import load_config
from core.dates import analyse_dates
from core.profiler import detect_column_types
from core.report import CleanReport
from core.text_utils import parse_bool, parse_number, to_snake, unique_names

SAFE_STEPS = ("S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8")
RISKY_STEPS = ("R1", "R2", "R3", "R4", "R5", "R6")
MODES = ("safe", "standard", "custom")


def auto_clean(df: pd.DataFrame, mode: str = "safe", steps: list[str] | None = None,
               config: dict | None = None) -> tuple[pd.DataFrame, CleanReport]:
    """mode: safe (S1-S8), standard (safe + risky suggestions), custom (chosen steps only)."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    cfg = config or load_config()
    if mode == "custom":
        chosen = {s.upper() for s in (steps or [])}
        unknown = chosen - set(SAFE_STEPS) - set(RISKY_STEPS)
        if unknown:
            raise ValueError(f"Unknown Auto Clean steps: {sorted(unknown)}")
    else:
        chosen = set(SAFE_STEPS)

    report = CleanReport(rows_before=len(df), cols_before=df.shape[1])
    out = df.copy()
    tokens = {str(t).strip().lower() for t in cfg["missing_tokens"]}

    if "S1" in chosen:
        out = _clean_names(out, report)
    types = detect_column_types(out)  # after names are fixed, before placeholders hide values
    if "S8" in chosen:
        out = _placeholder_to_blank(out, tokens, report)
        types = detect_column_types(out)
    if "S2" in chosen:
        out = _standardize_text(out, types, cfg, report)
    if "S3" in chosen:
        out = _drop_blank_rows_cols(out, report)
    if "S5" in chosen:
        out = _convert_numbers(out, types, cfg, report)
    if "S6" in chosen:
        out = _unify_dates(out, types, cfg, report)
    if "S7" in chosen:
        out = _unify_booleans(out, types, report)
    if "S4" in chosen:
        out = _drop_duplicates(out, report)

    if mode == "standard" or chosen & set(RISKY_STEPS):
        _suggest_risky(out, detect_column_types(out), cfg, report)

    report.rows_after = len(out)
    report.cols_after = out.shape[1]
    return out, report


def _is_text(series: pd.Series) -> bool:
    """True for text columns. Works with object dtype and pandas 3 'str' dtype."""
    return not (pd.api.types.is_numeric_dtype(series)
                or pd.api.types.is_bool_dtype(series)
                or pd.api.types.is_datetime64_any_dtype(series))


# --- Safe steps -------------------------------------------------------------

def _clean_names(df: pd.DataFrame, report: CleanReport) -> pd.DataFrame:
    new = unique_names([to_snake(c) for c in df.columns])
    for old, name in zip(df.columns, new):
        if str(old) != name:
            report.renamed[str(old)] = name
    report.add("S1", len(report.renamed), f"Renamed {len(report.renamed)} column name(s) to snake_case")
    out = df.copy()
    out.columns = new
    return out


def _placeholder_to_blank(df, tokens, report):
    out = df.copy()
    for col in out.columns:
        if not _is_text(out[col]):
            continue
        mask = out[col].map(lambda v: isinstance(v, str) and v.strip().lower() in tokens).astype(bool)
        n = int(mask.sum())
        if n:
            out.loc[mask, col] = np.nan
            report.add("S8", n, f"'{col}': {n} placeholder value(s) (NA, -, null...) set to blank", col)
    return out


def _standardize_text(df, types, cfg, report):
    out = df.copy()
    case = cfg["text"]["case"]
    skip = set(cfg["text"]["skip_types"])
    for col in out.columns:
        if types.get(col) in skip or not _is_text(out[col]):
            continue
        before = out[col]
        after = before.map(lambda v: _clean_text(v, case))
        changed = int(((before.astype(str) != after.astype(str)) & before.notna()).sum())
        if changed:
            out[col] = after
            report.add("S2", changed, f"'{col}': {changed} text value(s) trimmed/case-standardised", col)
    return out


def _clean_text(value, case):
    if not isinstance(value, str):
        return value
    text = re.sub(r"\s+", " ", value).strip()
    if case == "title":
        return text.title()
    if case == "upper":
        return text.upper()
    if case == "lower":
        return text.lower()
    return text


def _drop_blank_rows_cols(df, report):
    out = df.dropna(how="all")
    rows = len(df) - len(out)
    empty_cols = [c for c in out.columns if out[c].isna().all()]
    out = out.drop(columns=empty_cols)
    report.add("S3", rows, f"Removed {rows} completely blank row(s)")
    if empty_cols:
        names = ", ".join(map(str, empty_cols))
        report.add("S3", len(empty_cols), f"Removed {len(empty_cols)} completely blank column(s): {names}")
    return out


def _convert_numbers(df, types, cfg, report):
    out = df.copy()
    min_ratio = cfg["numeric_conversion_min_ratio"]
    for col in out.columns:
        if types.get(col) != "numeric" or not _is_text(out[col]):
            continue
        values = out[col].dropna()
        if values.empty:
            continue
        strs = values.astype(str).str.strip()
        ok = strs.map(lambda v: parse_number(v) is not None).astype(bool)
        if ok.mean() <= min_ratio:
            report.skip(col, "numeric-looking text, but not consistent enough to convert")
            continue
        has_pct = bool(strs.str.endswith("%").any())
        has_plain = bool((ok & ~strs.str.endswith("%")).any())
        if has_pct and has_plain:
            report.skip(col, "mixes '%' values with plain numbers; left as-is to avoid a wrong scale")
            continue
        out[col] = out[col].map(_to_float_or_keep)
        converted = int(ok.sum())
        msg = f"'{col}': {converted} text value(s) converted to numbers"
        if has_pct:
            msg += " ('%' values stored as fractions, 12% -> 0.12)"
        report.add("S5", converted, msg, col)
        left = int((~ok).sum())
        if left:
            report.skip(col, f"{left} value(s) could not be read as numbers and were kept as text")
    return out


def _to_float_or_keep(value):
    if not isinstance(value, str):
        return value
    number = parse_number(value)
    return value if number is None else number


def _unify_dates(df, types, cfg, report):
    out = df.copy()
    fmt = cfg["dates"]["target_format"]
    for col in out.columns:
        if types.get(col) != "datetime" or not _is_text(out[col]):
            continue
        analysis = analyse_dates(out[col])
        if analysis.ambiguous:
            report.skip(col, f"ambiguous day/month order (e.g. '{analysis.example}'); needs your choice (R4)")
            continue
        if analysis.share < cfg["dates"]["min_ratio"]:
            report.skip(col, "mixed date formats; not converted")
            continue
        parsed = pd.to_datetime(out[col], format="mixed", dayfirst=analysis.dayfirst, errors="coerce")
        changed = int(out[col].notna().sum())
        out[col] = parsed
        report.add("S6", changed, f"'{col}': {changed} date value(s) unified to a real date (YYYY-MM-DD)", col)
    return out


def _unify_booleans(df, types, report):
    out = df.copy()
    for col in out.columns:
        if types.get(col) != "boolean" or not _is_text(out[col]):
            continue
        values = out[col].dropna()
        if values.map(lambda v: parse_bool(v) is None).any():
            continue
        out[col] = out[col].map(lambda v: parse_bool(v) if isinstance(v, str) else v)
        report.add("S7", int(len(values)), f"'{col}': {len(values)} value(s) unified to TRUE/FALSE", col)
    return out


def _drop_duplicates(df, report):
    out = df.drop_duplicates(keep="first")
    removed = len(df) - len(out)
    report.add("S4", removed, f"Removed {removed} exact duplicate row(s)")
    return out


# --- Risky steps: suggestions only, never applied here ----------------------

def _suggest_risky(df, types, cfg, report):
    sg = cfg["suggest_only"]
    if len(df) == 0:
        return
    for col in df.columns:
        miss_pct = df[col].isna().mean() * 100
        if miss_pct >= sg["missing_pct_drop"]:
            report.suggest("R5", col, f"{miss_pct:.0f}% empty: consider dropping this column")
        elif miss_pct > sg["missing_pct_suggest"]:
            report.suggest("R1", col, f"{miss_pct:.1f}% missing: choose fill (mean/median/mode) or leave blank")

        if types.get(col) == "numeric":
            _suggest_outliers(df[col], col, sg["outlier_iqr_factor"], report)
        elif types.get(col) == "categorical":
            _suggest_fuzzy(df[col], col, sg["fuzzy_match_pct"], report)
        elif types.get(col) == "datetime" and _is_text(df[col]):
            analysis = analyse_dates(df[col])
            if analysis.ambiguous:
                report.suggest("R4", col, f"Day/month order unclear (e.g. '{analysis.example}'): please confirm")

    key_cols = [c for c in df.columns if types.get(c) != "id"]
    if key_cols and len(key_cols) < df.shape[1]:
        near = int(df.duplicated(subset=key_cols, keep=False).sum() - df.duplicated(keep=False).sum())
        if near > 0:
            report.suggest("R6", "", f"{near} row(s) look like near-duplicates (same values except ID columns)")


def _suggest_outliers(series, col, factor, report):
    nums = pd.to_numeric(series, errors="coerce").dropna()
    if len(nums) < 8:
        return
    q1, q3 = nums.quantile([0.25, 0.75])
    iqr = q3 - q1
    if iqr <= 0:
        return
    flagged = int(((nums < q1 - factor * iqr) | (nums > q3 + factor * iqr)).sum())
    if flagged:
        report.suggest("R2", col, f"{flagged} possible outlier(s) flagged; not removed")


def _suggest_fuzzy(series, col, threshold, report):
    uniques = sorted({str(v) for v in series.dropna().unique()})[:200]
    cutoff = threshold / 100
    for i, a in enumerate(uniques):
        for b in uniques[i + 1:]:
            if a.lower() == b.lower():
                continue
            if difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio() >= cutoff:
                report.suggest("R3", col, f"Similar values '{a}' and '{b}': merge into one?")
