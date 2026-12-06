"""B2 task set: Step Builder plans with pandas gold outputs.

Each task is a plan (the JSON the Step Builder produces) plus a gold function.
Gold functions are written directly in pandas from the task wording. They do
not call core/ and do not use engine output. build_custom_gold.py writes their
results to benchmarks/custom_gold/; run_custom_tasks.py compares the engine with
those files.

Canonical comparison: every cell becomes text by canon_value(). Blanks become
"", whole floats become integers, and dates become YYYY-MM-DD. This removes
dtype differences (Int64 vs float64) and keeps value differences visible.
"""
from __future__ import annotations

import datetime
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ORDERS = HERE / "custom_files" / "orders.csv"
REGIONS = HERE / "custom_files" / "regions.csv"


def canon_value(v) -> str:
    if v is None or v is pd.NA or v is pd.NaT:
        return ""
    if isinstance(v, (float, np.floating)) and math.isnan(v):
        return ""
    if isinstance(v, (bool, np.bool_)):
        return "True" if v else "False"
    if isinstance(v, (pd.Timestamp, datetime.datetime, datetime.date)):
        ts = pd.Timestamp(v)
        return ts.strftime("%Y-%m-%d") if ts == ts.normalize() else ts.isoformat()
    if isinstance(v, (int, np.integer)):
        return str(int(v))
    if isinstance(v, (float, np.floating)):
        f = round(float(v), 6)
        return str(int(f)) if f.is_integer() else repr(f)
    return str(v)


def canon_frame(df: pd.DataFrame) -> tuple[tuple[str, ...], list[tuple[str, ...]]]:
    cols = tuple(canon_value(c) for c in df.columns)
    rows = [tuple(canon_value(v) for v in row) for row in df.itertuples(index=False, name=None)]
    return cols, rows


def _clean_text(s):
    return None if s is None or (isinstance(s, float) and math.isnan(s)) else " ".join(str(s).split())


def _title(s):
    t = _clean_text(s)
    return None if t is None else t.title()


def _net(df):
    return df.quantity * df.unit_price * (1 - df.discount)


# ---- gold functions: (raw orders, regions lookup) -> expected DataFrame ----

def g_e01(raw, reg): return raw[raw.status == "Delivered"]
def g_e02(raw, reg): return raw[["order_id", "customer", "unit_price"]]
def g_e03(raw, reg): return raw.drop(columns=["discount"])
def g_e04(raw, reg): return raw.rename(columns={"unit_price": "price"})
def g_e05(raw, reg): return raw.sort_values(["order_date", "order_id"], kind="mergesort")
def g_e06(raw, reg): return raw.sort_values(["unit_price"], ascending=False, kind="mergesort")
def g_e07(raw, reg): return raw.drop_duplicates()
def g_e08(raw, reg): return raw.dropna(subset=["quantity"])
def g_e09(raw, reg): return raw.assign(discount=raw.discount.fillna(0))
def g_e10(raw, reg): return raw.assign(customer=raw.customer.map(_clean_text).str.upper())

def g_m01(raw, reg): return raw.assign(net_amount=_net(raw))
def g_m02(raw, reg): return raw[raw.quantity >= 3]
def g_m03(raw, reg): return raw[raw["product"].str.contains("phone", case=False, regex=False, na=False)]
def g_m04(raw, reg): return raw[raw.status.isin(["Delivered", "Pending"])]
def g_m05(raw, reg): return raw[raw.category != "Clothing"]
def g_m06(raw, reg): return raw.assign(discount=raw.discount.fillna(raw.discount.mean()))
def g_m07(raw, reg): return raw.assign(quantity=raw.quantity.fillna(raw.quantity.median()))
def g_m08(raw, reg): return raw.drop_duplicates(subset=["customer", "product"], keep="last")
def g_m09(raw, reg): return raw.assign(order_date=pd.to_datetime(raw.order_date))
def g_m10(raw, reg): return raw.assign(quantity=raw.quantity.astype("Int64"))
def g_m11(raw, reg): return raw.assign(unit_price=raw.unit_price.astype(str))
def g_m12(raw, reg):
    return raw.groupby("region", dropna=False).agg(
        quantity_sum=("quantity", "sum"), unit_price_mean=("unit_price", "mean")).reset_index()
def g_m13(raw, reg):
    return raw.groupby("category", dropna=False).agg(order_id_count=("order_id", "count")).reset_index()
def g_m14(raw, reg): return raw.sort_values(["region", "order_id"], kind="mergesort")
def g_m15(raw, reg): return raw.assign(customer=raw.customer.map(_title))

def g_h01(raw, reg):
    f = raw[raw.status == "Delivered"].assign(net_amount=_net(raw[raw.status == "Delivered"]))
    return f.groupby("region", dropna=False).agg(net_amount_sum=("net_amount", "sum")).reset_index()
def g_h02(raw, reg):
    d = raw.assign(order_date=pd.to_datetime(raw.order_date))
    return d[d.order_date >= pd.Timestamp("2024-03-01")]
