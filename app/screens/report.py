"""Page 3: Auto Clean report with decision cards. Shows only what core/ reports.

Undo and Excel export are in the top bar (app/screens/topbar.py), so they work on every page.
"""

from __future__ import annotations

import streamlit as st

from app import state


def render() -> None:
    st.header("3. Cleaning report")
    if not state.require_file():
        return

    working = st.session_state.working
    report = st.session_state.report

    if report is None:
        st.info("Is session mein Auto Clean nahi chala. Page 2 par Auto Clean ON karke Continue dabao.")
    else:
        c1, c2, c3 = st.columns(3)
        c1.metric("Rows", f"{report.rows_before} -> {report.rows_after}")
        c2.metric("Columns", f"{report.cols_before} -> {report.cols_after}")
        c3.metric("Changes", len(report.actions))
        for line in report.lines():
            st.text(line)
        _decision_cards(report)
        with st.expander("Poori report (table)"):
            st.dataframe(report.to_frame(), hide_index=True)

    st.subheader("Abhi ka data")
    st.caption(f"{len(working)} rows, {working.shape[1]} columns")
    st.dataframe(working.head(20), hide_index=True)


def _decision_cards(report) -> None:
    """One card per risky suggestion. Suggestions never change data; the user decides on page 4."""
    st.subheader("Aapka decision")
    if not report.suggestions:
        if st.session_state.clean_mode == "safe":
            st.caption("Risky suggestions Safe mode mein nahi dikhte. Standard mode page 2 par chuno.")
        else:
            st.caption("Is file mein koi risky suggestion nahi mila.")
        return

    st.caption("Ye suggestions abhi data nahi badalte. Lagana ho to page 4 par step banao.")
    for suggestion in report.suggestions:
        with st.container(border=True):
            st.badge(suggestion.code, color="red")
            st.markdown(f"**{suggestion.column or '-'}**: {suggestion.message}")
