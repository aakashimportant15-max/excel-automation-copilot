"""Load config/autoclean.yaml, falling back to built-in defaults for missing keys."""

from __future__ import annotations

from pathlib import Path

import yaml

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "autoclean.yaml"

# A change that removes more than this share of rows needs confirm_large_delete=True (blueprint section 17)
DEFAULT_MAX_DELETE_RATIO = 0.30

# Abbreviations kept in capitals by title-case (edit config/autoclean.yaml to add more)
KEEP_UPPER = ("NY", "UK", "USA", "UAE", "EU", "US", "IT", "HR", "GST", "PAN", "KYC", "ATM", "ID",
              "CEO", "CFO", "SKU", "UP", "MP", "TN", "KA", "DL", "MH", "GB", "DSL")

DEFAULTS: dict = {
    "mode": "safe",                      # safe | standard | custom (used when auto_clean gets no mode)
    "max_delete_ratio": DEFAULT_MAX_DELETE_RATIO,
    "disabled_steps": [],                # e.g. ["S7"]: switch off safe/standard steps by code
    "blank_row_col": {"drop": True},     # S3: remove completely blank rows/columns
    "near_duplicate_keys": [],           # R6: columns to compare; empty = all non-ID columns
    "numeric_name_hints": ["qty", "quantity", "units", "amount", "amt", "total", "price", "sales",
                           "revenue", "cost", "count", "score", "age", "rate", "value", "salary",
                           "marks", "balance", "weight", "stock"],
    "boolean_name_hints": ["active", "paid", "flag", "enabled", "verified", "approved", "valid",
                           "done", "is", "has", "yes", "ok"],
    "text": {"case": "title", "skip_types": ["id"], "keep_upper": list(KEEP_UPPER)},
    "numeric_conversion_min_ratio": 0.9,
    "dates": {"target_format": "%Y-%m-%d", "min_ratio": 0.9},
    "missing_tokens": ["NA", "N/A", "-", "null", "none", "nan", ""],
    "suggest_only": {
        "missing_pct_suggest": 5,
        "missing_pct_drop": 70,
        "outlier_iqr_factor": 1.5,
        "fuzzy_match_pct": 90,
    },
}


def _merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            out[key] = _merge(base[key], value)
        else:
            out[key] = value
    return out


def load_config(path: Path | str | None = None) -> dict:
    path = Path(path) if path else CONFIG_PATH
    if not path.exists():
        return _merge(DEFAULTS, {})
    with path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    return _merge(DEFAULTS, data)
