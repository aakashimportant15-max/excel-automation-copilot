"""Smoke tests for the Streamlit pages. The pages only call core/, so these tests check wiring.

No test saves a workflow: that would write into the real workflows folder.
"""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]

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

PAGE_SCRIPT = """
import streamlit as st
from app import state
import importlib

state.ensure_state()
if st.session_state.raw is None:
    state.load_upload(__DATA__.encode("utf-8"), "sample.csv")
importlib.import_module("app.screens." + st.session_state.get("__page__", "upload")).render()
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


def test_report_page_shows_undo_and_metrics():
    at = _page("workflow").run()
    at.text_input(key="wf_name_box").input("Monthly Sales").run()
    _button(at, "Continue").click().run()
    at = _go(at, "report")
    assert not at.exception
    assert any(b.label.startswith("Undo") for b in at.button)


def test_custom_page_adds_previews_and_approves_a_step():
    at = _go(_page("workflow"), "custom")
    assert not at.exception
    at.selectbox(key="op_pick").select("drop_duplicates").run()
    _button(at, "Plan mein jodo").click().run()
    assert len(at.session_state["plan"]) == 1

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
    from app import state
    from app.screens import workflow as wf_page
    from core import workflows as wf
    from core.io import read_table

    raw = read_table(SAMPLE.encode("utf-8"), filename="sample.csv")
    saved = wf.save_workflow("Monthly Sales", [{"op": "drop_duplicates", "keep": "first"}],
                             state.base_for_workflow(raw, True), base_dir=tmp_path,
                             dictionary={}, auto_clean=True)
    monkeypatch.setattr(wf_page, "list_workflows", lambda: wf.list_workflows(tmp_path))
    monkeypatch.setattr(wf_page, "load_workflow", lambda slug: wf.load_workflow(slug, tmp_path))

    at = _page("workflow").run()
    at.selectbox(key="saved_pick").select(saved.slug).run()
    _button(at, "Ye workflow is file par chalao").click().run()
    assert not at.exception
    assert at.session_state["workflow_name"] == "Monthly Sales"
    assert len(at.session_state["working"]) == 7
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
    assert any(h.value == "6. Workflows aur history" for h in at.header)


def test_library_page_lists_session_batches(tmp_path, monkeypatch):
    from app.screens import library as lib_page
    from core import workflows as wf

    monkeypatch.setattr(lib_page, "list_workflows", lambda: wf.list_workflows(tmp_path))
    at = _page("custom").run()
    at.selectbox(key="op_pick").select("drop_duplicates").run()
    _button(at, "Plan mein jodo").click().run()
    _button(at, "Preview dekho").click().run()
    _button(at, "Approve karo aur chalao").click().run()

    at = _go(at, "library")
    assert not at.exception
    assert any(h.value == "Is session ke changes" for h in at.subheader)
    assert len(at.session_state["batches"]) == 1
