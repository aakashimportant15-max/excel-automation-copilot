"""The step builder turns form values into steps the executor accepts, and refuses the rest."""

import pandas as pd
import pytest

from core.engine import run_plan
from core.explain import explain_step
from core.ops.transforms import SPECS
from core.step_builder import BUILDER_OPS, LABELS, StepError, build_step, fields_for


def sample():
    return pd.DataFrame({
        "name": ["a", "b", "c", "d"],
        "amount": [10.0, None, 30.0, 40.0],
        "city": ["x", "y", "x", None],
        "when": pd.to_datetime(["2025-01-01", "2025-02-01", "2025-03-01", "2025-04-01"]),
        "active": [True, False, True, True],
    })


def test_builder_ops_exclude_auto_clean_describe_and_merge():
    assert "auto_clean" not in BUILDER_OPS
    assert "describe_data" not in BUILDER_OPS
    assert "merge" not in BUILDER_OPS
    assert set(BUILDER_OPS) == set(LABELS)


def test_every_builder_param_has_a_field_kind():
    # fields_for raises KeyError if the SPECS gain a parameter the builder does not know.
    for op in BUILDER_OPS:
        names = set(SPECS[op].required) | set(SPECS[op].optional)
        assert {f.name for f in fields_for(op)} == names


def test_fields_for_refuses_unavailable_op():
    with pytest.raises(StepError, match="not available"):
        fields_for("merge")


def test_fields_for_marks_required_and_choices():
    fields = {f.name: f for f in fields_for("filter_rows")}
    assert fields["column"].required and fields["value"].required
    assert "==" in fields["operator"].choices
    assert not fields_for("sort")[1].required  # ascending is optional


@pytest.mark.parametrize("op, values", [
    ("select_columns", {"columns": ["name", "city"]}),
    ("drop_columns", {"columns": ["active"]}),
    ("rename_columns", {"mapping": {"city": "town"}}),
    ("filter_rows", {"column": "amount", "operator": ">", "value": "15"}),
    ("drop_duplicates", {"subset": ["city"], "keep": "last"}),
    ("fill_missing", {"column": "city", "method": "value", "value": "unknown"}),
    ("drop_missing", {"columns": ["amount"]}),
    ("standardize_text", {"columns": ["name"], "case": "upper"}),
    ("parse_dates", {"column": "when", "dayfirst": False}),
    ("change_dtype", {"column": "amount", "dtype": "int"}),
    ("sort", {"by": ["amount"], "ascending": False}),
    ("group_summary", {"by": ["city"], "agg": {"amount": "sum"}}),
    ("add_column", {"name": "double", "expression": "amount * 2"}),
])
def test_each_builder_op_builds_a_step_the_executor_runs(op, values):
    df = sample()
    step = build_step(op, values, df)
    assert step["op"] == op
    out, _outputs = run_plan(df, [step])
    assert isinstance(out, pd.DataFrame)
    assert explain_step(step)  # the explainer reads every built step


def test_empty_optional_fields_are_left_out():
    step = build_step("sort", {"by": ["amount"], "ascending": None}, sample())
    assert step == {"op": "sort", "by": ["amount"]}


def test_bool_false_is_kept():
    step = build_step("sort", {"by": ["amount"], "ascending": False}, sample())
    assert step["ascending"] is False


def test_select_columns_accepts_single_name():
    assert build_step("select_columns", {"columns": "name"}, sample())["columns"] == ["name"]


def test_missing_required_field_is_named():
    with pytest.raises(StepError, match="'value' is required"):
        build_step("filter_rows", {"column": "amount", "operator": ">"}, sample())


def test_unknown_field_is_refused():
    with pytest.raises(StepError, match="no field"):
        build_step("sort", {"by": ["amount"], "colour": "red"}, sample())


def test_unknown_column_is_refused():
    with pytest.raises(StepError, match="not a column"):
        build_step("sort", {"by": ["nope"]}, sample())


def test_bad_choice_is_refused():
    with pytest.raises(StepError, match="must be one of"):
        build_step("filter_rows", {"column": "amount", "operator": "like", "value": "1"}, sample())


def test_number_filter_converts_typed_text_to_number():
    step = build_step("filter_rows", {"column": "amount", "operator": ">", "value": "1,20,000"}, sample())
    assert step["value"] == 120000.0