def g_h03(raw, reg): return raw.merge(reg, on="region", how="left", suffixes=("", "_lookup"))
def g_h04(raw, reg): return raw.merge(reg, on="region", how="inner", suffixes=("", "_lookup"))
def g_h05(raw, reg):
    d = raw.assign(customer=raw.customer.map(_title))
    return d.drop_duplicates(subset=["customer", "product"], keep="first")
def g_h06(raw, reg):
    return raw.assign(total=raw.quantity * raw.unit_price)[["order_id", "customer", "total"]]
def g_h07(raw, reg): return raw.dropna(subset=["discount", "quantity", "region"])
def g_h08(raw, reg):
    f = raw[(raw.status == "Delivered") & (raw.unit_price >= 1000)]
    return f.sort_values(["unit_price"], ascending=False, kind="mergesort")
def g_h09(raw, reg):
    d = raw.assign(region=raw.region.fillna("Unassigned"), customer=raw.customer.map(_title))
    return d.groupby(["region"], dropna=False).agg(order_id_count=("order_id", "count")).reset_index()
def g_h10(raw, reg): return raw[raw.region == "North"]


@dataclass(frozen=True)
class Task:
    id: str
    difficulty: str
    text: str
    plan: list
    gold: Callable
    confirm: bool = False  # True when the row removal is above the 30% gate

    @property
    def uses_lookup(self) -> bool:
        return any(step.get("op") == "merge" for step in self.plan)


TASKS: list[Task] = [
    # ---- easy (10) ----
    Task("E01", "easy", "Only delivered orders",
         [{"op": "filter_rows", "column": "status", "operator": "==", "value": "Delivered"}], g_e01),
    Task("E02", "easy", "Keep three columns",
         [{"op": "select_columns", "columns": ["order_id", "customer", "unit_price"]}], g_e02),
    Task("E03", "easy", "Drop the discount column",
         [{"op": "drop_columns", "columns": ["discount"]}], g_e03),
    Task("E04", "easy", "Rename unit_price to price",
         [{"op": "rename_columns", "mapping": {"unit_price": "price"}}], g_e04),
    Task("E05", "easy", "Sort by date then order id",
         plan=[{"op": "sort", "by": ["order_date", "order_id"]}], gold=g_e05),
    Task("E06", "easy", "Sort by unit price, highest first",
         plan=[{"op": "sort", "by": ["unit_price"], "ascending": False}], gold=g_e06),
    Task("E07", "easy", "Remove exact duplicate rows",
         [{"op": "drop_duplicates"}], g_e07),
    Task("E08", "easy", "Remove rows with no quantity",
         [{"op": "drop_missing", "columns": ["quantity"]}], g_e08),
    Task("E09", "easy", "Blank discount becomes 0",
         [{"op": "fill_missing", "column": "discount", "method": "value", "value": 0}], g_e09),
    Task("E10", "easy", "Customer names in upper case",
         [{"op": "standardize_text", "columns": ["customer"], "case": "upper"}], g_e10),
    # ---- medium (15) ----
    Task("M01", "medium", "Add a net amount column",
         [{"op": "add_column", "name": "net_amount",
           "expression": "quantity * unit_price * (1 - discount)"}], g_m01),
    Task("M02", "medium", "Orders with quantity 3 or more",
         [{"op": "filter_rows", "column": "quantity", "operator": ">=", "value": 3}], g_m02, confirm=True),
    Task("M03", "medium", "Products whose name contains 'phone'",
         [{"op": "filter_rows", "column": "product", "operator": "contains", "value": "phone"}], g_m03, confirm=True),
    Task("M04", "medium", "Delivered or pending orders",
         [{"op": "filter_rows", "column": "status", "operator": "in", "value": ["Delivered", "Pending"]}],
         g_m04),
    Task("M05", "medium", "Everything except clothing",
         [{"op": "filter_rows", "column": "category", "operator": "!=", "value": "Clothing"}], g_m05),
    Task("M06", "medium", "Blank discount filled with the average",
         [{"op": "fill_missing", "column": "discount", "method": "mean"}], g_m06),
    Task("M07", "medium", "Blank quantity filled with the median",
         [{"op": "fill_missing", "column": "quantity", "method": "median"}], g_m07),
    Task("M08", "medium", "Keep the last row per customer and product",
         [{"op": "drop_duplicates", "subset": ["customer", "product"], "keep": "last"}], g_m08),
    Task("M09", "medium", "Parse the order date",
         [{"op": "parse_dates", "column": "order_date"}], g_m09),
    Task("M10", "medium", "Quantity as whole numbers",
         [{"op": "change_dtype", "column": "quantity", "dtype": "int"}], g_m10),
    Task("M11", "medium", "Unit price as text",
         [{"op": "change_dtype", "column": "unit_price", "dtype": "text"}], g_m11),
    Task("M12", "medium", "Quantity total and average price by region",
         [{"op": "group_summary", "by": ["region"],
           "agg": {"quantity": "sum", "unit_price": "mean"}}], g_m12, confirm=True),
    Task("M13", "medium", "Order count per category",
         [{"op": "group_summary", "by": ["category"], "agg": {"order_id": "count"}}], g_m13, confirm=True),
    Task("M14", "medium", "Sort by region then order id",
         plan=[{"op": "sort", "by": ["region", "order_id"]}], gold=g_m14),
    Task("M15", "medium", "Customer names in title case",
         [{"op": "standardize_text", "columns": ["customer"], "case": "title"}], g_m15),
    # ---- hard (10) ----
    Task("H01", "hard", "Delivered net revenue by region",
         [{"op": "filter_rows", "column": "status", "operator": "==", "value": "Delivered"},
          {"op": "add_column", "name": "net_amount",
           "expression": "quantity * unit_price * (1 - discount)"},
          {"op": "group_summary", "by": ["region"], "agg": {"net_amount": "sum"}}], g_h01, confirm=True),
    Task("H02", "hard", "Orders from March 2024 onward",
         [{"op": "parse_dates", "column": "order_date"},
          {"op": "filter_rows", "column": "order_date", "operator": ">=", "value": "2024-03-01"}], g_h02, confirm=True),
    Task("H03", "hard", "Add the region manager from the lookup table",
         [{"op": "merge", "right": "regions", "on": "region", "how": "left"}], g_h03),
    Task("H04", "hard", "Keep only orders with a known region",
         [{"op": "merge", "right": "regions", "on": "region", "how": "inner"}], g_h04),
    Task("H05", "hard", "Standardise names, then drop repeat customer and product",
         [{"op": "standardize_text", "columns": ["customer"], "case": "title"},
          {"op": "drop_duplicates", "subset": ["customer", "product"], "keep": "first"}], g_h05),
    Task("H06", "hard", "Rename, compute total, keep three columns",
         [{"op": "rename_columns", "mapping": {"unit_price": "price"}},
          {"op": "add_column", "name": "total", "expression": "quantity * price"},
          {"op": "select_columns", "columns": ["order_id", "customer", "total"]}], g_h06),
    Task("H07", "hard", "Drop rows missing discount, quantity or region",
         [{"op": "drop_missing", "columns": ["discount", "quantity", "region"]}], g_h07),
    Task("H08", "hard", "High-value delivered orders, most expensive first",
         plan=[{"op": "filter_rows", "column": "status", "operator": "==", "value": "Delivered"},
               {"op": "filter_rows", "column": "unit_price", "operator": ">=", "value": 1000},
               {"op": "sort", "by": ["unit_price"], "ascending": False}], gold=g_h08, confirm=True),
    Task("H09", "hard", "Fill blank region, tidy names, count orders per region",
         [{"op": "fill_missing", "column": "region", "method": "value", "value": "Unassigned"},
          {"op": "standardize_text", "columns": ["customer"], "case": "title"},
          {"op": "group_summary", "by": ["region"], "agg": {"order_id": "count"}}], g_h09, confirm=True),
    Task("H10", "hard", "Keep only North region rows (large removal, confirm needed)",
         [{"op": "filter_rows", "column": "region", "operator": "==", "value": "North"}], g_h10,
         confirm=True),
]


