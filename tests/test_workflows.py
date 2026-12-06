import json

import numpy as np
import pandas as pd
import pytest

from core import workflows as wf
from core.engine import LargeDeleteError, PlanError
from core.history import History


def sample():
    return pd.DataFrame({
        "Customer": ["a", "b", "c", "d"],
        "Amount": [100.0, 250.0, 80.0, 300.0],
        "Flag": [True, False, True, False],
    })


PLAN = [
    {"op": "filter_rows", "column": "Amount", "operator": ">=", "value": 100},
    {"op": "sort", "by": ["Amount"]},
]


def save(tmp_path, name="Sales Clean", plan=None, df=None):
    return wf.save_workflow(name, PLAN if plan is None else plan, sample() if df is None else df,
                            base_dir=tmp_path)


@pytest.mark.parametrize("name, slug", [
    ("Sales Clean!", "sales-clean"),
    ("  Monthly   Report 2025 ", "monthly-report-2025"),
    ("../../etc/passwd", "etc-passwd"),
    ("Café Orders", "cafe-orders"),
    ("a" * 80, "a" * 50),
])
def test_slugify_is_safe(name, slug):
    assert wf.slugify(name) == slug


@pytest.mark.parametrize("name", ["", "!!!", "नमस्ते", "CON", "lpt1"])
def test_slugify_refuses_unusable_names(name):
    with pytest.raises(wf.WorkflowError):
        wf.slugify(name)


def test_save_and_load_round_trip(tmp_path):
    saved = save(tmp_path)
    assert saved.slug == "sales-clean"
    assert saved.name == "Sales Clean"
    assert saved.plan == PLAN
    assert saved.signature["columns"] == ["Customer", "Amount", "Flag"]
    assert saved.signature["kinds"] == {"Customer": "text", "Amount": "number", "Flag": "bool"}
    loaded = wf.load_workflow("sales-clean", tmp_path)
    assert loaded.plan == PLAN and loaded.created == saved.created
    assert json.loads(saved.path.read_text(encoding="utf-8"))["format"] == wf.FORMAT_VERSION


def test_same_name_gets_suffix_and_never_overwrites(tmp_path):
    first = save(tmp_path)
    before = first.path.read_bytes()
    second = save(tmp_path, plan=PLAN[:1])
    assert second.slug == "sales-clean-2"
    assert first.path.read_bytes() == before
    assert wf.load_workflow("sales-clean", tmp_path).plan == PLAN
    assert len(wf.list_workflows(tmp_path)[0]) == 2


def test_name_length_and_empty_are_refused(tmp_path):
    for bad in ["", "   ", "x" * 81, 12]:
        with pytest.raises(wf.WorkflowError):
            save(tmp_path, name=bad)
    assert not any(tmp_path.glob("*.json"))


def test_invalid_plan_is_not_saved(tmp_path):
    with pytest.raises(PlanError):
        save(tmp_path, plan=[{"op": "unknown_op"}])
    with pytest.raises(PlanError):
        save(tmp_path, plan=[{"op": "drop_columns", "columns": ["Nope"]}])
    assert not any(tmp_path.glob("*.json"))


def test_merge_is_refused_on_save(tmp_path):
    plan = [{"op": "merge", "right": "lookup", "on": "Customer"}]
    with pytest.raises(wf.WorkflowError, match="merge"):
        save(tmp_path, plan=plan)


def test_non_json_value_is_refused(tmp_path):
    plan = [{"op": "filter_rows", "column": "Amount", "operator": ">=", "value": np.int64(100)}]
    with pytest.raises(wf.WorkflowError, match="plain"):
        save(tmp_path, plan=plan)
    assert not any(tmp_path.glob("*.json"))


def test_load_refuses_bad_names_and_missing_files(tmp_path):
    for bad in ["../secret", "Sales Clean", "", "a/b"]:
        with pytest.raises(wf.WorkflowError, match="not a valid"):
            wf.load_workflow(bad, tmp_path)
    with pytest.raises(wf.WorkflowError, match="No workflow"):
        wf.load_workflow("missing", tmp_path)


def write_raw(tmp_path, slug, data):
    (tmp_path / f"{slug}.json").write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


def good_data(**changes):
    data = {"format": 1, "name": "x", "created": "2025-01-01T00:00:00+00:00",
            "plan": [{"op": "sort", "by": ["A"]}], "signature": {"columns": ["A"], "kinds": {"A": "text"}}}
    data.update(changes)
    return data


