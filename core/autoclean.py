"""Auto Clean recipe. Safe steps (S1-S8) run on a copy; risky steps (R1-R6) are only suggested.

The input DataFrame is never modified. Each run returns (cleaned_copy, CleanReport).
"""

from __future__ import annotations

import difflib
import re

import numpy as np
import pandas as pd

from core.config import DEFAULT_MAX_DELETE_RATIO, load_config
from core.dates import analyse_dates
from core.profiler import detect_column_types
from core.report import CleanReport
from core.text_utils import (parse_bool, parse_number, standardize_text_value, to_snake,
                             unique_names)

SAFE_STEPS = ("S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8")
RISKY_STEPS = ("R1", "R2", "R3", "R4", "R5", "R6")
MODES = ("safe", "standard", "custom")

_WHOLE_RE = re.compile(r"[-+]?\d+")
_BINARY_RE = re.compile(r"[01]")
_TOTAL_RE = re.compile(r"^\s*(grand\s+|sub\s*)?total\s*:?\s*$", re.IGNORECASE)


def auto_clean(df: pd.DataFrame, mode: str | None = None, steps: list[str] | None = None,
               config: dict | None = None) -> tuple[pd.DataFrame, CleanReport]:
    """mode: safe (S1-S8), standard (safe + risky suggestions), custom (chosen steps only).

    mode=None uses the config value (default 'safe'). steps is only allowed with mode='custom'.
    config['disabled_steps'] switches off safe/standard steps; custom mode ignores it.
    """
    cfg = config or load_config()
    mode = mode or cfg.get("mode", "safe")
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    disabled = {str(s).upper() for s in (cfg.get("disabled_steps") or [])}
    bad = disabled - set(SAFE_STEPS) - set(RISKY_STEPS)
    if bad:
        raise ValueError(f"Unknown step code(s) in disabled_steps: {sorted(bad)}")
    if mode == "custom":
        chosen = {s.upper() for s in (steps or [])}
        unknown = chosen - set(SAFE_STEPS) - set(RISKY_STEPS)
        if unknown:
            raise ValueError(f"Unknown Auto Clean steps: {sorted(unknown)}")
        risky = chosen & set(RISKY_STEPS)
        chosen = chosen & set(SAFE_STEPS)
    else:
        if steps:
            raise ValueError("steps can only be chosen with mode='custom'")
        chosen = set(SAFE_STEPS) - disabled
        risky = (set(RISKY_STEPS) if mode == "standard" else set()) - disabled

    report = CleanReport(rows_before=len(df), cols_before=df.shape[1],
                         delete_limit=float(cfg.get("max_delete_ratio", DEFAULT_MAX_DELETE_RATIO)))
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
        out = _drop_blank_rows_cols(out, cfg, report)
    if "S5" in chosen:
        out = _convert_numbers(out, types, cfg, report)
    if "S6" in chosen:
        out = _unify_dates(out, types, cfg, report)
    if "S7" in chosen:
        out = _unify_booleans(out, types, cfg, report)
    if "S4" in chosen:
        out = _drop_duplicates(out, report)

    if risky:
        _suggest_risky(out, detect_column_types(out), cfg, report, risky)

    report.rows_after = len(out)
    report.cols_after = out.shape[1]
    return out, report


def _is_text(series: pd.Series) -> bool:
    """True for text columns. Works with object dtype and pandas 3 'str' dtype."""
    return not (pd.api.types.is_numeric_dtype(series)
                or pd.api.types.is_bool_dtype(series)
                or pd.api.types.is_datetime64_any_dtype(series))


def _name_has_hint(name, hints) -> bool:
    """True when a snake_case column name contains one of the hint words as a whole word."""
    if not hints:
        return False
    pattern = r"(^|_)(" + "|".join(re.escape(str(h).lower()) for h in hints) + r")(_|$)"
    return re.search(pattern, str(name).lower()) is not None


