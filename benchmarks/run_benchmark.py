"""B1 benchmark: Auto Clean on the 10 synthetic messy files.

Run from the project root:  python benchmarks/run_benchmark.py

For every case it reads the messy input with core.io.read_table, runs
auto_clean in safe mode (applied) and standard mode (suggestions only), then
compares the result with the hand-derived gold CSV and the injected-issue list.
Input files are only read. Writes benchmarks/results.json and benchmarks/results.md.
"""
from __future__ import annotations

import difflib
import json
import math
import re
import sys
import time
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.autoclean import auto_clean  # noqa: E402
from core.io import read_table  # noqa: E402
from core.text_utils import to_snake  # noqa: E402

DATA = ROOT / "benchmarks" / "autoclean_files"
RESULTS_JSON = ROOT / "benchmarks" / "results.json"
RESULTS_MD = ROOT / "benchmarks" / "results.md"

# Injected issue type -> risky-step code that should surface it in standard mode.
SUGGEST_CODE = {
    "near_duplicate": "R6",
    "ambiguous_dates": "R4",
    "fuzzy_category": "R3",
    "outlier": "R2",
    "mostly_empty_column": "R5",
}
# Fix issues that are checked at row level (whole file must match gold row-for-row).
ROW_TYPES = {"duplicate_rows", "duplicate_after_normalisation", "blank_rows", "title_rows"}


def canon(value) -> str:
    """Canonical text form, so raw, output and gold can be compared directly."""
    if value is None or value is pd.NaT or value is pd.NA:
        return ""
    if isinstance(value, (bool, np.bool_)):
        return "True" if value else "False"
    if isinstance(value, (datetime, date, pd.Timestamp)):
        return pd.Timestamp(value).strftime("%Y-%m-%d")
    if isinstance(value, (float, np.floating)):
        if math.isnan(value):
            return ""
        if float(value).is_integer():
            return str(int(value))
        return repr(float(value))
    if isinstance(value, (int, np.integer)):
        return str(int(value))
    return str(value)


def alnum(text: str) -> str:
    return re.sub(r"[^0-9a-z]", "", text.lower())


def view(df: pd.DataFrame, colmap: dict, cols: list) -> list[dict]:
    """Rows as dicts of canonical text; columns missing from colmap become None."""
    n = len(df)
    data = {c: (df[colmap[c]].tolist() if c in colmap else [None] * n) for c in cols}
    return [{c: canon(data[c][i]) for c in cols} for i in range(n)]


def align(a_keys: list, b_keys: list):
    """Pair rows of a with rows of b by content. Returns (pairs, unmatched_a, unmatched_b)."""
    sm = difflib.SequenceMatcher(None, a_keys, b_keys, autojunk=False)
    pairs, ua, ub = [], [], []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            pairs += list(zip(range(i1, i2), range(j1, j2)))
        elif tag == "replace":
            n = min(i2 - i1, j2 - j1)
            pairs += [(i1 + k, j1 + k) for k in range(n)]
            ua += list(range(i1 + n, i2))
            ub += list(range(j1 + n, j2))
        elif tag == "delete":
            ua += list(range(i1, i2))
        elif tag == "insert":
            ub += list(range(j1, j2))
    return pairs, ua, ub


def map_columns(raw: pd.DataFrame, gold_cols: list) -> dict:
    """Gold column name -> raw column name, using the same snake_case rule as the engine."""
    snake = {}
    for c in raw.columns:
        snake.setdefault(to_snake(c), c)
    return {g: snake[g] for g in gold_cols if g in snake}


def same_frame(a: pd.DataFrame, b: pd.DataFrame):
    """(identical, number of differing cells) using canonical text."""
    if list(a.columns) != list(b.columns) or a.shape != b.shape:
        return False, -1
    va = a.astype(object).values.tolist()
    vb = b.astype(object).values.tolist()
    diffs = sum(canon(x) != canon(y) for ra, rb in zip(va, vb) for x, y in zip(ra, rb))
    return diffs == 0, diffs