@pytest.mark.parametrize("content", [
    "{not json",
    good_data(format=2),
    ["a list"],
    good_data(name=None),
    good_data(plan={"op": "sort"}),
    good_data(signature={"columns": "A", "kinds": {}}),
    good_data(plan=[{"op": "exec_code", "code": "import os"}]),
])
def test_tampered_files_are_refused(tmp_path, content):
    write_raw(tmp_path, "bad", content)
    with pytest.raises(wf.WorkflowError):
        wf.load_workflow("bad", tmp_path)


def test_list_skips_broken_files_and_sorts(tmp_path):
    save(tmp_path, name="Zeta report")
    save(tmp_path, name="alpha report")
    write_raw(tmp_path, "broken", "{nope")
    items, broken = wf.list_workflows(tmp_path)
    assert [i["name"] for i in items] == ["alpha report", "Zeta report"]
    assert items[0]["steps"] == 2
    assert broken == ["broken"]


def test_list_empty_when_folder_missing(tmp_path):
    assert wf.list_workflows(tmp_path / "none") == ([], [])


def test_compatibility_identical_file_is_ok(tmp_path):
    saved = save(tmp_path)
    compat = wf.check_compatibility(saved, sample())
    assert compat.ok and compat.messages() == []


def test_compatibility_missing_column_gets_suggestion(tmp_path):
    saved = save(tmp_path)
    df = sample().rename(columns={"Amount": "Amnt"})
    compat = wf.check_compatibility(saved, df)
    assert not compat.ok
    assert compat.missing == {"Amount": ["Amnt"]}
    assert "Did you mean: 'Amnt'" in compat.messages()[0]


def test_compatibility_missing_column_without_close_match(tmp_path):
    saved = save(tmp_path)
    compat = wf.check_compatibility(saved, sample().rename(columns={"Amount": "zzz"}))
    assert compat.missing == {"Amount": []}
    assert "Did you mean" not in compat.messages()[0]


def test_compatibility_kind_change_blocks_and_extra_column_is_noted(tmp_path):
    saved = save(tmp_path)
    df = sample()
    df["Amount"] = df["Amount"].astype(str)
    df["Note"] = 1
    compat = wf.check_compatibility(saved, df)
    assert not compat.ok
    assert compat.kind_changes == {"Amount": ("number", "text")}
    assert compat.extra == ["Note"]
    text = " | ".join(compat.messages())
    assert "was number" in text and "Note" in text


def test_extra_column_alone_does_not_block(tmp_path):
    saved = save(tmp_path)
    df = sample()
    df["Note"] = "x"
    assert wf.check_compatibility(saved, df).ok


def test_signature_kinds_for_dates_and_other(tmp_path):
    df = pd.DataFrame({"when": pd.to_datetime(["2025-01-01", "2025-01-02"]),
                       "gap": pd.to_timedelta([1, 2], unit="D")})
    assert wf.signature_of(df)["kinds"] == {"when": "date", "gap": "other"}


def test_rerun_blocked_on_mismatch_and_nothing_runs(tmp_path):
    saved = save(tmp_path)
    history = History()
    df = sample().rename(columns={"Amount": "Amnt"})
    with pytest.raises(wf.WorkflowMismatch) as exc:
        wf.rerun(saved, df, history=history)
    assert "Amount" in str(exc.value)
    assert exc.value.compat.missing == {"Amount": ["Amnt"]}
    assert len(history) == 0
    assert list(df.columns) == ["Customer", "Amnt", "Flag"]


def test_rerun_on_matching_file_applies_and_records_history(tmp_path):
    saved = save(tmp_path)
    history = History()
    df = sample()
    result, outputs = wf.rerun(saved, df, history=history)
    assert result["Amount"].tolist() == [100.0, 250.0, 300.0]
    assert outputs == {}
    assert len(history) == 1
    label, previous = history.undo()
    assert label == "workflow sales-clean"
    assert len(previous) == 4


def test_rerun_big_delete_needs_confirmation(tmp_path):
    saved = save(tmp_path, plan=[{"op": "filter_rows", "column": "Amount", "operator": ">", "value": 290}])
    history = History()
    with pytest.raises(LargeDeleteError):
        wf.rerun(saved, sample(), history=history)
    assert len(history) == 0
    result, _ = wf.rerun(saved, sample(), history=history, confirm_large_delete=True)
    assert len(result) == 1


def test_write_gives_up_after_many_taken_names(tmp_path, monkeypatch):
    def always_taken(*args, **kwargs):
        raise FileExistsError
    monkeypatch.setattr(wf, "open", always_taken, raising=False)
    with pytest.raises(wf.WorkflowError, match="Too many"):
        save(tmp_path)


