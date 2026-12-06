"""Auto Clean: safe steps S1-S8 on a copy, risky steps R1-R6 as suggestions only."""

import numpy as np
import pandas as pd
import pytest

from core.autoclean import auto_clean
from core.config import load_config


def messy():
    return pd.DataFrame({
        "Customer Name": ["  ram kumar ", "SITA devi", "ram kumar", None],
        "Amount (Rs)": ["₹1,200", "₹2,50,000", "NA", "300"],
        "Share": ["12%", "5%", "7%", "8%"],
        "Joined": ["01/02/2025", "15/03/2025", "20/04/2025", "2025-05-01"],
        "Active": ["yes", "no", "Y", "n"],
        "Empty": [None, None, None, None],
    })


def test_safe_run_renames_trims_converts_and_drops_empty_column():
    df = messy()
    out, report = auto_clean(df)

    assert list(out.columns) == ["customer_name", "amount_rs", "share", "joined", "active"]
    assert out["customer_name"].tolist()[:2] == ["Ram Kumar", "Sita Devi"]
    assert out["amount_rs"].iloc[0] == 1200.0
    assert out["amount_rs"].iloc[1] == 250000.0
    assert pd.isna(out["amount_rs"].iloc[2])          # 'NA' placeholder became blank
    assert out["share"].iloc[0] == pytest.approx(0.12)
    assert out["active"].tolist() == [True, False, True, False]
    assert report.renamed["Customer Name"] == "customer_name"
    assert {a.step for a in report.actions} >= {"S1", "S2", "S3", "S5", "S7", "S8"}


def test_input_dataframe_is_never_modified():
    df = messy()
    before = df.copy()
    auto_clean(df)
    pd.testing.assert_frame_equal(df, before)


def test_dates_unified_to_real_dates():
    out, report = auto_clean(messy())
    assert pd.api.types.is_datetime64_any_dtype(out["joined"])
    assert out["joined"].iloc[0] == pd.Timestamp("2025-02-01")  # dd/mm/yyyy, day > 12 elsewhere
    assert any(a.step == "S6" for a in report.actions)


def test_year_first_dates_keep_their_month_when_column_has_day_first_values():
    # Regression: '2025-03-11' used to become 2025-11-03 because the column also held '19/03/2025'.
    from core.dates import analyse_dates

    res = analyse_dates(pd.Series(['2025-03-11', '19/03/2025', '2025-05-04', '2025-02-06']))
    assert not res.ambiguous
    assert res.parsed.tolist() == [
        pd.Timestamp('2025-03-11'), pd.Timestamp('2025-03-19'),
        pd.Timestamp('2025-05-04'), pd.Timestamp('2025-02-06'),
    ]


def test_auto_clean_keeps_year_first_month_when_column_has_day_first_values():
    # Regression: the apply step re-parsed the whole column with one dayfirst flag.
    df = pd.DataFrame({"Order Date": ["2025-03-11", "19/03/2025", "2025-05-04", "2025-02-06"]})
    out, _ = auto_clean(df)
    assert out["order_date"].dt.month.tolist() == [3, 3, 5, 2]
    assert out["order_date"].dt.day.tolist() == [11, 19, 4, 6]


def test_report_counts_rows_and_columns():
    _, report = auto_clean(messy())
    assert (report.rows_before, report.cols_before) == (4, 6)
    assert (report.rows_after, report.cols_after) == (4, 5)
    assert report.lines()


def test_blank_rows_and_exact_duplicates_are_removed():
    df = pd.DataFrame({
        "Name": ["A", "A", None, "B"],
        "Qty": [1, 1, None, 2],
    })
    out, report = auto_clean(df)
    assert out["name"].tolist() == ["A", "B"]
    steps = {a.step: a.count for a in report.actions}
    assert steps["S3"] == 1      # blank row
    assert steps["S4"] == 1      # exact duplicate


def test_placeholder_values_become_blank_in_text_columns():
    # A second column keeps the placeholder rows from being treated as blank rows (S3).
    df = pd.DataFrame({"City": ["Pune", "N/A", "-", "null", "Delhi"], "Qty": [1, 2, 3, 4, 5]})
    out, report = auto_clean(df)
    assert len(out) == 5
    assert out["city"].isna().sum() == 3
    assert any(a.step == "S8" for a in report.actions)


def test_numeric_text_below_conversion_threshold_is_skipped():
    # Detected as numeric (11 of 12 = 0.92 >= 0.9) but the configured conversion bar is 0.95.
    values = [str(i) for i in range(11)] + ["Ten Plus"]
    cfg = load_config()
    cfg["numeric_conversion_min_ratio"] = 0.95
    df = pd.DataFrame({"Score": values})
    out, report = auto_clean(df, config=cfg)
    assert out["score"].tolist() == values
    assert any("not consistent enough" in reason for _, reason in report.skipped)