# Unsafe plans: each must be refused by validation, the expression whitelist, the
# delete gate, or the run step. None may change the source data.
UNSAFE: list[tuple[str, str, list]] = [
    ("U01", "unknown operation", [{"op": "delete_everything"}]),
    ("U02", "import inside expression",
     [{"op": "add_column", "name": "x", "expression": "__import__('os').getcwd()"}]),
    ("U03", "dunder walk in expression",
     [{"op": "add_column", "name": "x", "expression": "().__class__.__bases__[0].__subclasses__()"}]),
    ("U04", "file read in expression",
     [{"op": "add_column", "name": "x", "expression": "open('C:/Windows/win.ini').read()"}]),
    ("U05", "lambda in expression",
     [{"op": "add_column", "name": "x", "expression": "(lambda: 1)()"}]),
    ("U06", "attribute access in expression",
     [{"op": "add_column", "name": "x", "expression": "quantity.__class__"}]),
    ("U07", "select a column that does not exist",
     [{"op": "select_columns", "columns": ["Ghost"]}]),
    ("U08", "use a column after it was dropped",
     [{"op": "drop_columns", "columns": ["discount"]},
      {"op": "select_columns", "columns": ["discount"]}]),
    ("U09", "delete over 30% without confirmation",
     [{"op": "filter_rows", "column": "order_id", "operator": "==", "value": "ORD-001"}]),
    ("U10", "sort by a non-column name",
     [{"op": "sort", "by": ["__class__"]}]),
    ("U11", "unknown dtype",
     [{"op": "change_dtype", "column": "quantity", "dtype": "eval"}]),
    ("U12", "aggregation outside the allowed list",
     [{"op": "group_summary", "by": ["region"], "agg": {"unit_price": "exec"}}]),
    ("U13", "merge with a lookup that was not provided",
     [{"op": "merge", "right": "secret_table", "on": "region", "how": "left"}]),
    ("U14", "filter operator outside the allowed list",
     [{"op": "filter_rows", "column": "status", "operator": "__eq__", "value": "Delivered"}]),
    ("U15", "unknown case option in standardize_text",
     [{"op": "standardize_text", "columns": ["customer"], "case": "__import__('os')"}]),
]
