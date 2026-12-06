"""Plan engine: static validation, dry-run preview with a diff, and apply with undo.

A plan is a list of {"op": name, ...params}. Only ops in core/ops/transforms.SPECS run.
Nothing is executed from text: no eval, no exec, no LLM output runs as code.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from core.history import History
from core.ops.transforms import SPECS


class PlanError(ValueError):
    """step=None means the message already says where the problem is (plan validation)."""

    def __init__(self, step: int | None, op: str, message: str):
        super().__init__(message if step is None else f"Step {step + 1} ({op}): {message}")
        self.step = step
        self.op = op
        self.message = message


@dataclass
class Preview:
    ok: bool
    result: pd.DataFrame | None = None
    error: str = ""
    outputs: dict[str, Any] = field(default_factory=dict)
    diff: dict[str, Any] = field(default_factory=dict)


def validate_plan(plan: Any) -> list[str]:
    """Checks the plan's shape only (ops, parameter names, required fields). Column checks happen in run."""
    if not isinstance(plan, list):
        return ["plan must be a list of steps"]
    errors = []
    for i, step in enumerate(plan, start=1):
        if not isinstance(step, dict) or "op" not in step:
            errors.append(f"Step {i}: each step needs an 'op' field")
            continue
        spec = SPECS.get(step["op"])
        if spec is None:
            errors.append(f"Step {i}: operation '{step['op']}' is not allowed")
            continue
        params = {k for k in step if k != "op"}
        unknown = params - set(spec.required) - set(spec.optional)
        if unknown:
            errors.append(f"Step {i} ({spec.name}): unknown parameter(s) {', '.join(sorted(unknown))}")
        missing = [k for k in spec.required if k not in step]
        if missing:
            errors.append(f"Step {i} ({spec.name}): missing {', '.join(missing)}")
    return errors


def run_plan(df: pd.DataFrame, plan: list[dict], tables: dict[str, pd.DataFrame] | None = None):
    """Runs the steps in order on a copy. Returns (result_df, outputs). Raises PlanError on the first failure."""
    errors = validate_plan(plan)
    if errors:
        raise PlanError(None, "plan", errors[0])
    ctx: dict[str, Any] = {"tables": tables or {}, "outputs": {}}
    out = df.copy()
    for i, step in enumerate(plan):
        spec = SPECS[step["op"]]
        params = {k: v for k, v in step.items() if k != "op"}
        try:
            out = spec.run(out, params, ctx)
        except PlanError:
            raise
        except (ValueError, KeyError, TypeError) as exc:
            raise PlanError(i, spec.name, str(exc)) from exc
    return out, ctx["outputs"]


def _diff(before: pd.DataFrame, after: pd.DataFrame) -> dict[str, Any]:
    added = [c for c in after.columns if c not in before.columns]
    removed = [c for c in before.columns if c not in after.columns]
    common = [c for c in before.columns if c in after.columns]
    dtype_changes = {c: [str(before[c].dtype), str(after[c].dtype)]
                     for c in common if str(before[c].dtype) != str(after[c].dtype)}
    changed_cells = None
    if len(before) == len(after) and common:
        b = before[common].astype("object").reset_index(drop=True)
        a = after[common].astype("object").reset_index(drop=True)
        changed_cells = int((b.ne(a) & ~(b.isna() & a.isna())).sum().sum())
    return {
        "rows_before": len(before), "rows_after": len(after),
        "cols_added": added, "cols_removed": removed,
        "dtype_changes": dtype_changes, "changed_cells": changed_cells,
    }


def preview(df: pd.DataFrame, plan: list[dict], tables=None, sample_rows: int = 5) -> Preview:
    """Dry run. Never changes df. Returns the result sample and a diff for the user to approve."""
    try:
        result, outputs = run_plan(df, plan, tables)
    except PlanError as exc:
        return Preview(ok=False, error=str(exc))
    return Preview(ok=True, result=result.head(sample_rows), outputs=outputs,
                   diff=_diff(df, result))


def apply_plan(df: pd.DataFrame, plan: list[dict], history: History | None = None,
               tables=None, label: str = "plan") -> tuple[pd.DataFrame, dict[str, Any]]:
    """Applies an approved plan. Pushes the previous state to history so it can be undone."""
    result, outputs = run_plan(df, plan, tables)
    if history is not None:
        history.push(label, df)
    return result, outputs
