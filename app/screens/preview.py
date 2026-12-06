"""Page 5: preview the plan, approve it, then save it into a workflow.

Nothing changes the working copy until the user approves a preview that matches the current plan.
"""

from __future__ import annotations

import streamlit as st

from app import state
from core.engine import LargeDeleteError, PlanError, apply_plan, preview, validate_plan
from core.explain import explain_plan
from core.workflows import WorkflowError, save_workflow


def render() -> None:
    st.header("5. Preview and approve")
    flash = st.session_state.pop("flash", None)
    if flash:
        st.success(flash)
    if not state.require_file():
        return

    working = st.session_state.working
    plan = st.session_state.plan
    st.subheader("Plan")
    if not plan:
        st.caption("Abhi koi step plan mein nahi hai. Page 4 par step banao.")
    else:
        errors = validate_plan(plan)
        if errors:
            st.error(errors[0])
        else:
            for line in explain_plan(plan):
                st.write(line)
        if st.button("Preview dekho", type="primary", disabled=bool(errors)):
            st.session_state.preview_state = _preview_entry(working, plan)
        _show_preview(working, plan)
    st.divider()
    _save_box()


def _preview_entry(working, plan) -> dict:
    """Keeps the preview tied to the exact plan it was made for."""
    result = preview(working, plan)
    return {"plan_text": repr(plan), "result": result}


def _show_preview(working, plan) -> None:
    entry = st.session_state.get("preview_state")
    if not entry or entry["plan_text"] != repr(plan):
        if entry:
            st.caption("Plan badal gaya hai. Dobara preview dekho.")
        return

    result = entry["result"]
    if not result.ok:
        st.error(result.error)
        return
    st.dataframe(result.result.head(10), hide_index=True)
    diff = result.diff or {}
    st.caption(f"Rows: {diff.get('rows_before')} -> {diff.get('rows_after')}; "
               f"columns added: {len(diff.get('cols_added', []))}, removed: {len(diff.get('cols_removed', []))}.")

    confirm = False
    if result.needs_confirm:
        st.warning(result.warning)
        confirm = st.checkbox(state.CONFIRM_LABEL, key="confirm_plan")

    if st.button("Approve karo aur chalao", type="primary", disabled=result.needs_confirm and not confirm):
        _approve(working, plan, confirm)


def _approve(working, plan, confirm: bool) -> None:
    history = st.session_state.history
    try:
        result_df, _ = apply_plan(working, plan, history=history, label=state.CUSTOM_LABEL,
                                  confirm_large_delete=confirm)
    except (LargeDeleteError, PlanError, ValueError) as exc:
        st.error(str(exc))
        return
    batches = list(st.session_state.batches) + [list(plan)]
    state.store_result(result_df, st.session_state.report, history, batches)
    st.session_state.plan = []
    st.session_state.preview_state = None
    st.session_state.flash = "Plan chal gaya. Page 3 par report dekho; Undo se ye step wapas le sakte ho."
    st.rerun()


def _save_box() -> None:
    st.subheader("Workflow save karo")
    steps = [step for batch in st.session_state.batches for step in batch]
    if not steps:
        st.caption("Approved steps hone par hi workflow save hoga.")
        return
    if st.button("Ye steps workflow mein save karo"):
        auto = st.session_state.workflow_auto
        base = state.base_for_workflow(st.session_state.raw, auto)
        try:
            saved = save_workflow(st.session_state.workflow_name or "Workflow", steps, source_df=base,
                                  dictionary=st.session_state.dictionary, auto_clean=auto,
                                  purpose=st.session_state.purpose, notes=st.session_state.notes)
        except (WorkflowError, ValueError) as exc:
            st.error(str(exc))
            return
        st.success(f"Workflow '{saved.name}' save ho gaya ({len(steps)} steps).")