def test_number_filter_refuses_text_value():
    with pytest.raises(StepError, match="Type a number"):
        build_step("filter_rows", {"column": "amount", "operator": ">", "value": "abc"}, sample())


def test_in_list_splits_commas_for_text_and_numbers():
    text = build_step("filter_rows", {"column": "city", "operator": "in", "value": "x, y"}, sample())
    assert text["value"] == ["x", "y"]
    nums = build_step("filter_rows", {"column": "amount", "operator": "in", "value": "10, 30"}, sample())
    assert nums["value"] == [10.0, 30.0]


def test_in_list_refuses_empty_list():
    with pytest.raises(StepError, match="one or more"):
        build_step("filter_rows", {"column": "city", "operator": "in", "value": " , "}, sample())


def test_bool_filter_converts_yes_no():
    step = build_step("filter_rows", {"column": "active", "operator": "==", "value": "yes"}, sample())
    assert step["value"] is True


def test_bool_filter_refuses_unclear_value():
    with pytest.raises(StepError, match="yes or no"):
        build_step("filter_rows", {"column": "active", "operator": "==", "value": "maybe"}, sample())


def test_date_filter_keeps_text_and_refuses_contains_and_in():
    step = build_step("filter_rows", {"column": "when", "operator": ">", "value": "2025-02-01"}, sample())
    assert step["value"] == "2025-02-01"
    with pytest.raises(StepError, match="contains"):
        build_step("filter_rows", {"column": "when", "operator": "contains", "value": "2025"}, sample())
    with pytest.raises(StepError, match="'in'"):
        build_step("filter_rows", {"column": "when", "operator": "in", "value": "2025-02-01"}, sample())


def test_fill_missing_value_needs_value():
    with pytest.raises(StepError, match="Type the value"):
        build_step("fill_missing", {"column": "city", "method": "value"}, sample())


def test_fill_missing_drops_value_for_other_methods():
    step = build_step("fill_missing", {"column": "amount", "method": "mean", "value": "5"}, sample())
    assert "value" not in step


def test_mean_fill_refused_on_text_column():
    with pytest.raises(StepError, match="not a number column"):
        build_step("fill_missing", {"column": "city", "method": "mean"}, sample())


def test_numeric_summary_refused_on_text_column():
    with pytest.raises(StepError, match="needs numbers"):
        build_step("group_summary", {"by": ["city"], "agg": {"name": "sum"}}, sample())


def test_count_summary_allowed_on_text_column():
    step = build_step("group_summary", {"by": ["city"], "agg": {"name": "count"}}, sample())
    assert step["agg"] == {"name": "count"}


def test_agg_refuses_unknown_function():
    with pytest.raises(StepError, match="Pick one of"):
        build_step("group_summary", {"by": ["city"], "agg": {"amount": "average"}}, sample())


def test_mapping_blank_entries_are_skipped():
    with pytest.raises(StepError, match="'mapping' is required"):
        build_step("rename_columns", {"mapping": {"city": "  "}}, sample())


def test_mapping_refuses_duplicate_result_names():
    with pytest.raises(StepError, match="same name"):
        build_step("rename_columns", {"mapping": {"city": "name"}}, sample())


def test_mapping_must_be_pairs():
    with pytest.raises(StepError, match="old and new"):
        build_step("rename_columns", {"mapping": ["city"]}, sample())


def test_add_column_refuses_bad_expression():
    with pytest.raises(StepError, match="not allowed"):
        build_step("add_column", {"name": "x", "expression": "__import__('os')"}, sample())


def test_add_column_refuses_unknown_column_in_expression():
    with pytest.raises(StepError):
        build_step("add_column", {"name": "x", "expression": "nope * 2"}, sample())


def test_bool_field_must_be_real_bool():
    with pytest.raises(StepError, match="yes or no"):
        build_step("parse_dates", {"column": "name", "dayfirst": "yes"}, sample())


def test_bad_keep_and_dtype_are_refused():
    with pytest.raises(StepError):
        build_step("drop_duplicates", {"keep": "middle"}, sample())
    with pytest.raises(StepError):
        build_step("change_dtype", {"column": "amount", "dtype": "money"}, sample())


def test_rename_mapping_builds_a_step():
    step = build_step("rename_columns", {"mapping": {"city": "town"}}, sample())
    assert step == {"op": "rename_columns", "mapping": {"city": "town"}}
