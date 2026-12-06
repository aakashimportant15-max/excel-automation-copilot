"""Load config/autoclean.yaml, falling back to built-in defaults for missing keys."""

from __future__ import annotations

from pathlib import Path

import yaml

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "autoclean.yaml"

DEFAULTS: dict = {
    "text": {"case": "title", "skip_types": ["id"]},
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
