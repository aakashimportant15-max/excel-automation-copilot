"""Page 3: Auto Clean report, undo, and Excel download. Shows only what core/ reports."""

from __future__ import annotations

import streamlit as st

from app import state


def render() -> None:
    st.header("3. Cleaning report")
    if not state.require_file():
        return

    working = st.session_state.working
    report = st.session_state.report
    history = st.session_state.history

    if report is None:
        st.info("Is session mein Auto Clean nahi chala. Upar workflow page par Auto Clean ON karke Continue dabao.")
    else:
        c1, c2, c3 = st.columns(3)
        c1.metric("Rows", f"{report.rows_before} -> {report.rows_after}")
        c2.metric("Columns", f"{report.cols_before} -> {report.cols_after}")
        c3.metric("Changes", len(report.actions))
        for line in report.lines():
            st.text(line)
        st.dataframe(report.to_frame(), hide_index=True)

    st.subheader("Abhi ka data")
    st.caption(f"{len(working)} rows, {working.shape[1]} columns")
    st.dataframe(working.head(20), hide_index=True)

    col_undo, col_export = st.columns(2)
    with col_undo:
        if st.button("Undo (last change wapas)", disabled=len(history) == 0):
            label, previous = history.undo()
            st.session_state.working = previous
            st.session_state.export = None
            if label == state.CUSTOM_LABEL and st.session_state.batches:
                st.session_state.batches.pop()
            if label == "auto clean":
                st.session_state.report = None
                st.session_state.batches = []
            st.rerun()
        st.caption(f"Undo ke liye {len(history)} change(s) hain.")
    with col_export:
        if st.button("Excel file banao"):
            st.session_state.export = state.export_bytes(working, report)
        export = st.session_state.get("export")
        if export:
            name, data = export
            st.download_button("Excel download karo", data=data, file_name=name,
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
