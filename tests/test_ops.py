"""Every whitelisted op: normal input, empty DataFrame, missing column, original unchanged."""

import pandas as pd
import pytest

from core.ops.transforms import SPECS


def sample():
    return pd.DataFrame({
        "Region": [" north ", "SOUTH", "north", None],
        "Sales": [100.0, 200.0, 300.0, None],
        "Qty": [1, 2, 3, 4],
        "Date": ["2026-01-05", "2026-02-06", "2026-03-07", "2026-04-08"],
        "Flag": ["yes", "no", "yes", "no"],
        "Key": ["a", "b", "c", "d"],
    })


def run(_op, _df, /, **params):
    """Positional-only names so params such as op=, name= do not clash with the helper."""
    spec = SPECS[_op]
    ctx = {"tables": {"lookup": pd.DataFrame({"Key": ["a", "b"], "Tier": [1, 2]})}, "outputs": {}}
    return spec.run(_df.copy(), params, ctx)


# (op, params for a normal run, params that point at a missing column)
CASES = {
    "select_columns": ({"columns": ["Sales", "Qty"]}, {"columns": ["Nope"]}),
    "drop_columns": ({"columns": ["Flag"]}, {"columns": ["Nope"]}),
    "rename_columns": ({"mapping": {"Sales": "Revenue"}}, {"mapping": {"Nope": "X"}}),
    "filter_rows": ({"column": "Qty", "operator": ">", "value": 2}, {"column": "Nope", "operator": ">", "value": 2}),
    "drop_duplicates": ({"subset": ["Region"]}, {"subset": ["Nope"]}),
    "fill_missing": ({"column": "Sales", "method": "mean"}, {"column": "Nope", "method": "mean"}),
    "drop_missing": ({"columns": ["Sales"]}, {"columns": ["Nope"]}),
    "standardize_text": ({"columns": ["Region"], "case": "title"}, {"columns": ["Nope"]}),
    "parse_dates": ({"column": "Date"}, {"column": "Nope"}),
    "change_dtype": ({"column": "Qty", "dtype": "text"}, {"column": "Nope", "dtype": "text"}),
    "sort": ({"by": ["Qty"], "ascending": False}, {"by": ["Nope"]}),
    "merge": ({"right": "lookup", "on": "Key"}, {"right": "lookup", "on": "Nope"}),
    "group_summary": ({"by": ["Flag"], "agg": {"Qty": "sum"}}, {"by": ["Nope"], "agg": {"Qty": "sum"}}),
    "add_column": ({"name": "Total", "expression": "Sales * Qty"}, {"name": "Total", "expression": "Nope * 2"}),
    "describe_data": ({}, None),
    "auto_clean": ({"mode": "safe"}, None),
}


def test_every_op_has_a_case():
    assert set(CASES) == set(SPECS), "every whitelisted op needs a test case"


@pytest.mark.parametrize("op", sorted(SPECS))
def test_normal_input_runs(op):
    params, _ = CASES[op]
    result = run(op, sample(), **params)
    assert isinstance(result, pd.DataFrame)


@pytest.mark.parametrize("op", sorted(SPECS))
def test_empty_dataframe_does_not_crash_badly(op):
    params, _ = CASES[op]
    empty = sample().iloc[0:0]
    try:
        result = run(op, empty, **params)
    except ValueError:
        return  # an explicit, clear ValueError on empty input is acceptable
    assert isinstance(result, pd.DataFrame)
    assert len(result) == 0 or op in ("add_column",)


@pytest.mark.parametrize("op", sorted(SPECS))
def test_missing_column_is_a_clear_error(op):
    _, bad = CASES[op]
    if bad is None:
        pytest.skip("op takes no column arguments")
    with pytest.raises(ValueError, match="not found|unknown|not numeric|cannot|must be"):
        run(op, sample(), **bad)


@pytest.mark.parametrize("op", sorted(SPECS))
def test_original_dataframe_unchanged(op):
    params, _ = CASES[op]
    df = sample()
    before = df.copy()
    run(op, df, **params)
    pd.testing.assert_frame_equal(df, before)


def test_select_columns_keeps_order():
    assert run("select_columns", sample(), columns=["Qty", "Sales"]).columns.tolist() == ["Qty", "Sales"]


def test_rename_rejects_duplicate_result():
    with pytest.raises(ValueError, match="duplicate"):
        run("rename_columns", sample(), mapping={"Sales": "Qty"})


@pytest.mark.parametrize("op_name", ["==", "!=", ">", ">=", "<", "<=", "contains", "in"])
def test_filter_operators(op_name):
    df = sample()
    value = {"contains": "ort", "in": [1, 2]}.get(op_name, 2)
    column = "Region" if op_name == "contains" else "Qty"
    run("filter_rows", df, column=column, operator=op_name, value=value)


def test_filter_rejects_unknown_operator():
    with pytest.raises(ValueError, match="filter op"):
        run("filter_rows", sample(), column="Qty", operator="eval", value=1)


def test_filter_keeps_matching_rows():
    out = run("filter_rows", sample(), column="Qty", operator=">", value=2)
    assert out["Qty"].tolist() == [3, 4]