def _is_plain_codes(series: pd.Series, name, cfg) -> bool:
    """Text column whose values are all whole numbers and whose name is not quantity-like.

    Such columns (e.g. ref numbers, zip codes) are kept as text so leading zeros survive.
    """
    if not _is_text(series):
        return False
    values = series.dropna().astype(str).str.strip()
    if values.empty:
        return False
    return bool(values.str.fullmatch(_WHOLE_RE).all()) and not _name_has_hint(
        name, cfg["numeric_name_hints"])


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
        if not _is_text(out[col]):
            continue
        before = out[col]
        keep = cfg["text"].get("keep_upper", [])
        after = before.map(lambda v: standardize_text_value(v, case, keep))
        changed = int(((before.astype(str) != after.astype(str)) & before.notna()).sum())
        if not changed:
            continue
        if types.get(col) in skip:
            report.skip(col, f"identifier/code column: {changed} value(s) would change; left unchanged")
            continue
        out[col] = after
        report.add("S2", changed, f"'{col}': {changed} text value(s) trimmed/case-standardised", col)
    return out


def _drop_blank_rows_cols(df, cfg, report):
    if not cfg.get("blank_row_col", {}).get("drop", True):
        return df
    out = df.dropna(how="all")
    report.add("S3", len(df) - len(out), f"Removed {len(df) - len(out)} completely blank row(s)")
    empty_cols = [c for c in out.columns if out[c].isna().all()]
    out = out.drop(columns=empty_cols)
    if empty_cols:
        names = ", ".join(map(str, empty_cols))
        report.add("S3", len(empty_cols), f"Removed {len(empty_cols)} completely blank column(s): {names}")
    return out


def _convert_numbers(df, types, cfg, report):
    out = df.copy()
    min_ratio = cfg["numeric_conversion_min_ratio"]
    for col in out.columns:
        kind = types.get(col)
        if kind == "id" and _is_text(out[col]):
            values = out[col].dropna()
            if len(values) and values.astype(str).str.strip().str.fullmatch(_WHOLE_RE).all():
                report.skip(col, "numeric-looking identifiers; kept as text")
            continue
        if kind not in ("numeric", "boolean") or not _is_text(out[col]):
            continue
        values = out[col].dropna()
        if values.empty:
            continue
        strs = values.astype(str).str.strip()
        if strs.str.fullmatch(_WHOLE_RE).all() and not _name_has_hint(col, cfg["numeric_name_hints"]):
            # Whole numbers without a quantity-like name: keep as text (codes, zip, ref no.)
            if kind == "numeric":
                report.skip(col, "whole numbers without a quantity-like name; kept as text (may be codes)")
            continue
        if kind == "boolean":
            continue  # yes/no or 0/1 flags are handled by S7
        ok = strs.map(lambda v: parse_number(v) is not None).astype(bool)
        if ok.mean() <= min_ratio:
            report.skip(col, "numeric-looking text, but not consistent enough to convert")
            continue
        has_pct = bool(strs.str.endswith("%").any())
        has_plain = bool((ok & ~strs.str.endswith("%")).any())
        if has_pct and has_plain:
            report.skip(col, "mixes '%' values with plain numbers; left as-is to avoid a wrong scale")
            continue
        converted_col = out[col].map(_to_number_or_keep)
        if strs.str.fullmatch(_WHOLE_RE).all():
            # Whole numbers only: Int64 keeps blanks as <NA> and avoids '44.0' in CSV text
            converted_col = converted_col.astype("Int64")
        out[col] = converted_col
        converted = int(ok.sum())
        msg = f"'{col}': {converted} text value(s) converted to numbers"
        if has_pct:
            msg += " ('%' values stored as fractions, 12% -> 0.12)"
        report.add("S5", converted, msg, col)
        left = int((~ok).sum())
        if left:
            report.skip(col, f"{left} value(s) could not be read as numbers and were kept as text")
    return out