def test_dictionary_is_saved_and_loaded(tmp_path):
    dictionary = {"Amount": {"meaning": "Sale value", "unit": "INR", "notes": ""}, "Flag": {}}
    saved = wf.save_workflow("Sales Clean", PLAN, sample(), base_dir=tmp_path,
                             dictionary=dictionary)
    assert saved.dictionary == {"Amount": {"meaning": "Sale value", "unit": "INR", "notes": ""}}
    loaded = wf.load_workflow("sales-clean", tmp_path)
    assert loaded.dictionary == saved.dictionary


def test_workflow_without_dictionary_loads_with_empty_one(tmp_path):
    save(tmp_path)
    assert wf.load_workflow("sales-clean", tmp_path).dictionary == {}


def test_invalid_dictionary_is_refused_on_save(tmp_path):
    with pytest.raises(wf.WorkflowError, match="Unknown fields for column 'Amount'"):
        wf.save_workflow("Sales Clean", PLAN, sample(), base_dir=tmp_path,
                         dictionary={"Amount": {"colour": "red"}})
    assert not list(tmp_path.glob("*.json"))


def test_invalid_dictionary_on_disk_is_refused_on_load(tmp_path):
    saved = save(tmp_path)
    data = json.loads(saved.path.read_text(encoding="utf-8"))
    data["dictionary"] = {"Amount": {"meaning": 5}}
    saved.path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(wf.WorkflowError, match="has an invalid dictionary"):
        wf.load_workflow("sales-clean", tmp_path)


def test_auto_clean_flag_is_saved_and_loaded(tmp_path):
    saved = wf.save_workflow("Sales Clean", PLAN, sample(), base_dir=tmp_path, auto_clean=False)
    assert saved.auto_clean is False
    assert wf.load_workflow("sales-clean", tmp_path).auto_clean is False


def test_auto_clean_flag_defaults_to_on(tmp_path):
    save(tmp_path)
    assert wf.load_workflow("sales-clean", tmp_path).auto_clean is True


def test_auto_clean_flag_must_be_a_bool(tmp_path):
    with pytest.raises(wf.WorkflowError, match="auto_clean must be true or false"):
        wf.save_workflow("Sales Clean", PLAN, sample(), base_dir=tmp_path, auto_clean="yes")
    assert not list(tmp_path.glob("*.json"))


def test_damaged_auto_clean_flag_on_disk_is_refused(tmp_path):
    saved = save(tmp_path)
    data = json.loads(saved.path.read_text(encoding="utf-8"))
    data["auto_clean"] = "no"
    saved.path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(wf.WorkflowError, match="damaged auto_clean flag"):
        wf.load_workflow("sales-clean", tmp_path)


def test_purpose_and_notes_are_saved_and_loaded(tmp_path):
    saved = wf.save_workflow("Sales Clean", PLAN, sample(), base_dir=tmp_path,
                             purpose=" Monthly sales ", notes="Check Pune rows")
    assert saved.purpose == "Monthly sales" and saved.notes == "Check Pune rows"
    loaded = wf.load_workflow("sales-clean", tmp_path)
    assert loaded.purpose == "Monthly sales" and loaded.notes == "Check Pune rows"


def test_purpose_and_notes_default_to_empty(tmp_path):
    save(tmp_path)
    loaded = wf.load_workflow("sales-clean", tmp_path)
    assert loaded.purpose == "" and loaded.notes == ""


def test_old_file_without_purpose_or_notes_still_loads(tmp_path):
    saved = save(tmp_path)
    data = json.loads(saved.path.read_text(encoding="utf-8"))
    del data["purpose"], data["notes"]
    saved.path.write_text(json.dumps(data), encoding="utf-8")
    loaded = wf.load_workflow("sales-clean", tmp_path)
    assert loaded.purpose == "" and loaded.notes == ""


def test_too_long_purpose_or_notes_is_refused(tmp_path):
    with pytest.raises(wf.WorkflowError, match="Purpose must be text of at most 120"):
        wf.save_workflow("Sales Clean", PLAN, sample(), base_dir=tmp_path, purpose="p" * 121)
    with pytest.raises(wf.WorkflowError, match="Notes must be text of at most 500"):
        wf.save_workflow("Sales Clean", PLAN, sample(), base_dir=tmp_path, notes="n" * 501)
    assert not list(tmp_path.glob("*.json"))


def test_damaged_notes_on_disk_are_refused(tmp_path):
    saved = save(tmp_path)
    data = json.loads(saved.path.read_text(encoding="utf-8"))
    data["notes"] = ["not", "text"]
    saved.path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(wf.WorkflowError, match="damaged purpose or notes"):
        wf.load_workflow("sales-clean", tmp_path)