def test_drop_duplicates_keep_last():
    df = pd.DataFrame({"k": [1, 1], "v": ["first", "last"]})
    assert run("drop_duplicates", df, subset=["k"], keep="last")["v"].tolist() == ["last"]


def test_fill_missing_value_and_mode():
    out = run("fill_missing", sample(), column="Region", method="value", value="Unknown")
    assert out["Region"].isna().sum() == 0
    out = run("fill_missing", sample(), column="Region", method="mode")
    assert out["Region"].isna().sum() == 0


def test_fill_missing_mean_rejects_text_column():
    with pytest.raises(ValueError, match="not numeric"):
        run("fill_missing", sample(), column="Region", method="mean")


def test_fill_missing_value_needs_value():
    with pytest.raises(ValueError, match="needs 'value'"):
        run("fill_missing", sample(), column="Region", method="value")


def test_drop_missing_checks_given_columns_only():
    # Row 3 is blank in Region and Sales; rows 0-2 are complete.
    assert len(run("drop_missing", sample())) == 3  # no columns: any blank drops the row
    assert len(run("drop_missing", sample(), columns=["Qty"])) == 4  # Qty has no blanks


def test_standardize_text_trims_and_cases():
    out = run("standardize_text", sample(), columns=["Region"], case="title")
    assert out["Region"].iloc[0] == "North"
    assert out["Region"].iloc[1] == "South"


def test_standardize_text_skips_numbers():
    out = run("standardize_text", sample(), columns=["Sales"], case="upper")
    assert out["Sales"].tolist()[:3] == [100.0, 200.0, 300.0]


def test_parse_dates_turns_text_into_datetime():
    out = run("parse_dates", sample(), column="Date")
    assert str(out["Date"].dtype).startswith("datetime64")


def test_parse_dates_rejects_non_dates():
    df = sample()
    df.loc[0, "Date"] = "not a date"
    with pytest.raises(ValueError, match="not dates"):
        run("parse_dates", df, column="Date")


def test_change_dtype_numeric_from_indian_text():
    df = pd.DataFrame({"Amt": ["1,20,000", "5,000"]})
    assert run("change_dtype", df, column="Amt", dtype="numeric")["Amt"].tolist() == [120000.0, 5000.0]


def test_change_dtype_numeric_fails_loudly():
    df = pd.DataFrame({"Amt": ["10", "-"]})
    with pytest.raises(ValueError, match="not numbers"):
        run("change_dtype", df, column="Amt", dtype="numeric")


def test_change_dtype_int_rejects_decimals():
    df = pd.DataFrame({"Amt": [1.5, 2.0]})
    with pytest.raises(ValueError, match="decimals"):
        run("change_dtype", df, column="Amt", dtype="int")


def test_change_dtype_bool_and_bad_target():
    df = pd.DataFrame({"Flag": ["yes", "no"]})
    assert run("change_dtype", df, column="Flag", dtype="bool")["Flag"].tolist() == [True, False]
    with pytest.raises(ValueError, match="dtype must be"):
        run("change_dtype", df, column="Flag", dtype="object")


def test_sort_by_multiple_columns():
    out = run("sort", sample(), by=["Flag", "Qty"], ascending=False)
    assert out["Flag"].tolist() == ["yes", "yes", "no", "no"]


def test_merge_left_lookup_adds_column():
    out = run("merge", sample(), right="lookup", on="Key")
    assert "Tier" in out.columns
    assert len(out) == 4


def test_merge_inner_drops_unmatched():
    out = run("merge", sample(), right="lookup", on="Key", how="inner")
    assert len(out) == 2


def test_merge_requires_provided_table():
    with pytest.raises(ValueError, match="was not provided"):
        run("merge", sample(), right="missing_table", on="Key")


def test_group_summary_names_outputs_column_agg():
    out = run("group_summary", sample(), by=["Flag"], agg={"Qty": "sum", "Sales": "mean"})
    assert {"Flag", "Qty_sum", "Sales_mean"} <= set(out.columns)
    yes = out[out["Flag"] == "yes"].iloc[0]
    assert yes["Qty_sum"] == 4


def test_group_summary_rejects_bad_agg_and_text_sum():
    with pytest.raises(ValueError, match="aggregation"):
        run("group_summary", sample(), by=["Flag"], agg={"Qty": "eval"})
    with pytest.raises(ValueError, match="not numeric"):
        run("group_summary", sample(), by=["Flag"], agg={"Region": "sum"})


def test_add_column_uses_safe_expression():
    out = run("add_column", sample(), name="Total", expression="Sales * Qty")
    assert out["Total"].iloc[0] == 100.0


def test_add_column_rejects_code():
    with pytest.raises(ValueError, match="not allowed"):
        run("add_column", sample(), name="x", expression="__import__('os')")


def test_describe_data_writes_output_and_keeps_frame():
    ctx = {"tables": {}, "outputs": {}}
    df = sample()
    out = SPECS["describe_data"].run(df.copy(), {}, ctx)
    assert "describe" in ctx["outputs"]
    assert out.shape == df.shape


def test_auto_clean_op_records_report():
    ctx = {"tables": {}, "outputs": {}}
    SPECS["auto_clean"].run(sample(), {"mode": "safe"}, ctx)
    assert "auto_clean_report" in ctx["outputs"]
