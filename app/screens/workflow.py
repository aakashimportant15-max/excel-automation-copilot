"""Page 2: name the workflow, choose Auto Clean, and start the session (or run a saved workflow)."""

from __future__ import annotations

import streamlit as st

from app import state
from core.engine import LargeDeleteError, apply_auto_clean
from core.history import History
from core.workflows import WorkflowError, check_compatibility, list_workflows, load_workflow, rerun

NAME_MAX = 80


def render() -> None:
    st.header("2. Workflow")
    if not state.require_file():
        return

    st.caption("Pehle workflow ka naam do. Naam ke bina session shuru nahi hota.")
    name = st.text_input("Workflow name", key="wf_name_box", max_chars=NAME_MAX,
                         placeholder="jaise Monthly Sales Report").strip()
    auto = st.toggle("Auto Clean (ON = safe cleaning pehle chalao)", value=True, key="wf_auto_box")
    st.caption("Auto Clean: " + ("ON" if auto else "OFF") + ". Risky steps kabhi apne aap nahi chalte.")

    confirm = False
    if st.session_state.delete_warning:
        st.warning(st.session_state.delete_warning)
        confirm = st.checkbox(state.CONFIRM_LABEL, key="confirm_big")

    if st.button("Continue", type="primary", disabled=not name):
        _start_session(name, auto, confirm)

    st.divider()
    st.subheader("Ya purana workflow chalao")
    items, broken = list_workflows()
    if broken:
        st.warning("Yeh workflow files padh nahi ho payin: " + ", ".join(broken))
    if not items:
        st.caption("Abhi koi saved workflow nahi hai.")
        return

    labels = {item["slug"]: f"{item['name']} ({item['steps']} steps)" for item in items}
    slug = st.selectbox("Saved workflow", [""] + list(labels), key="saved_pick",
                        format_func=lambda s: labels.get(s, "-- chuno --"))
    if st.button("Ye workflow is file par chalao", disabled=not slug):
        _run_saved(slug, confirm)


def _start_session(name: str, auto: bool, confirm: bool) -> None:
    raw = st.session_state.raw
    history = History()
    try:
        if auto:
            working, report = apply_auto_clean(raw, history=history, confirm_large_delete=confirm)
        else:
            working, report = raw.copy(), None
    except LargeDeleteError as exc:
        st.session_state.delete_warning = str(exc)
        st.rerun()
    state.store_result(working, report, history)
    st.session_state.workflow_name = name
    st.session_state.workflow_auto = auto
    st.success("Session shuru ho gaya. Page 3 par report dekho.")


def _run_saved(slug: str, confirm: bool) -> None:
    raw = st.session_state.raw
    try:
        workflow = load_workflow(slug)
    except WorkflowError as exc:
        st.error(str(exc))
        return

    base = state.base_for_workflow(raw, workflow.auto_clean)
    compat = check_compatibility(workflow, base)
    if not compat.ok:
        st.error("Ye workflow is file par nahi chalega:\n\n" + "\n".join(compat.messages()))
        return

    history = History()
    try:
        if workflow.auto_clean:
            working, report = apply_auto_clean(raw, history=history, confirm_large_delete=confirm)
        else:
            working, report = raw.copy(), None
        working, _ = rerun(workflow, working, history=history, confirm_large_delete=confirm)
    except LargeDeleteError as exc:
        st.session_state.delete_warning = str(exc)
        st.rerun()
    except WorkflowError as exc:
        st.error(str(exc))
        return
    batches = [workflow.plan] if workflow.plan else []
    state.store_result(working, report, history, batches)
    st.session_state.workflow_name = workflow.name
    st.session_state.workflow_auto = workflow.auto_clean
    st.success(f"Workflow '{workflow.name}' chal gaya. Page 3 par report dekho.")
