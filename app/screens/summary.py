"""Page 6: data dictionary, summary, plain-language explanation and the generated script.

Every number here comes from core/ (pandas). Nothing on this page sends data anywhere.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from app import state
from core.data_dictionary import DictionaryError, clean_dictionary, suggest_dictionary
from core.describe import describe, render as render_facts
from core.explain import explain_plan
from core.script_gen import generate_script

FIELDS = ("meaning", "unit", "notes")


def render() -> None:
    st.header("6. Summary aur script")
    if not state.require_file():
        return
    working = st.session_state.working
    _dictionary_box(working)
    st.divider()
    _summary_box(working)
    st.divider()
    steps = [step for batch in st.session_state.batches for step in batch]
    auto_first = st.session_state.report is not None
    _explain_box(steps, auto_first)
    st.divider()
    _script_box(steps, auto_first)


def _text(value) -> str:
    return "" if value is None or pd.isna(value) else str(value)


def _dictionary_box(working) -> None:
    st.subheader("Data dictionary")
    st.caption("Har column ka matlab likho. Ye sirf summary aur workflow file mein jaata hai; data nahi badalta.")
    columns = [str(c) for c in working.columns]
    current = st.session_state.dictionary
    suggested = suggest_dictionary(columns)
    rows = []
    for col in columns:
        entry = current.get(col) or suggested[col]
        rows.append({"column": col, **{field: entry.get(field, "") for field in FIELDS}})
    frame = pd.DataFrame(rows, columns=["column", *FIELDS])
    edited = st.data_editor(frame, key=f"dict_{st.session_state.source_name}", hide_index=True,
                            disabled=["column"])
    if st.button("Dictionary save karo"):
        data = {_text(row["column"]): {field: _text(row[field]) for field in FIELDS}
                for row in edited.to_dict("records")}
        try:
            st.session_state.dictionary = clean_dictionary(data)
        except DictionaryError as exc:
            st.error(str(exc))
        else:
            st.success("Dictionary save ho gaya.")


def _summary_box(working) -> None:
    st.subheader("Summary")
    facts = describe(working, st.session_state.dictionary, st.session_state.report)
    st.markdown(render_facts(facts))


def _explain_box(steps: list[dict], auto_first: bool) -> None:
    st.subheader("Ab tak kya hua")
    try:
        lines = explain_plan(steps, auto_clean_first=auto_first)
    except ValueError as exc:
        st.error(str(exc))
        return
    if not lines:
        st.caption("Abhi koi approved step nahi.")
        return
    for line in lines:
        st.write(line)


def _script_box(steps: list[dict], auto_first: bool) -> None:
    st.subheader("Script (Python file)")
    st.caption("Ye script sirf dikhane aur download karne ke liye hai. App ise nahi chalati.")
    try:
        script = generate_script(steps, auto_clean_first=auto_first)
    except ValueError as exc:
        st.error(str(exc))
        return
    stem = Path(st.session_state.source_name or "data").stem
    st.download_button("Script download karo", data=script.encode("utf-8"),
                       file_name=f"{stem}_script.py", mime="text/x-python")
    with st.expander("Script dekho"):
        st.code(script, language="python")
