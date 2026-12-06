"""Page 2: Setup. Name the workflow, choose Auto Clean and its mode, then start the session (or run a saved workflow)."""

from __future__ import annotations

import streamlit as st

from app import state
from core.engine import LargeDeleteError, apply_auto_clean
from core.history import History
from core.workflows import WorkflowError, check_compatibility, list_workflows, load_workflow, rerun

NAME_MAX = 80
MODE_LABELS = {
    "safe": "Safe",
    "standard": "Standard (risky suggestions bhi report mein)",
}
MODE_HELP = {
    "safe": "Safe: sirf safe cleaning (naam, spaces, blank rows, duplicates, numbers, dates, yes/no).",
    "standard": "Standard: safe cleaning ke saath risky cheezein sirf suggestion ban ke report mein dikhengi. "
                "Data phir bhi nahi badlega.",
}


def render() -> None:
    st.header("2. Setup")
    if not state.require_file():
        return

    st.caption("Pehle workflow ka naam do. Naam ke bina session shuru nahi hota.")
    name = st.text_input("Workflow name", key="wf_name_box", max_chars=NAME_MAX,
                         placeholder="jaise Monthly Sales Report").strip()
    auto = st.toggle("Auto Clean (ON = safe cleaning pehle chalao)", value=True, key="wf_auto_box")
    mode = st.radio("Auto Clean mode", state.CLEAN_MODES,
                    index=state.CLEAN_MODES.index(st.session_state.clean_mode),
                    format_func=MODE_LABELS.get, horizontal=True, disabled=not auto, key="wf_mode_box")
    if auto:
        st.caption(MODE_HELP[mode] + " Risky steps kabhi apne aap data nahi badalte.")
    else:
        st.caption("Auto Clean OFF hai: file jaisi hai waisi hi use hogi.")
    purpose = st.text_input("Purpose (optional)", key="wf_purpose_box", max_chars=120,
                            placeholder="jaise Maheene ka sales report")
    notes = st.text_area("Notes (optional, workflow file mein save hota hai)", key="wf_notes_box", max_chars=500)

    confirm = False
    if st.session_state.delete_warning:
        st.warning(st.session_state.delete_warning)
        confirm = st.checkbox(state.CONFIRM_LABEL, key="confirm_big")

    if st.button("Continue", type="primary", disabled=not name):
        _start_session(name=name, auto=auto, mode=mode, confirm=confirm,
                       purpose=purpose.strip(), notes=notes.strip())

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
        _run_saved(slug, mode=mode, confirm=confirm, purpose=purpose.strip(), notes=notes.strip())


def _remember(*, name: str, auto: bool, mode: str, purpose: str, notes: str) -> None:
    st.session_state.workflow_name = name
    st.session_state.workflow_auto = auto
    st.session_state.clean_mode = mode
    st.session_state.purpose = purpose
    st.session_state.notes = notes


def _start_session(*, name: str, auto: bool, mode: str, confirm: bool, purpose: str, notes: str) -> None:
    history = History()
    try:
        if auto:
            working, report = apply_auto_clean(st.session_state.raw, history=history, mode=mode,
                                               confirm_large_delete=confirm)
        else:
            working, report = st.session_state.raw.copy(), None
    except LargeDeleteError as exc:
        st.session_state.delete_warning = str(exc)
        st.rerun()
    _remember(name=name, auto=auto, mode=mode, purpose=purpose, notes=notes)
    state.store_result(working, report, history)
    st.success("Session shuru ho gaya. Page 3 par report dekho.")


def _run_saved(slug: str, *, mode: str, confirm: bool, purpose: str, notes: str) -> None:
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
            working, report = apply_auto_clean(raw, history=history, mode=mode, confirm_large_delete=confirm)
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
    _remember(name=workflow.name, auto=workflow.auto_clean, mode=mode,
              purpose=purpose or workflow.purpose, notes=notes or workflow.notes)
    st.success(f"Workflow '{workflow.name}' chal gaya. Page 3 par report dekho.")