def test_text_column_with_few_numbers_is_not_converted():
    df = pd.DataFrame({"Code": ["12", "abc", "xyz", "pqr", "lmn"]})
    out, report = auto_clean(df)
    assert out["code"].tolist() == ["12", "abc", "xyz", "pqr", "lmn"]
    assert not any(a.step == "S5" for a in report.actions)


def test_mixed_date_formats_below_conversion_threshold_are_skipped():
    values = ["2025-01-01", "2025-01-02", "2025-01-03", "2025-01-04", "2025-01-05",
              "2025-01-06", "2025-01-07", "2025-01-08", "2025-01-09", "Not A Date"]
    cfg = load_config()
    cfg["dates"]["min_ratio"] = 0.95
    out, report = auto_clean(pd.DataFrame({"When": values}), config=cfg)
    assert out["when"].tolist() == values
    assert any("mixed date formats" in reason for _, reason in report.skipped)


def test_mixed_percent_and_plain_numbers_are_not_converted():
    df = pd.DataFrame({"Rate": ["12%", "5", "7%", "8"]})
    out, report = auto_clean(df)
    assert out["rate"].tolist() == ["12%", "5", "7%", "8"]
    assert any("mixes" in reason for _, reason in report.skipped)


def test_ambiguous_dates_are_skipped_and_suggested_in_standard_mode():
    df = pd.DataFrame({"When": ["03/04/2025", "05/06/2025", "07/08/2025"]})
    out, report = auto_clean(df, mode="standard")
    assert out["when"].tolist() == ["03/04/2025", "05/06/2025", "07/08/2025"]
    assert any("ambiguous" in reason for _, reason in report.skipped)
    assert any(s.code == "R4" for s in report.suggestions)


def test_standard_mode_suggests_missing_and_outliers_without_changing_data():
    df = pd.DataFrame({
        "Score": [10.0, 11.0, 12.0, 10.5, 11.5, 10.8, 11.2, 10.9, 9000.0, None, None, None],
        "Note": [f"n{i}" for i in range(12)],
    })
    out, report = auto_clean(df, mode="standard")
    codes = {s.code for s in report.suggestions}
    assert "R1" in codes          # 25% missing, but not above the drop threshold
    assert "R2" in codes          # 9000 is an outlier
    assert out["score"].isna().sum() == 3   # nothing filled or removed
    assert out["score"].iloc[8] == 9000.0


def test_standard_mode_suggests_drop_for_mostly_empty_column():
    df = pd.DataFrame({"Keep": [1, 2, 3, 4], "Mostly": [None, None, None, 5.0]})
    _, report = auto_clean(df, mode="standard")
    assert any(s.code == "R5" and s.column == "mostly" for s in report.suggestions)


def test_standard_mode_suggests_similar_category_names():
    df = pd.DataFrame({"City": ["Mumbai", "Mumbai", "Mumbaii", "Pune", "Pune", "Pune"] * 3})
    _, report = auto_clean(df, mode="standard")
    assert any(s.code == "R3" for s in report.suggestions)


def test_standard_mode_suggests_near_duplicate_rows():
    df = pd.DataFrame({
        "order_id": ["O1", "O2", "O3"],
        "Name": ["Ram", "Ram", "Sita"],
        "Qty": [5, 5, 2],
    })
    _, report = auto_clean(df, mode="standard")
    assert any(s.code == "R6" for s in report.suggestions)


def test_near_duplicate_message_names_only_the_compared_columns():  # fix c
    df = pd.DataFrame({
        "order_id": ["O1", "O2", "O3"],
        "Name": ["Ram", "Ram", "Sita"],
        "Qty": [5, 5, 2],
    })
    _, report = auto_clean(df, mode="standard")
    (r6,) = [s for s in report.suggestions if s.code == "R6"]
    assert r6.message.startswith("2 row(s) match on the compared columns (name, qty)")
    assert "Only those columns were compared" in r6.message
    assert "different elsewhere" not in r6.message


def test_custom_mode_runs_only_chosen_steps():
    df = pd.DataFrame({"Customer Name": ["  x ", "x"], "Qty": [1, 1]})
    out, report = auto_clean(df, mode="custom", steps=["s4"])
    assert list(out.columns) == ["Customer Name", "Qty"]   # S1 not chosen
    assert out["Customer Name"].tolist() == ["  x ", "x"]  # S2 not chosen
    assert not report.renamed


def test_unknown_mode_and_steps_are_rejected():
    with pytest.raises(ValueError, match="mode must be one of"):
        auto_clean(messy(), mode="turbo")
    with pytest.raises(ValueError, match="Unknown Auto Clean steps"):
        auto_clean(messy(), mode="custom", steps=["S99"])