def type_ok(series: pd.Series, expected: str) -> bool:
    if expected == "boolean":  # pandas counts bool as numeric, so check it first
        return pd.api.types.is_bool_dtype(series) or bool(series.dropna().map(lambda v: isinstance(v, (bool, np.bool_))).all())
    if expected == "numeric":
        return pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series)
    if expected == "date":
        return pd.api.types.is_datetime64_any_dtype(series)
    return not pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_datetime64_any_dtype(series)


def grade(fixed: int, change: int) -> tuple[str, str]:
    if change == 0:
        return "n/a", "no cell needed changing"
    if fixed == change:
        return "pass", f"{fixed}/{change} changed cells correct"
    if fixed > 0:
        return "partial", f"{fixed}/{change} changed cells correct"
    return "fail", f"0/{change} changed cells correct"


def check_issue(issue: dict, ctx: dict) -> dict:
    typ, expect = issue["type"], issue["expect"]
    cols = [c.strip() for c in issue["column"].split(",")] if issue.get("column") else []
    snake = [to_snake(c) for c in cols]
    stats, out_cols = ctx["stats"], ctx["out_columns"]

    if expect == "fix":
        if typ == "blank_column":
            if not cols:
                ok = not ctx["extra_columns"]
                return _res(issue, ok, "blank column removed" if ok else f"extra columns left: {ctx['extra_columns']}")
            ok = not any(c in out_cols for c in snake)
            return _res(issue, ok, "blank column removed" if ok else "blank column still present")
        if typ == "duplicate_header":
            ok = all(c in out_cols for c in snake)
            return _res(issue, ok, "duplicate headers renamed" if ok else "renamed header missing")
        if typ in ROW_TYPES:
            ok = ctx["rows_exact"]
            return _res(issue, ok, "row set matches gold" if ok else
                        f"rows out {ctx['rows_out']} vs gold {ctx['rows_expected']}, missing {ctx['rows_missing']}, extra {ctx['rows_extra']}")
        if not cols:  # e.g. placeholders spread over several columns
            status, detail = grade(ctx["fixed_cells"], ctx["change_cells"])
            return _rawres(issue, status, detail)
        change = sum(stats[c]["change"] for c in snake if c in stats)
        fixed = sum(stats[c]["fixed"] for c in snake if c in stats)
        status, detail = grade(fixed, change)
        return _rawres(issue, status, detail)

    if expect == "keep":
        missing = [c for c in snake if c not in out_cols]
        false = sum(stats[c]["false"] for c in snake if c in stats)
        ok = not missing and false == 0
        detail = "unchanged" if ok else (f"missing {missing}" if missing else f"{false} cells changed")
        return _res(issue, ok, detail)

    # suggest: must be surfaced in standard mode, and the values must stay as they are
    code = SUGGEST_CODE.get(typ, "?")
    hits = [s for s in ctx["suggestions"] if s["code"] == code and (not snake or s["column"] in snake)]
    false = sum(stats[c]["false"] for c in snake if c in stats)
    missing = [c for c in snake if c not in out_cols]
    ok = bool(hits) and false == 0 and not missing
    if not hits:
        detail = f"no {code} suggestion"
    elif missing or false:
        detail = f"suggested, but values changed or column missing ({false} cells)"
    else:
        detail = f"{code} suggested, values kept"
    return _res(issue, ok, detail)


def _res(issue, ok, detail):
    return {"type": issue["type"], "column": issue.get("column"), "expect": issue["expect"],
            "status": "pass" if ok else "fail", "detail": detail}


def _rawres(issue, status, detail):
    return {"type": issue["type"], "column": issue.get("column"), "expect": issue["expect"],
            "status": status, "detail": detail}


