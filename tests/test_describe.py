import pandas as pd
import pytest

from core.describe import compare, describe, render
from core.report import CleanReport


def sales():
    return pd.DataFrame({
        "Date": ["2025-01-05", "2025-01-20", "2025-02-03", "2025-02-18",
                 "2025-03-02", "2025-03-15", "2025-03-20", "2025-03-28"],
        "Region": ["North", "South", "North", "North", "South", "North", "East", "North"],
        "Amount": [100.0, 200.0, 150.0, 120.0, 300.0, 180.0, 210.0, 5000.0],
        "Customer ID": ["C-1", "C-2", "C-3", "C-4", "C-5", "C-6", "C-7", "C-8"],
    })


def test_overview_and_dates_come_from_the_data():
    facts = describe(sales())
    assert facts["rows"] == 8
    assert facts["columns"] == 4
    assert facts["dates"] == {"column": "Date", "start": "2025-01-05", "end": "2025-03-28"}


def test_numeric_facts_match_pandas():
    df = sales()
    facts = describe(df)
    [amount] = [n for n in facts["numeric"] if n["column"] == "Amount"]
    assert amount["count"] == 8
    assert amount["sum"] == round(float(df["Amount"].sum()), 2)
    assert amount["mean"] == round(float(df["Amount"].mean()), 2)
    assert amount["min"] == 100.0
    assert amount["max"] == 5000.0
    assert all(n["column"] != "Customer ID" for n in facts["numeric"])


def test_categories_show_top_values_with_share():
    facts = describe(sales())
    [region] = facts["categories"]
    assert region["column"] == "Region"
    assert region["unique"] == 3
    assert region["top"][0] == {"value": "North", "count": 5, "share": 62.5}
    assert sum(t["count"] for t in region["top"]) == 8


def test_trend_compares_latest_month_with_previous():
    facts = describe(sales())
    trend = facts["trend"]
    assert trend["period"] == "2025-03"
    assert trend["previous_period"] == "2025-02"
    assert trend["last"] == 5690.0
    assert trend["previous"] == 270.0
    assert trend["change_pct"] == round((5690 - 270) / 270 * 100, 1)


def test_trend_change_is_none_when_previous_month_is_zero():
    df = pd.DataFrame({"Date": ["2025-01-01", "2025-02-01"], "Amount": [0.0, 10.0]})
    assert describe(df)["trend"]["change_pct"] is None


def test_no_trend_with_one_month_or_no_dates():
    one_month = pd.DataFrame({"Date": ["2025-01-01", "2025-01-09"], "Amount": [1.0, 2.0]})
    assert describe(one_month)["trend"] is None
    no_dates = pd.DataFrame({"Amount": [1.0, 2.0]})
    assert describe(no_dates)["trend"] is None
    assert describe(no_dates)["dates"] is None


def test_ambiguous_dates_are_skipped():
    df = pd.DataFrame({"When": ["03/04/2026", "2025-01-02"], "Amount": [1.0, 2.0]})
    facts = describe(df)
    assert facts["dates"] is None
    assert facts["trend"] is None


def test_text_money_values_are_read_as_numbers():
    df = pd.DataFrame({"Price": ["₹1,20,000", "₹50,000", "₹30,000"]})
    [price] = describe(df)["numeric"]
    assert price["sum"] == 200000.0


def test_outliers_use_iqr_and_need_enough_values():
    facts = describe(sales())
    assert facts["outliers"] == [{"column": "Amount", "count": 1}]
    assert facts["iqr_factor"] == 1.5


def test_outliers_skipped_for_short_or_flat_columns():
    short = pd.DataFrame({"Amount": [1.0, 2.0, 3.0, 400.0]})
    flat = pd.DataFrame({"Amount": [5.0] * 9 + [6.0]})
    assert describe(short)["outliers"] == []
    assert describe(flat)["outliers"] == []


def test_id_like_numbers_are_not_quantities():
    df = pd.DataFrame({"Order No": [1001, 1002, 1003], "Qty": [2, 3, 4]})
    facts = describe(df)
    assert [n["column"] for n in facts["numeric"]] == ["Qty"]