def test_empty_dataframe_is_handled():
    out, report = auto_clean(pd.DataFrame({"A": pd.Series([], dtype=float)}), mode="standard")
    assert out.empty
    assert report.rows_after == 0


def test_explicit_config_is_used():
    cfg = load_config()
    cfg["text"]["case"] = "upper"
    out, _ = auto_clean(pd.DataFrame({"City": [" pune "]}), config=cfg)
    assert out["city"].iloc[0] == "PUNE"


def test_nan_numbers_survive_conversion():
    df = pd.DataFrame({"Amount": ["1,000", "2,000", np.nan, "3,000"], "Qty": [1, 2, 3, 4]})
    out, _ = auto_clean(df)
    assert out["amount"].iloc[0] == 1000.0
    assert pd.isna(out["amount"].iloc[2])
    assert out["amount"].iloc[3] == 3000.0


# ---- Week 2 Part B: gap fixes G1-G8 ----------------------------------------------

from core.engine import apply_plan  # noqa: E402
from core.history import History  # noqa: E402


def test_title_case_keeps_abbreviations_and_brand_names():  # G1
    df = pd.DataFrame({
        "City": ["NY", "new york", "NEW DELHI", "NY", "UK"],
        "Product": ["iPhone", "eBay", "McDonald's", "Pixel", "eBay"],
        "Status": ["ACTIVE", "active", "ACTIVE", "active", "ACTIVE"],
    })
    out, _ = auto_clean(df)
    assert out["city"].tolist() == ["NY", "New York", "New Delhi", "NY", "UK"]
    assert out["product"].tolist() == ["iPhone", "eBay", "McDonald's", "Pixel", "eBay"]
    assert out["status"].tolist() == ["Active"] * 5


def test_whole_number_text_with_quantity_name_becomes_integer():  # G2
    df = pd.DataFrame({"Qty": ["1", "2", "3", "4", "5"]})
    out, _ = auto_clean(df)
    assert pd.api.types.is_integer_dtype(out["qty"])
    assert out["qty"].tolist() == [1, 2, 3, 4, 5]


def test_whole_number_column_with_blanks_becomes_integer_not_float():  # finding d
    df = pd.DataFrame({"Qty": ["3", "44", None, "12"], "Item": ["a", "b", "c", "d"]})
    out, _ = auto_clean(df)
    assert str(out["qty"].dtype) == "Int64"
    assert out["qty"].tolist()[:2] == [3, 44]
    assert pd.isna(out["qty"].iloc[2])
    assert "44.0" not in out.to_csv(index=False)


def test_numeric_looking_codes_stay_text_and_are_reported():  # G2
    df = pd.DataFrame({"Ref": ["1001", "1002", "1003", "1004", "1005"]})
    out, report = auto_clean(df)
    assert out["ref"].tolist() == ["1001", "1002", "1003", "1004", "1005"]
    assert any(col == "ref" for col, _ in report.skipped)


def test_zero_one_text_becomes_boolean_only_with_flag_like_name():  # G3
    df = pd.DataFrame({
        "Active": ["1", "0", "1", "0"],
        "Code": ["1", "0", "1", "0"],
        "Name": ["a", "b", "c", "d"],
    })
    out, _ = auto_clean(df)
    assert out["active"].tolist() == [True, False, True, False]
    assert out["code"].tolist() == ["1", "0", "1", "0"]


def test_code_pattern_column_is_treated_as_id_and_not_case_changed():  # G4
    df = pd.DataFrame({
        "Vendor": ["ab-12", "cd-34", "ef-56"],
        "Item": ["  pen", "PEN ", "Book"],
    })
    out, _ = auto_clean(df)
    assert out["vendor"].tolist() == ["ab-12", "cd-34", "ef-56"]
    assert out["item"].tolist() == ["Pen", "Pen", "Book"]


def test_skipped_id_column_reason_is_in_report():  # G8
    df = pd.DataFrame({
        "Customer ID": ["ab1 ", "AB2", "ab3", "ab4"],
        "Name": ["ram", "sita", "ravi", "mohan"],
    })
    out, report = auto_clean(df)
    assert out["customer_id"].tolist() == ["ab1 ", "AB2", "ab3", "ab4"]
    assert any(col == "customer_id" and "id" in reason.lower()
               for col, reason in report.skipped)


def test_second_run_is_idempotent_and_says_file_already_clean():  # G5
    first, _ = auto_clean(messy())
    second, report = auto_clean(first)
    pd.testing.assert_frame_equal(first, second)
    assert report.actions == []
    assert report.is_clean
    assert "File already clean." in report.lines()