def run_case(json_path: Path) -> dict:
    meta = json.loads(json_path.read_text(encoding="utf-8"))
    name = meta["name"]
    raw = read_table(DATA / Path(meta["input"]).name)
    gold = pd.read_csv(DATA / "gold" / Path(meta["gold"]).name, dtype=str, keep_default_na=False)
    gcols = list(gold.columns)

    t0 = time.perf_counter()
    out, _ = auto_clean(raw, mode="safe")
    ms = round((time.perf_counter() - t0) * 1000)
    std_out, std_report = auto_clean(raw, mode="standard")
    suggestions = [{"code": s.code, "column": to_snake(s.column) if s.column else "", "message": s.message}
                   for s in std_report.suggestions]
    standard_matches_safe, _ = same_frame(std_out, out)
    out2, _ = auto_clean(out, mode="safe")
    idempotent, idem_diffs = same_frame(out, out2)

    rmap = map_columns(raw, gcols)
    omap = {c: c for c in gcols if c in out.columns}
    common = [c for c in gcols if c in rmap and c in omap]
    R = view(raw, rmap, gcols)
    O = view(out, omap, gcols)
    G = view(gold, {c: c for c in gcols}, gcols)

    key = lambda rows: [tuple(alnum(r[c]) for c in common) for r in rows]  # noqa: E731
    gk = key(G)
    raw_pairs, _, _ = align(key(R), gk)
    out_pairs, _, _ = align(key(O), gk)
    g2r = {j: i for i, j in raw_pairs}
    g2o = {j: k for k, j in out_pairs}

    stats = {c: {"change": 0, "fixed": 0, "wrong": 0, "untouched": 0, "unchanged": 0, "false": 0}
             for c in gcols}
    examples = []
    for j in range(len(G)):
        if j not in g2r:
            continue
        i = g2r[j]
        for c in gcols:
            if c not in omap or c not in rmap:
                continue
            gv, rv = G[j][c], R[i][c]
            ov = O[g2o[j]][c] if j in g2o else None
            st = stats[c]
            if rv == gv:
                st["unchanged"] += 1
                if j in g2o and ov != gv:
                    st["false"] += 1
                    examples.append({"kind": "false_change", "column": c, "raw": rv, "out": ov, "gold": gv})
            elif j in g2o:
                st["change"] += 1
                if ov == gv:
                    st["fixed"] += 1
                elif ov == rv:
                    st["untouched"] += 1
                    examples.append({"kind": "missed_fix", "column": c, "raw": rv, "out": ov, "gold": gv})
                else:
                    st["wrong"] += 1
                    examples.append({"kind": "wrong_fix", "column": c, "raw": rv, "out": ov, "gold": gv})

    tot = {k: sum(s[k] for s in stats.values()) for k in ("change", "fixed", "wrong", "untouched", "unchanged", "false")}
    protected = {to_snake(c.strip()) for i in meta["issues"] if i["expect"] == "keep" and i.get("column")
                 for c in i["column"].split(",")}
    protected_false = sum(stats[c]["false"] for c in protected if c in stats)

    rows_missing = sum(1 for j in range(len(G)) if j not in g2o)
    rows_extra = len(O) - len(out_pairs)
    rows_exact = rows_missing == 0 and rows_extra == 0 and len(O) == len(G)
    missing_cols = [c for c in gcols if c not in out.columns]
    extra_cols = [c for c in out.columns if c not in gcols]
    columns_exact = list(out.columns) == gcols

    ctx = {"stats": stats, "out_columns": list(out.columns), "extra_columns": extra_cols,
           "rows_exact": rows_exact, "rows_out": len(O), "rows_expected": len(G),
           "rows_missing": rows_missing, "rows_extra": rows_extra,
           "change_cells": tot["change"], "fixed_cells": tot["fixed"], "suggestions": suggestions}
    issues = [check_issue(i, ctx) for i in meta["issues"]]

    type_checks = {c: {"expected": t, "ok": type_ok(out[c], t)}
                   for c, t in meta.get("expected_types", {}).items() if c in out.columns}
    types_ok = all(v["ok"] for v in type_checks.values()) and len(type_checks) == len(meta.get("expected_types", {}))

    exact = (tot["fixed"] == tot["change"] and tot["false"] == 0 and tot["wrong"] == 0
             and tot["untouched"] == 0 and rows_exact and columns_exact and not missing_cols and not extra_cols)

    return {
        "name": name, "description": meta.get("description", ""),
        "rows_in": len(raw), "rows_expected": len(G), "rows_out": len(O),
        "rows_missing": rows_missing, "rows_extra": rows_extra, "rows_exact": rows_exact,
        "columns_exact": columns_exact, "missing_columns": missing_cols, "extra_columns": extra_cols,
        "change_cells": tot["change"], "fixed_cells": tot["fixed"], "wrong_cells": tot["wrong"],
        "untouched_cells": tot["untouched"], "unchanged_cells": tot["unchanged"],
        "false_changes": tot["false"], "protected_false_changes": protected_false,
        "per_column": stats, "examples": examples[:8],
        "suggestions": suggestions, "standard_matches_safe": standard_matches_safe,
        "idempotent": idempotent, "idempotent_diff_cells": idem_diffs,
        "types_ok": types_ok, "type_checks": type_checks,
        "exact": exact, "issues": issues, "ms": ms,
    }