def _to_number_or_keep(value):
    if not isinstance(value, str):
        return value
    number = parse_number(value)
    if number is None:
        return value
    if float(number).is_integer() and "." not in value and "%" not in value:
        return int(number)
    return number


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
        # Use the per-value parse from analyse_dates: re-parsing the column with one dayfirst flag
        # would swap day and month in year-first values (2025-03-11 -> 2025-11-03).
        changed = int(out[col].notna().sum())
        out[col] = analysis.parsed.reindex(out.index)
        report.add("S6", changed, f"'{col}': {changed} date value(s) unified to a real date (YYYY-MM-DD)", col)
    return out


def _unify_booleans(df, types, cfg, report):
    out = df.copy()
    for col in out.columns:
        if types.get(col) != "boolean" or not _is_text(out[col]):
            continue
        values = out[col].dropna()
        if values.map(lambda v: parse_bool(v) is None).any():
            continue
        strs = values.astype(str).str.strip()
        if strs.str.fullmatch(_BINARY_RE).all() and not _name_has_hint(col, cfg["boolean_name_hints"]):
            report.skip(col, "0/1 values without a yes/no-like name; kept as text")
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

def _suggest_risky(df, types, cfg, report, risky):
    sg = cfg["suggest_only"]
    if len(df) == 0:
        return
    for col in df.columns:
        miss_pct = df[col].isna().mean() * 100
        if miss_pct >= sg["missing_pct_drop"]:
            if "R5" in risky:
                report.suggest("R5", col, f"{miss_pct:.0f}% empty: consider dropping this column")
        elif miss_pct > sg["missing_pct_suggest"] and "R1" in risky:
            report.suggest("R1", col, f"{miss_pct:.1f}% missing: choose fill (mean/median/mode) or leave blank")

        kind = types.get(col)
        if kind == "numeric" and "R2" in risky and not _is_plain_codes(df[col], col, cfg):
            _suggest_outliers(df[col], col, sg["outlier_iqr_factor"], report)
        elif kind == "categorical" and "R3" in risky:
            _suggest_fuzzy(df[col], col, sg["fuzzy_match_pct"], report)
        elif kind == "datetime" and "R4" in risky and _is_text(df[col]):
            analysis = analyse_dates(df[col])
            if analysis.ambiguous:
                report.suggest("R4", col, f"Day/month order unclear (e.g. '{analysis.example}'): please confirm")

    if "R6" in risky:
        _suggest_near_duplicates(df, types, cfg, report)
    _suggest_total_rows(df, report)


def _suggest_total_rows(df, report):
    """Suggest (never remove) rows labelled Total or Subtotal that also carry a number."""
    for col in df.columns:
        if not _is_text(df[col]):
            continue
        for pos in np.flatnonzero(df[col].map(lambda v: isinstance(v, str) and bool(_TOTAL_RE.match(v)))):
            row = df.iloc[pos]
            has_number = any(parse_number(v) is not None for name, v in row.items() if name != col)
            if has_number:
                report.suggest("TOTAL", col, f"Data row {pos + 1} looks like a total row. Not removed: "
                                             "delete it yourself if it is not data.")


def _suggest_near_duplicates(df, types, cfg, report):
    keys = [to_snake(k) for k in (cfg.get("near_duplicate_keys") or [])]
    if keys:
        missing = [k for k in keys if k not in df.columns]
        if missing:
            report.skip("R6", f"near_duplicate_keys column(s) not found: {', '.join(missing)}")
            return
        key_cols = keys
    else:
        if not any(types.get(c) == "id" for c in df.columns):
            report.skip("R6", "near-duplicate check needs an ID column or near_duplicate_keys in config")
            return
        key_cols = [c for c in df.columns if types.get(c) != "id"]
        if len(key_cols) < 2:
            report.skip("R6", "fewer than two non-ID columns to compare")
            return
    near = int(df.duplicated(subset=key_cols, keep=False).sum() - df.duplicated(keep=False).sum())
    if near > 0:
        report.suggest("R6", "", f"{near} row(s) match on the compared columns ({', '.join(key_cols)}) "
                                 "but are not exact duplicates. Only those columns were compared; "
                                 "nothing removed.")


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
