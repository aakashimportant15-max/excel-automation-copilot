"""Session state shared by the pages, plus thin helpers that call core/.

Nothing here cleans data itself. Widget values that must survive a page change are copied
into plain session keys, because Streamlit drops widget state for pages that were not rendered.
"""

from __future__ import annotations

import tempfile

import pandas as pd
import streamlit as st

from core.autoclean import auto_clean
from core.history import History
from core.io import output_path, read_table, write_workbook

CONFIRM_LABEL = "Haan, itni rows hatane ki confirm karta hoon"
CUSTOM_LABEL = "custom plan"        # history label for steps approved on page 5
WORKFLOW_PREFIX = "workflow "       # history label written by a saved workflow run
CLEAN_MODES = ("safe", "standard")  # standard adds risky suggestions only; it never changes data

_DEFAULTS = (
    ("raw", None),              # the file as uploaded; never changed
    ("source_name", ""),
    ("upload_key", None),
    ("working", None),          # the copy the pages work on
    ("report", None),           # CleanReport from Auto Clean, or None
    ("workflow_name", ""),      # name for this session's workflow, set when the session starts
    ("workflow_auto", True),    # Auto Clean flag used for this session
    ("clean_mode", "safe"),     # Auto Clean mode chosen on page 2
    ("purpose", ""),            # optional, typed on page 2; shown in the top bar and saved with the workflow
    ("notes", ""),              # optional, typed on page 2; saved with the workflow
    ("delete_warning", ""),     # shown when a run was stopped by the row-delete gate
    ("export", None),           # (file name, bytes) of the last Excel export; cleared on any change
    ("preview_state", None),    # last preview, tied to the plan it was made for
)


def ensure_state() -> None:
    for key, value in _DEFAULTS:
        st.session_state.setdefault(key, value)
    # Mutable defaults are created per session, never shared through _DEFAULTS.
    st.session_state.setdefault("plan", [])          # steps built on page 4, not yet approved
    st.session_state.setdefault("batches", [])       # approved steps, one list per run, for save
    st.session_state.setdefault("dictionary", {})    # data dictionary edited on page 6
    st.session_state.setdefault("history", History())


def load_upload(data: bytes, name: str) -> None:
    """Reads an uploaded file and starts a fresh session on it. Raises ValueError with a safe message."""
    df = read_table(data, filename=name)
    st.session_state.raw = df
    st.session_state.source_name = name
    st.session_state.working = df.copy()
    st.session_state.report = None
    st.session_state.plan = []
    st.session_state.batches = []
    st.session_state.history = History()
    st.session_state.delete_warning = ""
    st.session_state.export = None
    st.session_state.preview_state = None
    st.session_state.dictionary = {}
    st.session_state.workflow_name = ""
    st.session_state.workflow_auto = True
    st.session_state.clean_mode = "safe"
    st.session_state.purpose = ""
    st.session_state.notes = ""


def store_result(working: pd.DataFrame, report, history: History, batches: list | None = None) -> None:
    st.session_state.working = working
    st.session_state.report = report
    st.session_state.history = history
    st.session_state.batches = batches if batches is not None else []
    st.session_state.delete_warning = ""
    st.session_state.export = None
    st.session_state.preview_state = None


def undo_last() -> str | None:
    """Undoes the last history entry and keeps report and batches in step with it. Returns its label."""
    result = st.session_state.history.undo()
    if result is None:
        return None
    label, previous = result
    st.session_state.working = previous
    st.session_state.export = None
    st.session_state.preview_state = None
    if label == CUSTOM_LABEL or label.startswith(WORKFLOW_PREFIX):
        if st.session_state.batches:
            st.session_state.batches.pop()
    if label == "auto clean":
        st.session_state.report = None
        st.session_state.batches = []
    return label


def base_for_workflow(raw: pd.DataFrame, use_auto_clean: bool) -> pd.DataFrame:
    """The frame a workflow is saved from and checked against: raw, or raw after Auto Clean."""
    if not use_auto_clean:
        return raw
    cleaned, _ = auto_clean(raw)
    return cleaned


def export_bytes(df: pd.DataFrame, report) -> tuple[str, bytes]:
    """Writes the working copy to a temporary .xlsx and returns (file name, bytes). Source is untouched."""
    extra = {"Report": report.to_frame()} if report is not None else {}
    with tempfile.TemporaryDirectory() as tmp:
        path = write_workbook(output_path(tmp, st.session_state.source_name or "data.csv"), df, extra)
        return path.name, path.read_bytes()


def require_file() -> bool:
    if st.session_state.working is None:
        st.info("Pehle page 1 par file upload karo.")
        return False
    return True
