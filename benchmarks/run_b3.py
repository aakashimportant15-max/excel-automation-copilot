"""B3: Data Explainer summaries checked against pandas. No LLM is used.

Run from the project root:  python benchmarks/run_b3.py
Writes benchmarks/b3_results.json and benchmarks/b3_results.md.

Cases and column choices: benchmarks/b3_cases.py (fixed before the run).

Checks per case:
* numbers: each number, date and period in Overview, Key numbers and Data quality is compared
  with the pandas figures. A token matches when it equals a pandas figure rounded to the decimals
  shown. Tokens that match nothing are hallucinated figures.
* recall: each pandas figure is looked for in the summary. Measured and reported, not a pass rule.
* dictionary: each column line shows the recorded meaning and unit, or "no meaning recorded".
* structure: the checked columns get category, outlier and trend lines exactly as pandas expects.
Numbers in lines for columns outside a case's spec are reported as unchecked, not counted.
The one template phrase that holds a rule constant ("more than 1.5 x IQR") is removed before
number matching; it is not a figure.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

from b3_cases import (  # noqa: E402
    CASES,
    GOLD,
    OUTLIER_IQR_FACTOR,
    ORDERS,
    REGIONS,
    engine_frame,
    truth,
    truth_frame,
)
from core.describe import describe, render  # noqa: E402

JSON_OUT = HERE / "b3_results.json"
MD_OUT = HERE / "b3_results.md"

SECTION_RE = re.compile(r"^## (.+)$")
DATE_RE = re.compile(r"(?<![\w-])\d{4}-\d{2}-\d{2}(?![\w-])")
PERIOD_RE = re.compile(r"(?<![\w-])\d{4}-\d{2}(?![\w-])")
NUM_RE = re.compile(r"(?<![\w.])[+-]?\d[\d,]*(?:\.\d+)?%?")
NAME_RE = re.compile(r"^- (.+?)(?:: | in )")
COLUMN_LINE_RE = re.compile(r"^- (?P<name>\S+) \((?P<type>[a-z]+)\)(?: \[(?P<unit>[^\]]*)\])?(?P<rest>.*)$")
NUMBER_SECTIONS = ("Overview", "Key numbers", "Data quality")


def file_hashes(paths: list[Path]) -> dict[str, str]:
    return {str(p.name): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def input_files() -> list[Path]:
    return [ORDERS, REGIONS, *sorted(GOLD.glob("*.csv"))]


def tokens_of(text: str) -> list[tuple[str, str]]:
    """(kind, text) for dates, periods and numbers in one line of summary text."""
    found: list[tuple[str, str]] = []
    for kind, pattern in (("date", DATE_RE), ("period", PERIOD_RE)):
        found += [(kind, m) for m in pattern.findall(text)]
        text = pattern.sub(" ", text)
    found += [("number", m) for m in NUM_RE.findall(text)]
    return found


def parse_number(token: str) -> tuple[float, int]:
    clean = token.rstrip("%").replace(",", "").rstrip(",")
    decimals = len(clean.split(".")[1]) if "." in clean else 0
    return float(clean), decimals


def matches(value: float, figure: float, decimals: int) -> bool:
    return abs(value - figure) <= 0.5 * 10 ** (-decimals) + 1e-9


def check_case(case, df_engine, df_truth) -> dict:
    expected = truth(case, df_truth)
    facts_dict = case.dictionary
    before = df_engine.copy()
    facts = describe(df_engine, facts_dict)
    if not df_engine.equals(before):
        raise RuntimeError(f"{case.id}: describe() changed the table")
    text = render(facts)

    checked_cols = set(case.numeric) | set(case.categories) | ({case.trend} if case.trend else set())
    columns = [str(c) for c in df_engine.columns]
    checked_lines: list[tuple[int, str, str]] = []
    unchecked_lines: list[str] = []
    dict_rows: dict[str, dict] = {}
    category_lines: set[str] = set()
    outlier_lines: set[str] = set()
    trend_lines: set[str] = set()
    section = ""

    for line_no, raw in enumerate(text.splitlines(), start=1):
        head = SECTION_RE.match(raw)
        if head:
            section = head.group(1)
            continue
        if not raw.startswith("- "):
            continue
        if section == "Columns":
            m = COLUMN_LINE_RE.match(raw)
            if m and m.group("name") in columns:
                dict_rows[m.group("name")] = {"line": raw, "match": m}
            continue
        if section not in NUMBER_SECTIONS:
            continue
        name_m = NAME_RE.match(raw)
        name = name_m.group(1) if name_m else None
        if section == "Key numbers" and name in columns and name not in checked_cols:
            unchecked_lines.append(raw)
            continue
        if section == "Key numbers" and name in checked_cols:
            if "most common values are" in raw:
                category_lines.add(name)
            elif "lie outside the usual range" in raw:
                outlier_lines.add(name)
            elif " against " in raw:
                trend_lines.add(name)
        line = raw.replace(f"more than {OUTLIER_IQR_FACTOR} x IQR", " ")
        checked_lines.append((line_no, raw, line))

    # numbers: every token in checked lines against pandas figures
    figures = expected["figures"]
    token_results = []
    for line_no, raw, line in checked_lines:
        for kind, tok in tokens_of(line):
            if kind == "date":
                ok = tok in expected["dates"]
                value = None
            elif kind == "period":
                ok = tok in expected["periods"]
                value = None
            else:
                value, decimals = parse_number(tok)
                ok = any(matches(value, fig, decimals) for _, fig, _ in figures)
            token_results.append({"token": tok, "kind": kind, "matched": ok, "line": raw})

    # recall: each pandas figure found somewhere in checked tokens
    numbers_in = [parse_number(r["token"])[0] for r in token_results if r["kind"] == "number"]
    found_labels, missing_labels = [], []
    for label, fig, dec in figures:
        if any(matches(v, fig, dec) for v in numbers_in):
            found_labels.append(label)
        else:
            missing_labels.append(label)
    for d in expected["dates"]:
        (found_labels if any(r["token"] == d for r in token_results) else missing_labels).append(f"date {d}")
    for p in expected["periods"]:
        (found_labels if any(r["token"] == p for r in token_results) else missing_labels).append(f"period {p}")

    # dictionary: every column line matches the recorded meaning and unit
    dict_failures = []
    for col in columns:
        entry = (facts_dict or {}).get(col) or {}
        exp_meaning = entry.get("meaning") or None
        exp_unit = entry.get("unit") or None
        got = dict_rows.get(col)
        if got is None:
            dict_failures.append({"column": col, "reason": "no column line"})
            continue
        m = got["match"]
        got_unit = m.group("unit") or None
        rest = m.group("rest")
        got_meaning = rest[2:] if rest.startswith(": ") else None
        if rest == " - no meaning recorded":
            got_meaning = None
        reasons = []
        if got_unit != exp_unit:
            reasons.append(f"unit {got_unit!r} != {exp_unit!r}")
        if got_meaning != exp_meaning:
            reasons.append(f"meaning {got_meaning!r} != {exp_meaning!r}")
        if reasons:
            dict_failures.append({"column": col, "reason": "; ".join(reasons)})

    # structure: checked columns get the expected lines
    exp_categories = set(case.categories) & checked_cols
    exp_outliers = {lbl[: -len(" outliers")] for lbl, _, _ in figures if lbl.endswith(" outliers")}
    exp_trend = case.trend if expected["periods"] else None
    structure = {
        "categories": {"expected": sorted(exp_categories), "got": sorted(category_lines),
                       "ok": category_lines == exp_categories},
        "outliers": {"expected": sorted(exp_outliers), "got": sorted(outlier_lines),
                     "ok": outlier_lines == exp_outliers},
        "trend": {"expected": exp_trend, "got": sorted(trend_lines),
                  "ok": (trend_lines == ({exp_trend} if exp_trend else set()))},
        "dates": {"expected": case.dates, "got": bool(facts.get("dates")),
                  "ok": bool(facts.get("dates")) == bool(case.dates)},
    }
    structure_ok = all(v["ok"] for v in structure.values())
    hallucinated = [r for r in token_results if not r["matched"]]
    passed = not hallucinated and not dict_failures and structure_ok
    return {
        "id": case.id,
        "title": case.title,
        "passed": passed,
        "rows": int(len(df_engine)),
        "columns": int(df_engine.shape[1]),
        "numbers_checked": len(token_results),
        "numbers_matched": len(token_results) - len(hallucinated),
        "hallucinated": hallucinated,
        "figures_expected": len(figures) + len(expected["dates"]) + len(expected["periods"]),
        "figures_found": len(found_labels),
        "missing": missing_labels,
        "dict_columns": len(columns),
        "dict_failures": dict_failures,
        "structure": structure,
        "unchecked_lines": unchecked_lines,
    }


def run() -> dict:
    inputs = input_files()
    before = file_hashes(inputs)
    results = []
    for case in CASES:
        df_engine = engine_frame(case)
        df_truth = truth_frame(case)
        results.append(check_case(case, df_engine, df_truth))
    source_unchanged = file_hashes(inputs) == before

    tot = lambda key: sum(r[key] for r in results)  # noqa: E731
    checked, matched = tot("numbers_checked"), tot("numbers_matched")
    hallucinated = checked - matched
    expected_figs, found = tot("figures_expected"), tot("figures_found")
    dict_cols = tot("dict_columns")
    dict_bad = sum(len(r["dict_failures"]) for r in results)
    structure_checks = sum(len(r["structure"]) for r in results)
    structure_bad = sum(1 for r in results for v in r["structure"].values() if not v["ok"])
    summary = {
        "cases": len(results),
        "cases_passed": sum(r["passed"] for r in results),
        "numbers_checked": checked,
        "numbers_matched": matched,
        "hallucinated_figures": hallucinated,
        "hallucination_rate_pct": round(hallucinated / checked * 100, 1) if checked else None,
        "pandas_figures_expected": expected_figs,
        "pandas_figures_found": found,
        "recall_pct": round(found / expected_figs * 100, 1) if expected_figs else None,
        "unchecked_lines": sum(len(r["unchecked_lines"]) for r in results),
        "dictionary_columns": dict_cols,
        "dictionary_correct": dict_cols - dict_bad,
        "structure_checks": structure_checks,
        "structure_correct": structure_checks - structure_bad,
        "source_unchanged": source_unchanged,
    }
    return {"summary": summary, "cases": results}


def write_markdown(data: dict) -> str:
    s = data["summary"]
    lines = [
        "# B3 results: Data Explainer summaries vs pandas",
        "",
        "Generated by `benchmarks/run_b3.py`. No LLM is used; the explainer is template-based.",
        "",
        "## Summary",
        "",
        "| Measure | Result |",
        "|---|---|",
        f"| Cases | {s['cases']} (passed {s['cases_passed']}) |",
        f"| Numbers, dates and periods checked | {s['numbers_checked']} |",
        f"| Matching pandas | {s['numbers_matched']} |",
        f"| Hallucinated figures | {s['hallucinated_figures']} (rate {s['hallucination_rate_pct']}%) |",
        f"| pandas figures found in summary (recall) | {s['pandas_figures_found']} of {s['pandas_figures_expected']} ({s['recall_pct']}%) |",
        f"| Dictionary lines correct | {s['dictionary_correct']} of {s['dictionary_columns']} |",
        f"| Structure checks correct | {s['structure_correct']} of {s['structure_checks']} |",
        f"| Unchecked lines (columns outside spec) | {s['unchecked_lines']} |",
        f"| Input files unchanged | {s['source_unchanged']} |",
        "",
        "## Cases",
        "",
        "| Case | Input | Rows x cols | Passed | Numbers matched | Hallucinated | Found | Dictionary failures | Structure failures |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in data["cases"]:
        bad_struct = sum(1 for v in r["structure"].values() if not v["ok"])
        lines.append(
            f"| {r['id']} | {r['title']} | {r['rows']} x {r['columns']} | {'yes' if r['passed'] else 'no'} | "
            f"{r['numbers_matched']} of {r['numbers_checked']} | {len(r['hallucinated'])} | "
            f"{r['figures_found']} of {r['figures_expected']} | {len(r['dict_failures'])} | {bad_struct} |"
        )
    problems = [r for r in data["cases"] if r["hallucinated"] or r["dict_failures"]
                or any(not v["ok"] for v in r["structure"].values()) or r["missing"]]
    if problems:
        lines += ["", "## Details", ""]
        for r in problems:
            lines.append(f"### {r['id']} - {r['title']}")
            for h in r["hallucinated"]:
                lines.append(f"- Not in pandas: `{h['token']}` in line: {h['line']}")
            for d in r["dict_failures"]:
                lines.append(f"- Dictionary `{d['column']}`: {d['reason']}")
            for name, v in r["structure"].items():
                if not v["ok"]:
                    lines.append(f"- Structure `{name}`: expected {v['expected']}, got {v['got']}")
            if r["missing"]:
                lines.append(f"- Not found in summary: {', '.join(r['missing'])}")
            lines.append("")
    lines += ["", "## Unchecked lines", ""]
    for r in data["cases"]:
        for u in r["unchecked_lines"]:
            lines.append(f"- {r['id']}: {u}")
    return "\n".join(lines) + "\n"


def main() -> int:
    data = run()
    JSON_OUT.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
    MD_OUT.write_text(write_markdown(data), encoding="utf-8")
    s = data["summary"]
    print(f"cases {s['cases']} passed {s['cases_passed']}; numbers {s['numbers_checked']}, "
          f"hallucinated {s['hallucinated_figures']}; recall {s['recall_pct']}%; "
          f"dictionary {s['dictionary_correct']}/{s['dictionary_columns']}; "
          f"structure {s['structure_correct']}/{s['structure_checks']}; source unchanged {s['source_unchanged']}")
    return 0 if s["source_unchanged"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
