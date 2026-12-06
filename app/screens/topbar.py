"""Top bar shown on every page: status chips, Undo and Excel export.

Undo goes through state.undo_last, so the report and approved batches stay in step with history.
Export writes a new .xlsx only; the uploaded file is never changed.
"""

from __future__ import annotations

import streamlit as st

from app import state

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def render() -> None:
    if st.session_state.working is None:
        return
    _chips()
    _actions()


def _chips() -> None:
    working = st.session_state.working
    report = st.session_state.report
    chips = [
        (f"File: {st.session_state.source_name}", "gray"),
        (f"{len(working)} rows x {working.shape[1]} cols", "gray"),
    ]
    if report is None:
        chips.append(("Auto Clean: nahi chala", "gray"))
    else:
        chips.append(("Auto Clean: ON", "green"))
        chips.append((f"Mode: {st.session_state.clean_mode.capitalize()}", "blue"))
        if report.suggestions:
            chips.append((f"Risky suggestions: {len(report.suggestions)}", "red"))
    if st.session_state.workflow_name:
        chips.append((f"Workflow: {st.session_state.workflow_name}", "violet"))

    columns = st.columns(len(chips))
    for column, (label, color) in zip(columns, chips):
        with column:
            st.badge(label, color=color)
    if st.session_state.purpose:
        st.caption(f"Purpose: {st.session_state.purpose}")


def _actions() -> None:
    history = st.session_state.history
    _, undo_col, export_col = st.columns([6, 2, 2])
    with undo_col:
        if st.button("Undo (last change wapas)", disabled=len(history) == 0, key="topbar_undo"):
            state.undo_last()
            st.rerun()
        st.caption(f"Undo ke liye {len(history)} change(s) hain.")
    with export_col:
        if st.button("Excel file banao", disabled=st.session_state.working is None, key="topbar_export"):
            st.session_state.export = state.export_bytes(st.session_state.working, st.session_state.report)
        export = st.session_state.export
        if export:
            name, data = export
            st.download_button("Excel download karo", data=data, file_name=name, mime=XLSX_MIME,
                               key="topbar_download")
