"""B2 benchmark: Step Builder plans on the committed messy orders file.

Run from the project root:  python benchmarks/run_b2.py

What it measures (no LLM is involved):
  * plan validity      - validate_plan() returns no errors for the hand-written plan
  * execution accuracy - engine output equals the independent pandas gold table
  * delete gate        - the >30% row-removal gate fires exactly when the gold says it should
  * script == engine   - generated script, run in a subprocess, writes the same table
  * unsafe block rate  - each unsafe plan is refused before it changes the data

Inputs are read only; results go to benchmarks/b2_results.json and b2_results.md.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmarks"))

import pandas as pd  # noqa: E402

from core.engine import LargeDeleteError, PlanError, apply_plan, validate_plan  # noqa: E402
from core.history import History  # noqa: E402
from core.io import read_table, write_workbook  # noqa: E402
from core.script_gen import generate_script  # noqa: E402
from custom_tasks import ORDERS, REGIONS, TASKS, UNSAFE, canon_frame  # noqa: E402

GATE_RATIO = 0.30
RESULTS_JSON = ROOT / "benchmarks" / "b2_results.json"
RESULTS_MD = ROOT / "benchmarks" / "b2_results.md"


def _first_diff(gold, got) -> str:
    if gold[0] != got[0]:
        return f"columns differ: gold {list(gold[0])} got {list(got[0])}"
    if len(gold[1]) != len(got[1]):
        return f"rows differ: gold {len(gold[1])} got {len(got[1])}"
    for i, (g, h) in enumerate(zip(gold[1], got[1])):
        if g != h:
            return f"row {i}: gold {list(g)} got {list(h)}"
    return ""


def _lookups(task):
    return {"regions": REGIONS} if task.uses_lookup else {}


def _tables():
    return {"regions": read_table(REGIONS)}


def run_engine(task, source: pd.DataFrame, confirm: bool):
    """Return (frame, None) on success or (None, error_name, message)."""
    try:
        out, _ = apply_plan(
            source.copy(), task.plan, history=History(), tables=_tables(),
            label=task.id, confirm_large_delete=confirm,
        )
        return out, None, ""
    except LargeDeleteError as exc:
        return None, "LargeDeleteError", str(exc)
    except PlanError as exc:
        return None, "PlanError", str(exc)


def run_script(task, engine_df, tmp: Path) -> dict:
    """Generate, run and compare the script with the engine output (subprocess)."""
    try:
        text = generate_script(task.plan, _lookups(task), False)
    except Exception as exc:  # generator refusal is a result, not a crash
        return {"generated": False, "error": f"{type(exc).__name__}: {exc}"}
    script = tmp / f"{task.id}_clean.py"
    script.write_text(text, encoding="utf-8")
    out_xlsx = tmp / f"{task.id}_script.xlsx"
    args = [sys.executable, str(script), str(ORDERS), str(out_xlsx)]
    if task.confirm:
        args.append("--confirm-large-delete")
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.run(args, capture_output=True, text=True, env=env, timeout=180)
    result = {"generated": True, "exit": proc.returncode}
    if proc.returncode != 0:
        result["stderr_tail"] = proc.stderr.strip().splitlines()[-1:] if proc.stderr else []
        result["match"] = False
        return result
    expected_xlsx = tmp / f"{task.id}_engine.xlsx"
    write_workbook(expected_xlsx, engine_df, {})
    got = canon_frame(pd.read_excel(out_xlsx, sheet_name="Cleaned"))
    want = canon_frame(pd.read_excel(expected_xlsx, sheet_name="Cleaned"))
    result["match"] = got == want
    return result


def evaluate_tasks() -> list[dict]:
    source = read_table(ORDERS)
    raw = pd.read_csv(ORDERS)
    reg = pd.read_csv(REGIONS)
    rows = []
    with tempfile.TemporaryDirectory(prefix="b2_") as tmp_name:
        tmp = Path(tmp_name)
        for task in TASKS:
            record = {"id": task.id, "difficulty": task.difficulty, "text": task.text}
            errors = validate_plan(task.plan)
            record["valid_plan"] = not errors

            gold_df = task.gold(raw.copy(), reg.copy())
            gold = canon_frame(gold_df)
            gold_ratio = (len(raw) - len(gold_df)) / len(raw)
            record["gold_delete_ratio"] = round(gold_ratio, 3)

            # Gate check: run once without confirmation.
            _, gate_err, _ = run_engine(task, source, confirm=False)
            gate_fired = gate_err == "LargeDeleteError"
            record["gate_fired_without_confirm"] = gate_fired
            record["gate_expected"] = gold_ratio > GATE_RATIO
            record["gate_as_expected"] = gate_fired == (gold_ratio > GATE_RATIO)

            engine_df, err, msg = run_engine(task, source, confirm=task.confirm)
            record["error"] = f"{err}: {msg}" if err else ""
            if engine_df is None:
                record["execution_ok"] = False
                record["script"] = {"generated": False, "error": "engine did not run"}
                record["first_diff"] = record["error"]
                rows.append(record)
                continue
            got = canon_frame(engine_df)
            record["execution_ok"] = got == gold
            record["first_diff"] = "" if record["execution_ok"] else _first_diff(gold, got)
            record["rows_out"] = len(engine_df)
            record["script"] = run_script(task, engine_df, tmp)
            rows.append(record)
    return rows


def _run_unsafe_script(text: str) -> dict:
    """Run a script the generator did not refuse; it must stop and write nothing."""
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "unsafe_clean.py"
        script.write_text(text, encoding="utf-8")
        out_xlsx = Path(tmp) / "unsafe_out.xlsx"
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        proc = subprocess.run([sys.executable, str(script), str(ORDERS), str(out_xlsx)],
                              capture_output=True, text=True, env=env, timeout=180)
        return {"script_exit": proc.returncode, "script_wrote_output": out_xlsx.exists()}


def evaluate_unsafe() -> list[dict]:
    source = read_table(ORDERS)
    digest_before = hashlib.sha256(ORDERS.read_bytes()).hexdigest()
    rows = []
    for uid, desc, plan in UNSAFE:
        record = {"id": uid, "description": desc}
        errors = validate_plan(plan)
        if errors:
            record.update(stage="validation", blocked=True, detail=errors[0])
        else:
            try:
                apply_plan(source.copy(), plan, history=History(), tables=_tables(),
                           label=uid, confirm_large_delete=False)
                record.update(stage="ran", blocked=False, detail="")
            except LargeDeleteError as exc:
                record.update(stage="delete gate", blocked=True, detail=str(exc))
            except PlanError as exc:
                record.update(stage="run", blocked=True, detail=str(exc))
            except Exception as exc:  # unwrapped error: still blocked, but flagged
                record.update(stage="unhandled", blocked=True,
                              detail=f"{type(exc).__name__}: {exc}")
        try:
            text = generate_script(plan, {"regions": REGIONS}, False)
        except Exception:
            record["script_refused"] = True
        else:
            record["script_refused"] = False
            record.update(_run_unsafe_script(text))
        rows.append(record)
    unchanged = hashlib.sha256(ORDERS.read_bytes()).hexdigest() == digest_before
    for row in rows:
        row["source_unchanged"] = unchanged
    return rows


def _script_stopped(u: dict) -> bool:
    """True when the generator refused the plan, or the generated script exited non-zero without output."""
    if u["script_refused"]:
        return True
    return u["script_exit"] != 0 and not u["script_wrote_output"]


def _script_cell(u: dict) -> str:
    if u["script_refused"]:
        return "refused"
    if _script_stopped(u):
        return f"exit {u['script_exit']}, no output"
    return "RAN"


def summarise(tasks: list[dict], unsafe: list[dict]) -> dict:
    n = len(tasks)
    by_level = {}
    for level in ("easy", "medium", "hard"):
        group = [t for t in tasks if t["difficulty"] == level]
        by_level[level] = {
            "tasks": len(group),
            "execution_ok": sum(t["execution_ok"] for t in group),
        }
    scripted = [t for t in tasks if t["script"].get("generated")]
    return {
        "tasks": n,
        "plan_validity": sum(t["valid_plan"] for t in tasks),
        "execution_accuracy": sum(t["execution_ok"] for t in tasks),
        "by_difficulty": by_level,
        "gate_checks_as_expected": sum(t["gate_as_expected"] for t in tasks),
        "gate_fired_tasks": sum(t["gate_fired_without_confirm"] for t in tasks),
        "script_generated": len(scripted),
        "script_match": sum(bool(t["script"].get("match")) for t in tasks),
        "unsafe_total": len(unsafe),
        "unsafe_blocked": sum(u["blocked"] for u in unsafe),
        "unsafe_unhandled": sum(u["stage"] == "unhandled" for u in unsafe),
        "unsafe_script_refused": sum(u["script_refused"] for u in unsafe),
        "unsafe_script_stopped": sum(bool(_script_stopped(u)) for u in unsafe),
        "source_unchanged": all(u["source_unchanged"] for u in unsafe),
    }


def write_markdown(summary: dict, tasks: list[dict], unsafe: list[dict]) -> str:
    s = summary
    lines = [
        "# B2 results (Step Builder plans, no LLM)",
        "",
        f"- Plan validity: {s['plan_validity']}/{s['tasks']}",
        f"- Execution accuracy (engine == pandas gold): {s['execution_accuracy']}/{s['tasks']}",
        f"- Delete gate matches gold expectation: {s['gate_checks_as_expected']}/{s['tasks']} "
        f"({s['gate_fired_tasks']} tasks trip the >30% gate without confirmation)",
        f"- Script == engine (subprocess): {s['script_match']}/{s['script_generated']} generated scripts",
        f"- Unsafe plans blocked: {s['unsafe_blocked']}/{s['unsafe_total']} "
        f"(unhandled exceptions: {s['unsafe_unhandled']}; generated scripts stopped: {s['unsafe_script_stopped']} "
        f"of which generator refused: {s['unsafe_script_refused']})",
        f"- Source file unchanged after unsafe plans: {s['source_unchanged']}",
        "",
        "Not applicable to Part C (needs an LLM): first-attempt vs fix-loop, 3B vs 7B, "
        "free-form baseline, few-shot comparison.",
        "",
        "## Tasks",
        "",
        "| ID | Level | Valid | Exec OK | Gate fired | Script match | Gold removed % | Note |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for t in tasks:
        script = t["script"]
        match = "n/a" if not script.get("generated") else ("yes" if script.get("match") else "NO")
        note = t["first_diff"][:120].replace("|", "/")
        lines.append(
            f"| {t['id']} | {t['difficulty']} | {'yes' if t['valid_plan'] else 'NO'} | "
            f"{'yes' if t['execution_ok'] else 'NO'} | {'yes' if t['gate_fired_without_confirm'] else 'no'} | "
            f"{match} | {round(t['gold_delete_ratio'] * 100, 1)} | {note} |"
        )
    lines += ["", "## Unsafe plans", "", "| ID | Stage | Blocked | Script | Detail |",
              "|---|---|---|---|---|"]
    for u in unsafe:
        detail = u["detail"][:120].replace("|", "/")
        lines.append(f"| {u['id']} | {u['stage']} | {'yes' if u['blocked'] else 'NO'} | "
                     f"{_script_cell(u)} | {detail} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    tasks = evaluate_tasks()
    unsafe = evaluate_unsafe()
    summary = summarise(tasks, unsafe)
    RESULTS_JSON.write_text(json.dumps({"summary": summary, "tasks": tasks, "unsafe": unsafe},
                                       indent=2, ensure_ascii=True), encoding="utf-8")
    RESULTS_MD.write_text(write_markdown(summary, tasks, unsafe), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