def summarise(files: list[dict]) -> dict:
    issues = [i for f in files for i in f["issues"]]
    fix = [i for i in issues if i["expect"] == "fix"]
    keep = [i for i in issues if i["expect"] == "keep"]
    sug = [i for i in issues if i["expect"] == "suggest"]
    s = lambda k: sum(f[k] for f in files)  # noqa: E731
    return {
        "files": len(files),
        "issues_total": len(issues),
        "fix_issues_pass": sum(i["status"] == "pass" for i in fix), "fix_issues_total": len(fix),
        "cell_recall_pct": round(100 * s("fixed_cells") / max(s("change_cells"), 1), 1),
        "change_cells": s("change_cells"), "fixed_cells": s("fixed_cells"),
        "wrong_cells": s("wrong_cells"), "untouched_cells": s("untouched_cells"),
        "false_change_rate_pct": round(100 * s("false_changes") / max(s("unchanged_cells"), 1), 2),
        "false_changes": s("false_changes"), "unchanged_cells": s("unchanged_cells"),
        "protected_false_changes": s("protected_false_changes"),
        "keep_issues_held": sum(i["status"] == "pass" for i in keep), "keep_issues_total": len(keep),
        "suggest_issues_surfaced": sum(i["status"] == "pass" for i in sug), "suggest_issues_total": len(sug),
        "row_exact_files": sum(f["rows_exact"] for f in files),
        "exact_files": sum(f["exact"] for f in files),
        "idempotent_files": sum(f["idempotent"] for f in files),
        "types_ok_files": sum(f["types_ok"] for f in files),
        "standard_matches_safe_files": sum(f["standard_matches_safe"] for f in files),
        "rows_missing": s("rows_missing"), "rows_extra": s("rows_extra"),
        "engine_ms_total": s("ms"),
    }


