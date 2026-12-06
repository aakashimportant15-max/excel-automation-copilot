"""Generated script: its output must equal the executor's output, and bad plans must be refused."""

import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from core.autoclean import auto_clean
from core.engine import PlanError, run_plan
from core.io import read_table, write_workbook
from core.script_gen import ScriptError, generate_script

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def project_root_env(monkeypatch):
    """Generated scripts find the project through EXCEL_COPILOT_ROOT, not the current folder."""
    monkeypatch.setenv("EXCEL_COPILOT_ROOT", str(ROOT))


def sample_frame():
    return pd.DataFrame({
        "Region": ["north ", "South", "north", None, "East", "South"],
        "Sales": [100.0, None, 300.0, 50.0, 250.0, 200.0],
        "Flag": ["yes", "no", "yes", "no", "1", "no"],
        "Code": ["007", "12", "007", "3", "9", "9"],
        "Day": ["2025-01-05", "2025-02-06", "2025-03-07", "2025-04-08", "2025-05-09", "2025-05-09"],
    })


PLAN_OPS = [
    {"op": "drop_columns", "columns": ["Flag"]},
    {"op": "rename_columns", "mapping": {"Region": "region"}},
    {"op": "standardize_text", "columns": ["region"], "case": "title"},
    {"op": "fill_missing", "column": "Sales", "method": "median"},
    {"op": "add_column", "name": "Double", "expression": "Sales * 2"},
    {"op": "parse_dates", "column": "Day"},
    {"op": "filter_rows", "column": "region", "operator": "!=", "value": "Nowhere"},
    {"op": "sort", "by": ["Sales"], "ascending": False},
    {"op": "drop_duplicates", "subset": ["Code", "Day"], "keep": "first"},
]


def run_case(tmp_path, df, plan, lookups=None, auto_clean_first=False, extra=()):
    """Runs the executor and the generated script on the same CSV; returns (expected, got, result)."""
    csv = tmp_path / "in.csv"
    df.to_csv(csv, index=False)
    source = read_table(csv)
    tables = {name: read_table(path) for name, path in (lookups or {}).items()}
    if auto_clean_first:
        source, _ = auto_clean(source)
    expected_file = None
    try:
        expected, _ = run_plan(source, plan, tables)
        expected_file = write_workbook(tmp_path / "expected.xlsx", expected, {})
    except PlanError:
        pass  # the executor refuses this plan too; the script must refuse it as well

    script = tmp_path / "clean.py"
    script.write_text(generate_script(plan, lookups, auto_clean_first), encoding="utf-8")
    out = tmp_path / "out.xlsx"
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    result = subprocess.run([sys.executable, str(script), str(csv), str(out), *extra],
                            capture_output=True, text=True, env=env, timeout=120)
    return expected_file, out, result


def assert_same_workbook(expected_file, got_file):
    exp = pd.read_excel(expected_file, sheet_name="Cleaned")
    got = pd.read_excel(got_file, sheet_name="Cleaned")
    pd.testing.assert_frame_equal(got, exp)


def test_script_output_equals_executor_output(tmp_path):
    expected, out, result = run_case(tmp_path, sample_frame(), PLAN_OPS)
    assert result.returncode == 0, result.stderr
    assert_same_workbook(expected, out)


def test_script_group_summary_and_type_changes(tmp_path):
    plan = [
        {"op": "change_dtype", "column": "Flag", "dtype": "bool"},
        {"op": "change_dtype", "column": "Sales", "dtype": "int"},
        {"op": "fill_missing", "column": "Sales", "method": "value", "value": 0},
        {"op": "group_summary", "by": ["Region"], "agg": {"Sales": "sum", "Code": "count"}},
    ]
    expected, out, result = run_case(tmp_path, sample_frame(), plan)
    assert result.returncode == 0, result.stderr
    assert_same_workbook(expected, out)


def test_script_merge_uses_lookup_file(tmp_path):
    managers = pd.DataFrame({"Region": ["North", "South"], "Manager": ["Asha", "Ravi"]})
    lookup = tmp_path / "managers.csv"
    managers.to_csv(lookup, index=False)
    plan = [
        {"op": "standardize_text", "columns": ["Region"], "case": "title"},
        {"op": "merge", "right": "managers", "on": "Region", "how": "left"},
    ]
    expected, out, result = run_case(tmp_path, sample_frame(), plan, lookups={"managers": lookup})
    assert result.returncode == 0, result.stderr
    assert_same_workbook(expected, out)


def test_script_with_auto_clean_first_matches_auto_clean(tmp_path):
    df = pd.concat([sample_frame(), sample_frame().iloc[[0]]], ignore_index=True)
    df.loc[len(df)] = [None] * len(df.columns)  # a blank row for Auto Clean to remove
    plan = [{"op": "filter_rows", "column": "sales", "operator": ">=", "value": 50}]
    expected, out, result = run_case(tmp_path, df, plan, auto_clean_first=True)
    assert result.returncode == 0, result.stderr
    assert_same_workbook(expected, out)


def test_tricky_text_values_stay_literal(tmp_path):
    nasty = "it's \"quoted\"\n'); import os; os.system('x') #"
    df = pd.DataFrame({"Name": [nasty, "plain", nasty], "Amount": [1.0, 2.0, 3.0]})
    plan = [{"op": "filter_rows", "column": "Name", "operator": "==", "value": nasty}]
    expected, out, result = run_case(tmp_path, df, plan, extra=("--confirm-large-delete",))
    assert result.returncode == 0, result.stderr
    assert_same_workbook(expected, out)
    assert len(pd.read_excel(out, sheet_name="Cleaned")) == 2


