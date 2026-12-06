"""Plan engine: static validation, preview diff, apply with undo, step-numbered errors."""

import pandas as pd
import pytest

from core.engine import PlanError, apply_plan, preview, run_plan, validate_plan
from core.history import History


def sales():
    return pd.DataFrame({
        "Region": ["North", "South", "North", None],
        "Sales": [100.0, 200.0, 300.0, 50.0],
        "Flag": ["yes", "no", "yes", "no"],
    })


GOOD_PLAN = [
    {"op": "drop_columns", "columns": ["Flag"]},
    {"op": "filter_rows", "column": "Sales", "operator": ">=", "value": 100},
]


# ---- validate_plan (shape only) -------------------------------------------

def test_valid_plan_has_no_errors():
    assert validate_plan([{"op": "drop_columns", "columns": ["Flag"]}]) == []


def test_plan_must_be_a_list():
    assert validate_plan({"op": "drop_columns"}) == ["plan must be a list of steps"]


def test_step_without_op_is_reported_with_step_number():
    errors = validate_plan([{"op": "drop_columns", "columns": ["A"]}, {"columns": ["A"]}])
    assert errors == ["Step 2: each step needs an 'op' field"]


def test_unknown_op_is_rejected():
    errors = validate_plan([{"op": "drop_table"}])
    assert errors == ["Step 1: operation 'drop_table' is not allowed"]


def test_unknown_parameter_is_rejected():
    errors = validate_plan([{"op": "drop_columns", "columns": ["A"], "where": "x"}])
    assert len(errors) == 1 and "unknown parameter(s) where" in errors[0]


def test_missing_required_parameter_is_reported():
    errors = validate_plan([{"op": "rename_columns"}])
    assert errors == ["Step 1 (rename_columns): missing mapping"]


# ---- run_plan / errors with step numbers -----------------------------------

def test_run_plan_applies_steps_in_order():
    out, outputs = run_plan(sales(), GOOD_PLAN)
    assert "Flag" not in out.columns
    assert out["Sales"].tolist() == [100.0, 200.0, 300.0]
    assert outputs == {}


def test_run_plan_does_not_change_input():
    df = sales()
    run_plan(df, GOOD_PLAN)
    pd.testing.assert_frame_equal(df, sales())


def test_runtime_error_names_failing_step():
    plan = [
        {"op": "drop_columns", "columns": ["Flag"]},
        {"op": "select_columns", "columns": ["Nope"]},
    ]
    with pytest.raises(PlanError) as info:
        run_plan(sales(), plan)
    assert info.value.step == 1
    assert info.value.op == "select_columns"
    assert str(info.value).startswith("Step 2 (select_columns): ")


def test_invalid_plan_raises_plan_error_with_clean_message():
    with pytest.raises(PlanError) as info:
        run_plan(sales(), [{"op": "drop_table"}])
    assert str(info.value) == "Step 1: operation 'drop_table' is not allowed"


# ---- preview -----------------------------------------------------------------

def test_preview_returns_sample_and_diff():
    df = sales()
    result = preview(df, GOOD_PLAN, sample_rows=2)
    assert result.ok
    assert len(result.result) == 2
    assert result.diff["cols_removed"] == ["Flag"]
    assert result.diff["rows_before"] == 4
    assert result.diff["rows_after"] == 3


def test_preview_never_changes_source():
    df = sales()
    preview(df, GOOD_PLAN)
    pd.testing.assert_frame_equal(df, sales())


def test_preview_reports_error_instead_of_raising():
    result = preview(sales(), [{"op": "select_columns", "columns": ["Nope"]}])
    assert not result.ok
    assert result.error.startswith("Step 1 (select_columns): ")
    assert result.result is None


def test_preview_reports_dtype_change():
    plan = [{"op": "change_dtype", "column": "Sales", "dtype": "text"}]
    result = preview(sales(), plan)
    assert result.ok
    assert "Sales" in result.diff["dtype_changes"]


# ---- apply and undo ------------------------------------------------------------

def test_apply_pushes_previous_state_and_undo_restores_it():
    history = History()
    df = sales()
    result, _ = apply_plan(df, GOOD_PLAN, history=history, label="drop flag")
    assert "Flag" not in result.columns
    assert len(history) == 1

    label, previous = history.undo()
    assert label == "drop flag"
    pd.testing.assert_frame_equal(previous, sales())
    assert len(history) == 0


def test_failed_plan_is_not_pushed_to_history():
    history = History()
    with pytest.raises(PlanError):
        apply_plan(sales(), [{"op": "select_columns", "columns": ["Nope"]}], history=history)
    assert len(history) == 0


def test_undo_stack_is_last_in_first_out():
    history = History()
    df = sales()
    first, _ = apply_plan(df, [{"op": "drop_columns", "columns": ["Flag"]}], history=history, label="one")
    apply_plan(first, [{"op": "rename_columns", "mapping": {"Sales": "Amount"}}], history=history, label="two")
    assert history.undo()[0] == "two"
    assert history.undo()[0] == "one"
    assert history.undo() is None


def test_apply_without_history_still_works():
    result, _ = apply_plan(sales(), GOOD_PLAN)
    assert len(result) == 3