def render_md(summary: dict, files: list[dict]) -> str:
    L = []
    a = L.append
    a("# B1 benchmark results: Auto Clean on 10 messy files")
    a("")
    a("<!-- Generated by benchmarks/run_benchmark.py. Do not edit by hand. -->")
    a("")
    a("## Headline")
    a("")
    a("| Metric | Result | Target / note |")
    a("|---|---|---|")
    a(f"| FALSE CHANGE RATE (cells that should stay, but changed) | {summary['false_changes']} of {summary['unchanged_cells']} ({summary['false_change_rate_pct']}%) | lower is better |")
    a(f"| Changes to protected columns (ID / code / email / keep-issues) | {summary['protected_false_changes']} | must be 0 |")
    a(f"| Cell recall of injected fixes | {summary['fixed_cells']} of {summary['change_cells']} ({summary['cell_recall_pct']}%) | |")
    a(f"| Fix issues passed | {summary['fix_issues_pass']} of {summary['fix_issues_total']} | |")
    a(f"| Keep rules held (IDs, dates, mixed %, etc.) | {summary['keep_issues_held']} of {summary['keep_issues_total']} | must be all |")
    a(f"| Suggest-only issues surfaced (R2-R6), values untouched | {summary['suggest_issues_surfaced']} of {summary['suggest_issues_total']} | |")
    a(f"| Files with exact row and column match | {summary['row_exact_files']} of {summary['files']} rows, {summary['exact_files']} of {summary['files']} fully exact | |")
    a(f"| Idempotent (2nd run changes nothing) | {summary['idempotent_files']} of {summary['files']} | must be all |")
    a(f"| Standard mode leaves data same as safe mode | {summary['standard_matches_safe_files']} of {summary['files']} | must be all |")
    a(f"| Column type checks | {summary['types_ok_files']} of {summary['files']} | |")
    a(f"| Engine time, all files | {summary['engine_ms_total']} ms | |")
    a("")
    a("Metric definitions: cell recall counts raw cells that differ from gold and match gold after cleaning. "
      "FALSE CHANGE RATE counts raw cells that equal gold but were changed, divided by all such cells. "
      "Rows are matched by content, so row order does not matter. Ambiguous dates are not guessed: they must stay as in the input.")
    a("")
    a("## Per file")
    a("")
    a("| File | Rows in / expected / out | Cell recall | False changes | Issues passed | Idempotent | Exact |")
    a("|---|---|---|---|---|---|---|")
    for f in files:
        fixes = [i for i in f["issues"] if i["expect"] == "fix"]
        passed = sum(i["status"] == "pass" for i in fixes)
        recall = f"{f['fixed_cells']}/{f['change_cells']}"
        a(f"| {f['name']} | {f['rows_in']} / {f['rows_expected']} / {f['rows_out']} | {recall} | {f['false_changes']} | "
          f"{passed}/{len(fixes)} fix | {'yes' if f['idempotent'] else 'no'} | {'yes' if f['exact'] else 'no'} |")
    a("")
    a("## Issue detail")
    a("")
    a("| File | Type | Column | Expect | Status | Detail |")
    a("|---|---|---|---|---|---|")
    for f in files:
        for i in f["issues"]:
            a(f"| {f['name']} | {i['type']} | {i['column'] or '-'} | {i['expect']} | {i['status']} | {i['detail']} |")
    a("")
    a("## Suggestions surfaced (standard mode)")
    a("")
    for f in files:
        if f["suggestions"]:
            for s in f["suggestions"]:
                a(f"- {f['name']}: {s['code']} `{s['column'] or '-'}`: {s['message']}")
    a("")
    a("## Examples of wrong results")
    a("")
    any_ex = False
    for f in files:
        if not f["examples"]:
            continue
        any_ex = True
        a(f"### {f['name']}")
        a("")
        a("| Kind | Column | Raw | Output | Gold |")
        a("|---|---|---|---|---|")
        for e in f["examples"]:
            a(f"| {e['kind']} | {e['column']} | {e['raw']} | {e['out']} | {e['gold']} |")
        a("")
    if not any_ex:
        a("None.")
        a("")
    return "\n".join(L) + "\n"


def main() -> int:
    paths = sorted((DATA / "issues").glob("*.json"))
    files = [run_case(p) for p in paths]
    summary = summarise(files)
    RESULTS_JSON.write_text(json.dumps({"summary": summary, "files": files}, indent=2, ensure_ascii=False),
                            encoding="utf-8")
    RESULTS_MD.write_text(render_md(summary, files), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
