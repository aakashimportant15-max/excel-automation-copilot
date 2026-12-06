"""B3 cases for the Data Explainer (core/describe.py): inputs, column choices and pandas truth.

Column choices are written from the files before any run (not from the engine's output):
- numeric: count or money columns a person would total (ID-like and mixed-format columns left out)
- categories: first three columns the profiler types as "categorical" (not id, text, boolean or
  datetime), in file order, with at least one value and at most 50 distinct values
- dates: the unambiguous date column, when there is one
- trend: the first numeric column, when the dated rows cover at least two months

Truth figures are computed here with pandas only. Nothing in this file imports core/describe.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import pandas as pd

HERE = Path(__file__).resolve().parent
CUSTOM = HERE / "custom_files"
GOLD = HERE / "autoclean_files" / "gold"
ORDERS = CUSTOM / "orders.csv"
REGIONS = CUSTOM / "regions.csv"

OUTLIER_IQR_FACTOR = 1.5  # the rule written in the summary template (not a figure)
MIN_OUTLIER_VALUES = 8
MAX_CATEGORY_UNIQUE = 50

ORDER_DICTIONARY = {
    "quantity": {"meaning": "units in the order line", "unit": "pcs"},
    "unit_price": {"meaning": "price of one unit", "unit": "INR"},
    "discount": {"meaning": "discount as a fraction of unit price"},
    "order_date": {"meaning": "date the order was placed"},
    "region": {"meaning": "sales region of the order"},
}


@dataclass(frozen=True)
class Case:
    id: str
    title: str
    source: Path | None = None           # CSV file: engine reads it with read_table, truth with pandas
    build: Callable[[], pd.DataFrame] | None = None  # in-memory table (same for engine and truth)
    rows: int | None = None              # keep only the first N rows
    numeric: tuple[str, ...] = ()
    categories: tuple[str, ...] = ()
    dates: str | None = None
    trend: str | None = None
    dictionary: dict | None = None


def _outlier_table() -> pd.DataFrame:
    amount = [10, 11, 12, 10, 11, 12, 10, 11, 12, 10, 11, 500]
    product = ["Pen", "Pencil", "Eraser"] * 4
    return pd.DataFrame({"product": product, "amount": amount})


def _many_values_table() -> pd.DataFrame:
    dates = pd.date_range("2024-01-01", periods=60)  # January and February 2024
    return pd.DataFrame({
        "customer": [f"Customer {i:02d}" for i in range(60)],  # 60 distinct values: no category list
        "order_date": dates,
        "amount": [(i + 1) * 10 for i in range(60)],
    })


CASES: tuple[Case, ...] = (
    Case("S01", "orders, no dictionary", source=ORDERS,
         numeric=("quantity", "unit_price", "discount"),
         categories=("region", "product", "category"), dates="order_date", trend="quantity"),
    Case("S02", "orders, with dictionary", source=ORDERS, dictionary=ORDER_DICTIONARY,
         numeric=("quantity", "unit_price", "discount"),
         categories=("region", "product", "category"), dates="order_date", trend="quantity"),
    Case("S03", "orders, first 20 rows (Jan and Feb)", source=ORDERS, rows=20,
         numeric=("quantity", "unit_price", "discount"),
         categories=("customer", "region", "product"), dates="order_date", trend="quantity"),
    Case("S04", "regions with dictionary", source=REGIONS,
         dictionary={"region": {"meaning": "sales region name"},
                     "manager_name": {"meaning": "branch manager for the region"}},
         categories=("region", "manager_name")),
    Case("S05", "customers (gold 01)", source=GOLD / "01_customers_basic.csv",
         categories=("city",)),
    Case("S06", "sales with text numbers (gold 02)", source=GOLD / "02_sales_text_numbers.csv",
         numeric=("qty", "unit_price", "total_amount"), categories=("product",),
         dictionary={"total_amount": {"meaning": "amount billed for the line", "unit": "INR"}}),
    Case("S07", "placeholders and blanks (gold 05)", source=GOLD / "05_placeholders_blank.csv",
         numeric=("salary", "age"), categories=("department",)),
    Case("S08", "mixed scores (gold 10)", source=GOLD / "10_scores_mixed.csv",
         numeric=("score",), categories=("region", "city")),
    Case("S09", "small table with one outlier", build=_outlier_table,
         numeric=("amount",), categories=("product",)),
    Case("S10", "60 distinct customers, two months", build=_many_values_table,
         numeric=("amount",), dates="order_date", trend="amount"),
)


def truth_frame(case: Case) -> pd.DataFrame:
    """Frame read independently for the truth figures (pandas, not core.io)."""
    df = pd.read_csv(case.source) if case.source else case.build()
    return (df.head(case.rows) if case.rows else df).reset_index(drop=True)


def engine_frame(case: Case) -> pd.DataFrame:
    """Frame as the app passes it to the explainer (read through core.io)."""
    from core.io import read_table  # imported here so the truth code does not depend on it

    df = read_table(case.source) if case.source else case.build()
    return (df.head(case.rows) if case.rows else df).reset_index(drop=True)


def _num(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce").dropna().astype(float)


def truth(case: Case, df: pd.DataFrame) -> dict:
    """Expected figures: (label, value, decimals). Dates and periods are exact strings."""
    figures: list[tuple[str, float, int]] = [("rows", len(df), 0), ("columns", df.shape[1], 0)]
    dates: list[str] = []
    periods: list[str] = []
    parsed = None
    if case.dates:
        parsed = pd.to_datetime(df[case.dates], errors="coerce")
        dates = [parsed.min().strftime("%Y-%m-%d"), parsed.max().strftime("%Y-%m-%d")]

    for col in case.numeric:
        v = _num(df[col])
        figures += [(f"{col} total", v.sum(), 2), (f"{col} average", v.mean(), 2),
                    (f"{col} min", v.min(), 2), (f"{col} max", v.max(), 2)]
        if len(v) >= MIN_OUTLIER_VALUES:
            q1, q3 = v.quantile(0.25), v.quantile(0.75)
            iqr = q3 - q1
            if iqr > 0:
                n = int(((v < q1 - OUTLIER_IQR_FACTOR * iqr) | (v > q3 + OUTLIER_IQR_FACTOR * iqr)).sum())
                if n:
                    figures.append((f"{col} outliers", n, 0))

    if case.trend and parsed is not None:
        frame = pd.DataFrame({"v": _num(df[case.trend]), "d": parsed}).dropna()
        monthly = frame.groupby(frame["d"].dt.to_period("M"))["v"].sum().sort_index()
        if len(monthly) >= 2:
            last, prev = monthly.iloc[-1], monthly.iloc[-2]
            figures += [(f"{case.trend} last month", last, 2),
                        (f"{case.trend} previous month", prev, 2),
                        (f"{case.trend} change", (last - prev) / abs(prev) * 100, 1)]
            periods = [str(monthly.index[-1]), str(monthly.index[-2])]

    for col in case.categories:
        values = df[col].dropna().astype(str)
        if values.empty or values.nunique() > MAX_CATEGORY_UNIQUE:
            raise ValueError(f"{case.id}: '{col}' does not fit the category rule")
        counts = values.value_counts()
        for i, n in enumerate(counts.head(3)):
            figures.append((f"{col} top {i + 1} share", n / counts.sum() * 100, 1))

    figures.append(("duplicate rows", int(df.duplicated().sum()), 0))
    missing = [(str(c), int(n)) for c, n in df.isna().sum().items() if n > 0]
    missing.sort(key=lambda x: (-x[1], x[0]))
    for col, n in missing[:5]:
        figures += [(f"{col} missing", n, 0), (f"{col} missing pct", n / len(df) * 100, 1)]
    return {"figures": figures, "dates": dates, "periods": periods}
