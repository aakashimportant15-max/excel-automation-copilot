"""Plain-language step explanations: one line per step, names and values shown with repr()."""

import pytest

from core.explain import AUTO_CLEAN_FIRST_TEXT, explain_plan
from core.ops.transforms import SPECS

ONE_OF_EACH = [
    {"op": "select_columns", "columns": ["a", "b"]},
    {"op": "drop_columns", "columns": ["a"]},
    {"op": "rename_columns", "mapping": {"a": "x"}},
    {"op": "filter_rows", "column": "a", "operator": "in", "value": [1, 2]},
    {"op": "drop_duplicates", "subset": ["a"], "keep": "last"},
    {"op": "fill_missing", "column": "a", "method": "mode"},
    {"op": "drop_missing", "columns": ["a"]},
    {"op": "standardize_text", "columns": ["a"], "case": "upper"},
    {"op": "parse_dates", "column": "a", "dayfirst": True},
    {"op": "change_dtype", "column": "a", "dtype": "float"},
    {"op": "sort", "by": ["a"], "ascending": False},
    {"op": "merge", "right": "lookup", "on": "a", "how": "inner"},
    {"op": "group_summary", "by": ["a"], "agg": {"b": "mean"}},
    {"op": "add_column", "name": "c", "expression": "a + b"},
    {"op": "describe_data"},
    {"op": "auto_clean", "mode": "safe"},
]


def test_every_operation_has_an_explanation():
    assert {step["op"] for step in ONE_OF_EACH} == set(SPECS)


def test_one_numbered_line_per_step():
    lines = explain_plan(ONE_OF_EACH)
    assert len(lines) == len(ONE_OF_EACH)
    for n, line in enumerate(lines, start=1):
        assert line.startswith(f"Step {n}: ")
        assert "\n" not in line


def test_auto_clean_first_adds_a_numbered_line():
    lines = explain_plan(ONE_OF_EACH[:2], auto_clean_first=True)
    assert lines[0] == f"Step 1: {AUTO_CLEAN_FIRST_TEXT}"
    assert len(lines) == 3


def test_names_and_values_are_shown_with_repr():
    plan = [
        {"op": "rename_columns", "mapping": {"Name 'x'": "name"}},
        {"op": "filter_rows", "column": "name", "operator": "==", "value": 'say "hi"\nnow'},
    ]
    lines = explain_plan(plan)
    assert repr("Name 'x'") in lines[0]
    assert repr('say "hi"\nnow') in lines[1]
    assert all("\n" not in line for line in lines)


def test_text_that_looks_like_a_command_is_only_quoted():
    evil = "__import__('os').system('echo hi')"
    lines = explain_plan([{"op": "filter_rows", "column": "a", "operator": "==", "value": evil}])
    assert repr(evil) in lines[0]


@pytest.mark.parametrize("plan", [
    [{"op": "bogus"}],
    [{"op": "filter_rows", "column": "a", "operator": "like", "value": 1}],
    [{"op": "drop_columns", "columns": ["a"], "extra": True}],
])
def test_invalid_plan_is_refused(plan):
    with pytest.raises(ValueError):
        explain_plan(plan)
