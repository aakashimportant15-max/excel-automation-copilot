"""Smoke tests for the Streamlit pages. The pages only call core/, so these tests check wiring.

No test saves a workflow into the real workflows folder: save and list are pointed at tmp_path.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
UNDO = "Undo (last change wapas)"

SAMPLE = (
    "Name,Amount,Date\n"
    "Asha,100,2024-01-05\n"
    "Ravi,250,2024-01-06\n"
    "Ravi,250,2024-01-06\n"
    "Meena,75,2024-02-01\n"
    "Kiran,300,2024-02-03\n"
    "Dev,120,2024-02-07\n"
    "Priya,90,2024-03-02\n"
    "Arjun,410,2024-03-09\n"
)

# Every page shows the top bar (chips, Undo, Export) above the page body, as streamlit_app.py does.
PAGE_SCRIPT = """
import streamlit as st
from app import state
from app.screens import topbar
import importlib

state.ensure_state()
if st.session_state.raw is None:
    state.load_upload(__DATA__.encode("utf-8"), "sample.csv")
bar = st.container()
importlib.import_module("app.screens." + st.session_state.get("__page__", "upload")).render()
with bar:
    topbar.render()
"""


def _page(module: str) -> AppTest:
    """One AppTest session; call _go(at, module) to switch pages without losing state."""
    script = PAGE_SCRIPT.replace("__DATA__", repr(SAMPLE))
    at = AppTest.from_string(script, default_timeout=30)
    at.session_state["__page__"] = module
    return at


def _go(at: AppTest, module: str) -> AppTest:
    at.session_state["__page__"] = module
    return at.run()


def _button(at: AppTest, label: str):
    matches = [b for b in at.button if b.label == label]
    assert matches, f"no button '{label}'; have {[b.label for b in at.button]}"
    return matches[0]


def _redirect_workflows(tmp_path, monkeypatch):
    """Points save/list/load of workflows at tmp_path. Returns the core workflows module."""
    from app.screens import preview as pv_page
    from app.screens import workflow as wf_page
    from core import workflows as wf

    real_save = wf.save_workflow
    monkeypatch.setattr(pv_page, "save_workflow",
                        lambda name, steps, **kw: real_save(name, steps, base_dir=tmp_path, **kw))
    monkeypatch.setattr(wf_page, "list_workflows", lambda: wf.list_workflows(tmp_path))
    monkeypatch.setattr(wf_page, "load_workflow", lambda slug: wf.load_workflow(slug, tmp_path))
    return wf


def _save_sample_workflow(tmp_path, wf):
    from app import state
    from core.io import read_table

    raw = read_table(SAMPLE.encode("utf-8"), filename="sample.csv")
    return wf.save_workflow("Monthly Sales", [{"op": "drop_duplicates", "keep": "first"}],
                            state.base_for_workflow(raw, True), base_dir=tmp_path,
                            dictionary={}, auto_clean=True)


def test_entry_app_renders_upload_page():
    at = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=30).run()
    assert not at.exception
    assert any(h.value == "1. Upload" for h in at.header)


def test_workflow_page_starts_session_with_auto_clean():
    at = _page("workflow").run()
    assert not at.exception
    at.text_input(key="wf_name_box").input("Monthly Sales").run()
    _button(at, "Continue").click().run()
    assert not at.exception
    assert at.session_state["workflow_name"] == "Monthly Sales"
    assert at.session_state["workflow_auto"] is True
    assert at.session_state["report"] is not None
    assert len(at.session_state["working"]) == 7  # exact duplicate row removed by Auto Clean


def test_workflow_continue_is_disabled_without_name():
    at = _page("workflow").run()
    assert _button(at, "Continue").disabled


def test_setup_standard_mode_is_passed_to_auto_clean(monkeypatch):
    from app.screens import workflow as wf_page

    seen = []
    real = wf_page.apply_auto_clean

    def spy(*args, **kwargs):
        seen.append(kwargs.get("mode"))
        return real(*args, **kwargs)

    monkeypatch.setattr(wf_page, "apply_auto_clean", spy)
    at = _page("workflow").run()
    at.text_input(key="wf_name_box").input("Monthly Sales").run()
    at.text_input(key="wf_purpose_box").input("Monthly review").run()
    at.radio(key="wf_mode_box").set_value("standard").run()
    _button(at, "Continue").click().run()
    assert not at.exception
    assert seen == ["standard"]
    assert at.session_state["clean_mode"] == "standard"
    assert any("Purpose: Monthly review" in c.value for c in at.caption)


def test_report_page_is_read_only_and_undo_lives_in_top_bar():
    at = _page("workflow").run()
    at.text_input(key="wf_name_box").input("Monthly Sales").run()
    _button(at, "Continue").click().run()
    at = _go(at, "report")
    assert not at.exception
    assert any(h.value == "3. Cleaning report" for h in at.header)
    assert any(b.label.startswith("Undo") for b in at.button)
    assert any(b.label == "Excel file banao" for b in at.button)


def test_standard_mode_risky_suggestions_show_as_decision_cards():
    from core.engine import auto_clean

    messy = pd.DataFrame({
        "Name": ["Asha", "Ravi", "Meena", "Kiran", "Dev", "Priya", "Arjun", "Sara", "Ben", "Tara"],
        "amount": [100, None, 250, 75, None, 300, 120, 90, 410, 55],
    })
    _, report = auto_clean(messy, mode="standard")
    assert any(s.code == "R1" for s in report.suggestions)

    at = _page("report").run()
    at.session_state["report"] = report
    at.session_state["clean_mode"] = "standard"
    at = _go(at, "report")
    assert not at.exception
    assert any(h.value == "Aapka decision" for h in at.subheader)
    assert any("**amount**" in m.value for m in at.markdown)
    assert not any("Abhi data nahi badla" in c.value for c in at.caption)


def test_step_builder_adds_step_but_does_not_approve(tmp_path, monkeypatch):
    at = _go(_page("workflow"), "custom")
    assert not at.exception
    at.selectbox(key="op_pick").select("drop_duplicates").run()
    _button(at, "Plan mein jodo").click().run()
    assert len(at.session_state["plan"]) == 1
    assert not any(b.label == "Approve karo aur chalao" for b in at.button)
    assert len(at.session_state["working"]) == 8  # nothing applied yet


def test_preview_page_approves_plan(tmp_path, monkeypatch):
    at = _go(_page("workflow"), "custom")
    at.selectbox(key="op_pick").select("drop_duplicates").run()
    _button(at, "Plan mein jodo").click().run()

    at = _go(at, "preview")
    assert not at.exception
    _button(at, "Preview dekho").click().run()
    assert at.session_state["preview_state"] is not None
    _button(at, "Approve karo aur chalao").click().run()
    assert not at.exception
    assert at.session_state["plan"] == []
    assert len(at.session_state["working"]) == 7
    assert len(at.session_state["batches"]) == 1


def test_summary_page_shows_explanation_and_script():
    at = _page("summary").run()
    assert not at.exception
    headings = [s.value for s in at.subheader]
    assert {"Data dictionary", "Summary", "Ab tak kya hua", "Script (Python file)"} <= set(headings)
    assert any(c.language == "python" for c in at.code)


def test_saved_workflow_runs_on_new_file(tmp_path, monkeypatch):
    """Page 2 runs a saved workflow; files come from a temp folder, never the real workflows/."""
    wf = _redirect_workflows(tmp_path, monkeypatch)
    saved = _save_sample_workflow(tmp_path, wf)

    at = _page("workflow").run()
    at.selectbox(key="saved_pick").select(saved.slug).run()
    _button(at, "Ye workflow is file par chalao").click().run()
    assert not at.exception
    assert at.session_state["workflow_name"] == "Monthly Sales"
    assert len(at.session_state["working"]) == 7
    assert len(at.session_state["batches"]) == 1


def test_undo_after_saved_workflow_run_drops_its_batch(tmp_path, monkeypatch):
    wf = _redirect_workflows(tmp_path, monkeypatch)
    saved = _save_sample_workflow(tmp_path, wf)

    at = _page("workflow").run()
    at.selectbox(key="saved_pick").select(saved.slug).run()
    _button(at, "Ye workflow is file par chalao").click().run()
    assert len(at.session_state["batches"]) == 1
    assert len(at.session_state["history"]) == 2  # Auto Clean + saved workflow

    _button(at, UNDO).click().run()
    assert not at.exception
    assert at.session_state["batches"] == []
    assert len(at.session_state["history"]) == 1
    assert len(at.session_state["working"]) == 7


def test_end_to_end_upload_to_saved_workflow_rerun(tmp_path, monkeypatch):
    wf = _redirect_workflows(tmp_path, monkeypatch)

    at = _page("workflow").run()                                    # page 1 file loaded by PAGE_SCRIPT
    at.text_input(key="wf_name_box").input("Monthly Sales").run()  # page 2 setup
    _button(at, "Continue").click().run()
    assert len(at.session_state["working"]) == 7

    at = _go(at, "custom")                                          # page 4 step builder
    at.selectbox(key="op_pick").select("filter_rows").run()
    # Form inputs commit on submit, so set them all before the one click.
    at.selectbox(key="filter_rows_column").select("amount")
    at.selectbox(key="filter_rows_operator").select(">")
    at.text_input(key="filter_rows_value").input("100")
    _button(at, "Plan mein jodo").click().run()
    assert len(at.session_state["plan"]) == 1

    at = _go(at, "preview")                                         # page 5 preview and approve
    _button(at, "Preview dekho").click().run()
    # 3 of 7 rows would go (43%), above the 30% gate: Approve waits for the confirm box.
    assert _button(at, "Approve karo aur chalao").disabled
    at.checkbox(key="confirm_plan").check().run()
    _button(at, "Approve karo aur chalao").click().run()
    assert not at.exception
    assert len(at.session_state["working"]) == 4  # Asha 100 is not > 100
    assert len(at.session_state["batches"]) == 1

    _button(at, "Excel file banao").click().run()                   # top bar export
    name, data = at.session_state["export"]
    assert name.endswith(".xlsx") and len(data) > 0

    at = _go(at, "preview")
    _button(at, "Ye steps workflow mein save karo").click().run()
    summaries, broken = wf.list_workflows(tmp_path)
    assert broken == [] and len(summaries) == 1
    slug = summaries[0]["slug"]

    at = _go(at, "workflow")                                        # rerun the saved workflow
    at.selectbox(key="saved_pick").select(slug).run()
    _button(at, "Ye workflow is file par chalao").click().run()
    assert not at.exception
    assert len(at.session_state["working"]) == 4
    assert len(at.session_state["batches"]) == 1


def test_library_page_shows_saved_workflow_explanation(tmp_path, monkeypatch):
    from app import state
    from app.screens import library as lib_page
    from core import workflows as wf
    from core.io import read_table

    raw = read_table(SAMPLE.encode("utf-8"), filename="sample.csv")
    saved = wf.save_workflow("Monthly Sales", [{"op": "drop_duplicates", "keep": "first"}],
                             state.base_for_workflow(raw, True), base_dir=tmp_path,
                             dictionary={"Amount": {"meaning": "Sale amount", "unit": "INR", "notes": ""}},
                             auto_clean=True)
    monkeypatch.setattr(lib_page, "list_workflows", lambda: wf.list_workflows(tmp_path))
    monkeypatch.setattr(lib_page, "load_workflow", lambda slug: wf.load_workflow(slug, tmp_path))

    at = _page("library").run()
    assert not at.exception
    assert at.session_state["library_pick"] == saved.slug
    shown = [m.value for m in at.markdown]
    assert "Auto Clean: ON" in shown
    assert any(text.startswith("Step 2: Removes repeated rows") for text in shown)
    assert any(h.value == "7. Workflows aur history" for h in at.header)


def test_library_page_lists_session_batches(tmp_path, monkeypatch):
    from app.screens import library as lib_page
    from core import workflows as wf

    monkeypatch.setattr(lib_page, "list_workflows", lambda: wf.list_workflows(tmp_path))
    at = _page("custom").run()
    at.selectbox(key="op_pick").select("drop_duplicates").run()
    _button(at, "Plan mein jodo").click().run()
    at = _go(at, "preview")
    _button(at, "Preview dekho").click().run()
    _button(at, "Approve karo aur chalao").click().run()

    at = _go(at, "library")
    assert not at.exception
    assert any(h.value == "Is session ke changes" for h in at.subheader)
    assert len(at.session_state["batches"]) == 1
