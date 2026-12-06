"""Page 7: saved workflows (read-only) and the steps approved in this session.

Explanations come from core/explain.py. Workflow files are only read here, never changed.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from core.explain import explain_plan
from core.workflows import WorkflowError, list_workflows, load_workflow


def render() -> None:
    st.header("7. Workflows aur history")
    _saved_workflows()
    st.divider()
    _session_history()


def _saved_workflows() -> None:
    st.subheader("Saved workflows")
    items, broken = list_workflows()
    if broken:
        st.warning("Yeh workflow files padh nahi ho payin: " + ", ".join(broken))
    if not items:
        st.caption("Abhi koi saved workflow nahi hai. Page 4 par step banao, page 5 par approve karke save karo.")
        return

    st.dataframe(pd.DataFrame([
        {"Naam": item["name"], "Steps": item["steps"], "Banaya gaya": item["created"]}
        for item in items
    ]), hide_index=True, width="stretch")

    labels = {item["slug"]: item["name"] for item in items}
    slug = st.selectbox("Workflow dekho", list(labels), format_func=labels.get, key="library_pick")
    try:
        workflow = load_workflow(slug)
    except WorkflowError as exc:
        st.error(str(exc))
        return

    st.write("Auto Clean: " + ("ON" if workflow.auto_clean else "OFF"))
    try:
        lines = explain_plan(workflow.plan, auto_clean_first=workflow.auto_clean)
    except ValueError as exc:
        st.error(f"Is workflow ke steps samajh nahi aaye: {exc}")
        return
    for line in lines:
        st.write(line)
    if workflow.dictionary:
        st.caption("Data dictionary")
        st.dataframe(pd.DataFrame.from_dict(workflow.dictionary, orient="index"),
                     width="stretch")


def _session_history() -> None:
    st.subheader("Is session ke changes")
    history = st.session_state.history
    st.write(f"Undo ke liye {len(history)} change(s) hain. Undo upar ki top bar mein hai.")
    batches = st.session_state.batches
    if not batches:
        st.caption("Is session mein abhi koi custom step approve nahi hua.")
        return
    for number, plan in enumerate(batches, start=1):
        st.write(f"Run {number}")
        for line in explain_plan(plan):
            st.write(line)
    st.caption(f"Source file: {st.session_state.source_name or '-'}; "
               f"workflow: {st.session_state.workflow_name or '-'}")