def test_many_unique_values_are_not_listed_as_categories():
    df = pd.DataFrame({"Name": [f"name {i} x" for i in range(60)]})
    assert describe(df)["categories"] == []


def test_quality_counts_duplicates_missing_and_auto_clean():
    df = pd.DataFrame({
        "Region": ["North", None, "North", "South"],
        "Amount": [1.0, 2.0, 1.0, None],
    })
    report = CleanReport()
    report.add("trim", 3, "trimmed spaces", "Region")
    report.suggest("R1", "Amount", "fill missing values")
    quality = describe(df, report=report)["quality"]
    assert quality["duplicate_rows"] == 1
    assert quality["missing_columns"] == 2
    assert quality["missing"][0] == {"column": "Amount", "missing": 1, "pct": 25.0}
    assert quality["auto_clean"] == {"changes": 3, "suggestions": 1}


def test_quality_without_report_has_no_auto_clean_section():
    quality = describe(pd.DataFrame({"a": [1, 1]}))["quality"]
    assert quality["duplicate_rows"] == 1
    assert "auto_clean" not in quality


def test_dictionary_meanings_and_units_are_shown():
    dictionary = {"Amount": {"meaning": "Sale value", "unit": "INR", "notes": ""}}
    text = render(describe(sales(), dictionary=dictionary))
    assert "- Amount (numeric) [INR]: Sale value" in text
    assert "- Region (categorical) - no meaning recorded" in text


def test_render_numbers_match_facts():
    text = render(describe(sales()))
    assert "- 8 rows and 4 columns." in text
    assert "- Amount: total 6,260.00, average 782.50, min 100.00, max 5,000.00." in text
    assert "- Region: most common values are North (62.5%), South (25.0%), East (12.5%)." in text
    assert "- Amount in 2025-03 is +2007.4% against 2025-02 (5,690.00 vs 270.00)." in text
    assert "1 value(s) lie outside the usual range (more than 1.5 x IQR" in text
    assert "- 0 exact duplicate row(s)." in text


def test_render_empty_table_does_not_crash():
    text = render(describe(pd.DataFrame({"a": []})))
    assert "- 0 rows and 1 columns." in text
    assert "## Key numbers" not in text


def test_comparison_with_previous_run():
    current = describe(sales())
    previous_df = sales().iloc[:4]
    previous = describe(previous_df)
    comp = compare(current, previous)
    assert comp["rows"] == 4
    assert comp["previous_rows"] == 4
    [amount] = comp["numeric"]
    assert amount["column"] == "Amount"
    assert amount["previous_sum"] == 570.0
    text = render(current, comp)
    assert "## Compared with the previous run" in text
    assert "- Rows: +4 (previous 4)." in text


def test_compare_without_previous_is_none():
    assert compare(describe(sales()), None) is None


def test_compare_skips_columns_with_zero_previous_total():
    previous = describe(pd.DataFrame({"Amount": [0.0, 0.0]}))
    current = describe(pd.DataFrame({"Amount": [1.0, 2.0]}))
    assert compare(current, previous)["numeric"] == []


def test_real_datetime_column_and_category_limit():
    df = pd.DataFrame({
        "When": pd.to_datetime(["2025-01-05", "2025-02-05", "2025-02-06"]),
        "A": ["x", "y", "x"], "B": ["x", "y", "x"], "C": ["x", "y", "x"], "D": ["x", "y", "x"],
        "Ref ID": ["r1", "r2", "r3"],
    })
    facts = describe(df)
    assert facts["dates"]["column"] == "When"
    assert [c["column"] for c in facts["categories"]] == ["A", "B", "C"]


def test_render_shows_missing_values_and_auto_clean_summary():
    df = pd.DataFrame({"Region": ["North", None, "South"]})
    report = CleanReport()
    report.add("trim", 2, "trimmed spaces", "Region")
    report.suggest("R2", "Region", "flag outliers")
    text = render(describe(df, report=report))
    assert "- Missing values in Region: 1 (33.3%)." in text
    assert "- Auto Clean made 2 change(s) and has 1 suggestion(s) waiting for review." in text
