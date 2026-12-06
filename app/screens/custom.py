"""Page 4: build a custom plan step by step, preview it, approve it, then run and save it.

Nothing changes the working copy until the user approves a preview that matches the current plan.
"""

from __future__ import annotations

import streamlit as st

from app import state
from core.engine import LargeDeleteError, PlanError, apply_plan, preview, validate_plan
from core.explain import explain_plan
from core.intent import SUMMARY, TASK, classify
from core.ops.transforms import AGGS
from core.step_builder import BUILDER_OPS, LABELS, Field, StepError, build_step, fields_for
from core.workflows import WorkflowError, save_workflow

NO_CHOICE = ""


def render() -> None:
    st.header("4. Custom task")
    flash = st.session_state.pop("flash", None)
    if flash:
        st.success(flash)
    if not state.require_file():
        return

    _intent_box()
    working = st.session_state.working
    op = st.selectbox("Kya step chahiye?", BUILDER_OPS, key="op_pick",
                      format_func=lambda o: LABELS.get(o, o))
    _step_form(op, working)
    st.divider()
    _plan_box(working)
    st.divider()
    _save_box()


def _intent_box() -> None:
    text = st.text_input("Aap kya chahte ho? (sirf likhne se kuch nahi badalta)", key="intent_text",
                         placeholder="jaise: duplicate rows hatao")
    kind = classify(text)
    if kind == SUMMARY:
        st.info("Ye summary ka sawaal lagta hai. Summary aur script ke liye page 5 dekho. Yahan data nahi badlega.")
    elif kind == TASK:
        st.caption("Ye data badalne ka kaam lagta hai. Neeche step banao, preview dekho, phir approve karo.")


def _widget(op: str, field: Field, columns: list[str]):
    """One form widget per field. Keys include the op so each op keeps its own inputs."""
    label = field.name if field.required else f"{field.name} (optional)"
    key = f"{op}_{field.name}"
    if field.kind == "column":
        return st.selectbox(label, [NO_CHOICE] + columns, key=key)
    if field.kind == "columns":
        return st.multiselect(label, columns, key=key)
    if field.kind == "choice":
        options = list(field.choices)
        if field.default is not None:
            return st.selectbox(label, options, index=options.index(field.default), key=key)
        return st.selectbox(label, [NO_CHOICE] + options, key=key)
    if field.kind == "bool":
        return st.checkbox(label, value=bool(field.default), key=key)
    if field.kind == "value":
        return st.text_input(label, key=key, help="Blank cells mein ye value bharegi.")
    if field.kind == "mapping":
        st.caption(f"{label}: naya naam likho, jis column ka naam nahi badalna wahan khaali chhodo.")
        return {col: st.text_input(col, key=f"{key}_{col}", max_chars=80) for col in columns}
    if field.kind == "agg":
        st.caption(f"{label}: column ke saamne function chuno, ya '-' rakho.")
        return {col: st.selectbox(col, [NO_CHOICE] + list(AGGS), key=f"{key}_{col}") for col in columns}
    return st.text_input(label, key=key, max_chars=200)


def _step_form(op: str, working) -> None:
    columns = [str(c) for c in working.columns]
    st.subheader(LABELS.get(op, op))
    with st.form(f"form_{op}"):
        values = {f.name: _widget(op, f, columns) for f in fields_for(op)}
        added = st.form_submit_button("Plan mein jodo")
    if not added:
        return
    try:
        step = build_step(op, values, working)
    except StepError as exc:
        st.error(str(exc))
        return
    st.session_state.plan.append(step)
    st.success("Step plan mein jud gaya. Neeche preview dekho.")


def _plan_box(working) -> None:
    plan = st.session_state.plan
    st.subheader("Plan")
    if not plan:
        st.caption("Abhi koi step nahi. Upar se step jodo.")
        return

    errors = validate_plan(plan)
    if errors:
        st.error(errors[0])
    else:
        for line in explain_plan(plan):
            st.write(line)

    left, middle, _ = st.columns([1, 1, 3])
    if left.button("Last step hatao"):
        plan.pop()
        st.rerun()
    if middle.button("Plan khali karo"):
        st.session_state.plan = []
        st.rerun()

    if st.button("Preview dekho", type="primary", disabled=bool(errors)):
        st.session_state.preview_state = _preview_entry(working, plan)
    _show_preview(working, plan)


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
                                  dictionary=st.session_state.dictionary, auto_clean=auto)
        except (WorkflowError, ValueError) as exc:
            st.error(str(exc))
            return
        st.success(f"Workflow '{saved.name}' save ho gaya ({len(steps)} steps).")