def test_script_refuses_existing_output_and_non_xlsx(tmp_path):
    expected, out, result = run_case(tmp_path, sample_frame(), PLAN_OPS[:1])
    assert result.returncode == 0
    before = out.read_bytes()
    again = subprocess.run([sys.executable, str(tmp_path / "clean.py"), str(tmp_path / "in.csv"), str(out)],
                           capture_output=True, text=True)
    assert again.returncode == 2
    assert out.read_bytes() == before
    csv_out = subprocess.run([sys.executable, str(tmp_path / "clean.py"), str(tmp_path / "in.csv"),
                              str(tmp_path / "x.csv")], capture_output=True, text=True)
    assert csv_out.returncode == 2
    assert not (tmp_path / "x.csv").exists()


def test_large_delete_needs_confirm_flag(tmp_path):
    df = pd.DataFrame({"Sales": [1.0, 2.0, 3.0, 400.0, 500.0, 600.0, 700.0, 800.0, 900.0, 1000.0]})
    plan = [{"op": "filter_rows", "column": "Sales", "operator": ">=", "value": 500}]
    _, out, result = run_case(tmp_path, df, plan)
    assert result.returncode == 3
    assert "removes" in result.stderr and not out.exists()
    confirm = subprocess.run([sys.executable, str(tmp_path / "clean.py"), str(tmp_path / "in.csv"),
                              str(out), "--confirm-large-delete"], capture_output=True, text=True)
    assert confirm.returncode == 0, confirm.stderr
    assert len(pd.read_excel(out, sheet_name="Cleaned")) == 6


def test_runtime_error_matches_executor_and_writes_nothing(tmp_path):
    plan = [{"op": "drop_columns", "columns": ["Missing"]}]
    expected, out, result = run_case(tmp_path, sample_frame(), plan)
    assert expected is None
    assert result.returncode == 1
    assert "column(s) not found: Missing" in result.stderr
    assert not out.exists()


def test_script_is_readable_and_has_one_comment_per_step():
    source = generate_script(PLAN_OPS)
    compile(source, "clean.py", "exec")
    assert source.count("    # Step ") == len(PLAN_OPS)
    assert "eval(" not in source and "exec(" not in source
    assert "def run_steps(df, tables):" in source


@pytest.mark.parametrize("plan, lookups", [
    ([{"op": "bogus"}], None),
    ([{"op": "group_summary", "by": ["a"], "agg": {"b": "concat"}}], None),
    ([{"op": "merge", "right": "missing", "on": "a"}], None),
    ([{"op": "add_column", "name": "x", "expression": "a", "extra": 1}], None),
    ([{"op": "fill_missing", "column": "a", "method": "value", "value": float("nan")}], None),
    ([{"op": "fill_missing", "column": "a", "method": "value", "value": {"x": object()}}], None),
    ([{"op": "change_dtype", "column": "a", "dtype": "bogus"}], None),
])
def test_static_problems_are_refused(plan, lookups):
    with pytest.raises(ScriptError):
        generate_script(plan, lookups)


def test_non_plain_value_in_plan_is_refused():
    with pytest.raises(ScriptError):
        generate_script([{"op": "sort", "by": ["a"], "ascending": object()}])


@pytest.mark.parametrize("plan", [
    [{"op": "filter_rows", "column": "a", "operator": "like", "value": 1}],
    [{"op": "drop_duplicates", "subset": ["a"], "keep": "middle"}],
    [{"op": "fill_missing", "column": "a", "method": "value"}],
    [{"op": "fill_missing", "column": "a", "method": "average"}],
    [{"op": "standardize_text", "columns": ["a"], "case": "shout"}],
    [{"op": "change_dtype", "column": "a", "dtype": "bogus"}],
    [{"op": "merge", "right": "t", "on": "a", "how": "outer"}],
    [{"op": "group_summary", "by": ["a"], "agg": {}}],
    [{"op": "group_summary", "by": ["a"], "agg": {"b": "__import__"}}],
    [{"op": "add_column", "name": "", "expression": "a"}],
    [{"op": "add_column", "name": "x", "expression": 5}],
    [{"op": "add_column", "name": "x", "expression": "__import__('os')"}],
    [{"op": "sort", "by": ["a"], "ascending": "yes"}],
    [{"op": "parse_dates", "column": "a", "dayfirst": "no"}],
])
def test_more_invalid_plans_are_refused(plan):
    with pytest.raises(ScriptError):
        generate_script(plan, {"t": "x.csv"} if plan[0]["op"] == "merge" else None)


def test_script_does_not_embed_project_path():
    source = generate_script(PLAN_OPS)
    assert repr(str(ROOT)) not in source and ROOT.as_posix() not in source


def test_moved_script_finds_project_only_with_env_root(tmp_path, monkeypatch):
    csv = tmp_path / "in.csv"
    sample_frame().to_csv(csv, index=False)
    moved = tmp_path / "elsewhere"
    moved.mkdir()
    script = moved / "clean.py"
    script.write_text(generate_script([{"op": "drop_columns", "columns": ["Flag"]}]), encoding="utf-8")
    out = tmp_path / "out.xlsx"

    monkeypatch.delenv("EXCEL_COPILOT_ROOT")
    lost = subprocess.run([sys.executable, str(script), str(csv), str(out)],
                          capture_output=True, text=True, cwd=str(tmp_path), timeout=120)
    assert lost.returncode == 1
    assert "EXCEL_COPILOT_ROOT" in lost.stderr and not out.exists()

    monkeypatch.setenv("EXCEL_COPILOT_ROOT", str(ROOT))
    found = subprocess.run([sys.executable, str(script), str(csv), str(out)],
                           capture_output=True, text=True, cwd=str(tmp_path), timeout=120)
    assert found.returncode == 0, found.stderr
    assert list(pd.read_excel(out, sheet_name="Cleaned").columns) == ["Region", "Sales", "Code", "Day"]
