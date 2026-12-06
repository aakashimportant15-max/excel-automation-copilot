"""Page 1: upload a CSV or Excel file. Nothing is changed here."""

from __future__ import annotations

import streamlit as st

from app import state


def render() -> None:
    st.header("1. Upload")
    st.caption("File ka original kabhi change nahi hota. Saari cleaning ek copy par hoti hai.")

    uploaded = st.file_uploader(
        "CSV ya Excel file chuno (.csv, .xlsx, .xlsm)",
        type=["csv", "xlsx", "xlsm"],
        key="uploader",
    )
    if uploaded is None:
        if st.session_state.source_name:
            st.info(f"Abhi file: {st.session_state.source_name}")
        return

    # Load once per upload. Reruns of this page must not reset the session.
    if st.session_state.upload_key != uploaded.file_id:
        try:
            state.load_upload(uploaded.getvalue(), uploaded.name)
        except ValueError as exc:
            st.error(str(exc))
            return
        st.session_state.upload_key = uploaded.file_id

    working = st.session_state.working
    st.success(f"'{st.session_state.source_name}' load ho gayi: {len(working)} rows, {working.shape[1]} columns.")
    st.dataframe(working.head(10), hide_index=True)
    st.write("Agla step: page 2 par workflow ka naam do.")