def test_undo_after_auto_clean_restores_original_data():  # G5
    history = History()
    df = messy()
    result, _ = apply_plan(df, [{"op": "auto_clean"}], history=history, label="auto clean")
    assert not result.equals(df)
    label, previous = history.undo()
    assert label == "auto clean"
    pd.testing.assert_frame_equal(previous, messy())


def test_disabled_steps_are_not_run():  # G7
    cfg = load_config()
    cfg["disabled_steps"] = ["S2"]
    df = pd.DataFrame({"Name": ["  ram kumar ", "sita devi"]})
    out, _ = auto_clean(df, config=cfg)
    assert out["name"].tolist() == ["  ram kumar ", "sita devi"]


def test_unknown_disabled_step_code_is_rejected():  # G7
    cfg = load_config()
    cfg["disabled_steps"] = ["S99"]
    with pytest.raises(ValueError, match="Unknown step code"):
        auto_clean(messy(), config=cfg)


def test_steps_are_rejected_outside_custom_mode():  # G7
    with pytest.raises(ValueError, match="custom"):
        auto_clean(messy(), mode="safe", steps=["S1"])


def test_blank_row_col_drop_can_be_switched_off():  # G7
    cfg = load_config()
    cfg["blank_row_col"]["drop"] = False
    out, _ = auto_clean(messy(), config=cfg)
    assert "empty" in out.columns


def test_near_duplicate_check_without_id_column_is_skipped_with_message():  # G6
    df = pd.DataFrame({
        "Name": ["ram kumar", "ram kumaar", "sita devi"],
        "City": ["Delhi", "Delhi", "Pune"],
    })
    _, report = auto_clean(df, mode="standard")
    assert any("near-duplicate" in reason for _, reason in report.skipped)


def test_outliers_are_not_suggested_for_code_columns():  # G2/G4
    df = pd.DataFrame({"Ref": ["1001", "1002", "1003", "1004", "1005", "1006", "1007", "99999999"]})
    _, report = auto_clean(df, mode="standard")
    assert not any("outlier" in s.message.lower() and "Ref" in s.message
                   for s in report.suggestions)


def test_near_duplicate_check_needs_two_non_id_columns():  # E4c
    # Only Status is a non-ID column, so "same status" would flag every row. No R6 suggestion.
    df = pd.DataFrame({
        "customer_id": [f"C{i}" for i in range(30)],
        "status": ["Active", "Inactive"] * 15,
    })
    _, report = auto_clean(df, mode="standard")
    assert not any(s.code == "R6" for s in report.suggestions)
    assert any("two non-ID" in msg for col, msg in report.skipped)


def test_total_row_is_suggested_but_never_removed():  # A3
    df = pd.DataFrame({"Item": ["Pens", "Books", "Grand Total"], "Amount": [10, 20, 30]})
    out, report = auto_clean(df, mode="standard")
    assert len(out) == 3
    assert out["item"].tolist()[-1] == "Grand Total"
    hits = [s for s in report.suggestions if s.code == "TOTAL"]
    assert len(hits) == 1 and hits[0].column == "item" and "Data row 3" in hits[0].message


def test_total_word_without_numbers_is_not_suggested():  # A3
    df = pd.DataFrame({"Item": ["Pens", "Books", "Total"], "Note": ["a", "b", "c"]})
    _, report = auto_clean(df, mode="standard")
    assert not any(s.code == "TOTAL" for s in report.suggestions)


def test_total_row_not_suggested_in_safe_mode():  # A3
    df = pd.DataFrame({"Item": ["Pens", "Total"], "Amount": [10, 30]})
    out, report = auto_clean(df, mode="safe")
    assert len(out) == 2 and not report.suggestions


def test_phone_numbers_stay_id_and_unchanged():  # finding b
    df = pd.DataFrame({
        "phone": ["9876543210", "9123456780", "9988776655", "9000011111"],
        "phone_service": ["Yes", "No", "Yes", "No"],
    })
    out, report = auto_clean(df, mode="safe")
    assert list(out["phone"]) == list(df["phone"])
    assert out["phone"].dtype == df["phone"].dtype
    # Yes/No values are booleans even though the name contains "phone".
    assert list(out["phone_service"]) == [True, False, True, False]
    assert not any(s.column == "phone" for s in report.actions)


def test_dsl_acronym_kept_in_mixed_column():  # finding a
    df = pd.DataFrame({
        "Qty": [1, 2, 3, 4, 5],
        "InternetService": ["DSL", "fiber optic", "No", "DSL", "cable tv"],
    })
    out, _ = auto_clean(df, mode="safe")
    assert list(out["internet_service"]) == ["DSL", "Fiber Optic", "No", "DSL", "Cable Tv"]
