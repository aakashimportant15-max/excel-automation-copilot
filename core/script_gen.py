"""Writes a standalone pandas script for a cleaning plan.

The script repeats the executor's steps (core/engine.run_plan) in plain pandas so the user can read,
run and keep it. It uses the same operation rules, the same Auto Clean recipe, the same row-delete
limit and the same writer as the app. It never runs plan text as code: every value is written
as a Python literal with repr(), and only the fixed templates below produce code.

Limits: a plan that has a static problem (unknown operation or method, bad literal, unknown lookup
table) is refused with ScriptError. Data problems (missing column, non-numeric value) stay as
runtime checks in the script, so it fails the same way the executor does.
"""

from __future__ import annotations

import ast
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.engine import validate_plan
from core.explain import AUTO_CLEAN_FIRST_TEXT, explain_step
from core.ops.expr import ExpressionError, validate_expression
from core.ops.transforms import AGGS, CASES, DTYPES, _OPS


class ScriptError(ValueError):
    """The plan cannot be written as a script."""


@dataclass
class _Build:
    lookups: dict[str, str]
    used: set[str] = field(default_factory=set)  # helper names the script must import


def _name(value: Any, what: str) -> str:
    if not isinstance(value, str):
        raise ScriptError(f"'{what}' must be a column name")
    return value


def _names(value: Any, what: str) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and value and all(isinstance(v, str) for v in value):
        return list(value)
    raise ScriptError(f"'{what}' must be a column name or a non-empty list of names")


def _check_literal(value: Any, where: str) -> None:
    """Only plain values may reach the script; anything else could not be written safely."""
    if value is None or isinstance(value, (bool, str, int)):
        return
    if isinstance(value, float):
        if math.isfinite(value):
            return
        raise ScriptError(f"{where}: numbers must be finite")
    if isinstance(value, list):
        for item in value:
            _check_literal(item, where)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ScriptError(f"{where}: object keys must be text")
            _check_literal(item, where)
        return
    raise ScriptError(f"{where}: values must be plain text, numbers, booleans or lists")


def _need(names: list[str]) -> str:
    return f"need_columns(df, {names!r})"


def _raise(message: str) -> str:
    return f"raise ValueError({message!r})"


def _date_lines(col: str, dayfirst: bool) -> list[str]:
    rest = f"value(s) in {col!r} are not dates; fix them or drop the rows first"
    return [
        f"parsed = pd.to_datetime(df[{col!r}], format='mixed', dayfirst={dayfirst!r}, errors='coerce')",
        f"bad = int((parsed.isna() & df[{col!r}].notna()).sum())",
        "if bad:",
        "    raise ValueError(f'{bad} ' + " + repr(rest) + ")",
        f"df[{col!r}] = parsed",
    ]


def _select(p: dict, b: _Build) -> list[str]:
    cols = _names(p["columns"], "columns")
    return [_need(cols), f"df = df[{cols!r}].copy()"]


def _drop(p: dict, b: _Build) -> list[str]:
    cols = _names(p["columns"], "columns")
    return [_need(cols), f"df = df.drop(columns={cols!r})"]


def _rename(p: dict, b: _Build) -> list[str]:
    mapping = p["mapping"]
    if not isinstance(mapping, dict) or not mapping:
        raise ScriptError("'mapping' must be a non-empty {old: new} object")
    keys = _names(list(mapping), "mapping keys")
    return [
        _need(keys),
        f"mapping = {mapping!r}",
        "new_names = [mapping.get(c, c) for c in df.columns]",
        "if len(set(new_names)) != len(new_names):",
        "    " + _raise("rename would create duplicate column names"),
        "df = df.rename(columns=mapping)",
    ]


def _filter(p: dict, b: _Build) -> list[str]:
    col = _name(p["column"], "column")
    op = p["operator"]
    if not isinstance(op, str) or op not in _OPS:
        raise ScriptError(f"filter op must be one of {', '.join(_OPS)}")
    value = p["value"]
    if op == "contains":
        test = f"df[{col!r}].astype(str).str.contains({str(value)!r}, case=False, regex=False)"
    elif op == "in":
        test = f"df[{col!r}].isin({(value if isinstance(value, list) else [value])!r})"
    else:
        test = f"df[{col!r}] {op} {value!r}"
    return [_need([col]), f"mask = ({test}).fillna(False).astype(bool)", "df = df[mask].copy()"]


def _dedupe(p: dict, b: _Build) -> list[str]:
    keep = p.get("keep", "first")
    if keep not in ("first", "last"):
        raise ScriptError("keep must be 'first' or 'last'")
    if p.get("subset"):
        cols = _names(p["subset"], "subset")
        return [_need(cols), f"df = df.drop_duplicates(subset={cols!r}, keep={keep!r})"]
    return [f"df = df.drop_duplicates(subset=None, keep={keep!r})"]


def _fill(p: dict, b: _Build) -> list[str]:
    col = _name(p["column"], "column")
    method = p["method"]
    if method not in ("value", "mean", "median", "mode"):
        raise ScriptError("method must be value, mean, median or mode")
    head = [_need([col])]
    if method == "value":
        if "value" not in p:
            raise ScriptError("fill_missing with method 'value' needs 'value'")
        return head + [f"df[{col!r}] = df[{col!r}].fillna({p['value']!r})"]
    if method in ("mean", "median"):
        return head + [
            f"if not pd.api.types.is_numeric_dtype(df[{col!r}]):",
            "    " + _raise(f"'{col}' is not numeric; cannot fill with {method}"),
            f"df[{col!r}] = df[{col!r}].fillna(df[{col!r}].{method}())",
        ]
    return head + [
        f"modes = df[{col!r}].mode(dropna=True)",
        "if modes.empty:",
        "    " + _raise(f"'{col}' has no non-blank values to take a mode from"),
        f"df[{col!r}] = df[{col!r}].fillna(modes.iloc[0])",
    ]


def _drop_missing(p: dict, b: _Build) -> list[str]:
    if p.get("columns"):
        cols = _names(p["columns"], "columns")
        return [_need(cols), f"df = df.dropna(subset={cols!r})"]
    return ["df = df.dropna(subset=None)"]


def _standardize(p: dict, b: _Build) -> list[str]:
    cols = _names(p["columns"], "columns")
    case = p.get("case", "trim")
    if not isinstance(case, str) or case not in CASES:
        raise ScriptError(f"case must be one of {', '.join(CASES)}")
    return [
        _need(cols),
        f"for col in {cols!r}:",
        "    if pd.api.types.is_numeric_dtype(df[col]) or pd.api.types.is_datetime64_any_dtype(df[col]):",
        "        continue",
        "    values = df[col].astype('object').where(df[col].notna(), None)",
        f"    df[col] = values.map(lambda v: clean_text(v, {case!r}) if isinstance(v, str) else v)",
    ]


def _flag(value: Any, what: str) -> bool:
    if not isinstance(value, bool):
        raise ScriptError(f"'{what}' must be true or false")
    return value


def _parse_dates(p: dict, b: _Build) -> list[str]:
    col = _name(p["column"], "column")
    return [_need([col])] + _date_lines(col, _flag(p.get("dayfirst", False), "dayfirst"))


def _change_dtype(p: dict, b: _Build) -> list[str]:
    col = _name(p["column"], "column")
    target = p["dtype"]
    if not isinstance(target, str) or target not in DTYPES:
        raise ScriptError(f"dtype must be one of {', '.join(DTYPES)}")
    head = [_need([col])]
    if target == "datetime":
        return head + _date_lines(col, False)
    if target == "text":
        return head + [f"df[{col!r}] = df[{col!r}].map(lambda v: None if pd.isna(v) else str(v))"]
    if target == "bool":
        b.used.add("parse_bool")
        rest = f"value(s) in {col!r} are not yes/no values"
        return head + [
            f"values = df[{col!r}].map(lambda v: None if pd.isna(v) else parse_bool(v))",
            f"bad = int((values.isna() & df[{col!r}].notna()).sum())",
            "if bad:",
            "    raise ValueError(f'{bad} ' + " + repr(rest) + ")",
            f"df[{col!r}] = values.astype('boolean')",
        ]
    b.used.add("parse_number")
    rest = f"value(s) in {col!r} are not numbers"
    lines = head + [
        f"values = df[{col!r}].map(lambda v: v if isinstance(v, (int, float, np.number)) "
        "and not isinstance(v, bool) else parse_number(v))",
        f"bad = int((values.isna() & df[{col!r}].notna()).sum())",
        "if bad:",
        "    raise ValueError(f'{bad} ' + " + repr(rest) + ")",
    ]
    if target == "int":
        return lines + [
            "if values.dropna().mod(1).ne(0).any():",
            "    " + _raise(f"'{col}' has decimals; cannot convert to int"),
            f"df[{col!r}] = values.astype('Int64')",
        ]
    return lines + [f"df[{col!r}] = values.astype('float64')"]


def _sort(p: dict, b: _Build) -> list[str]:
    by = _names(p["by"], "by")
    ascending = _flag(p.get("ascending", True), "ascending")
    return [_need(by), f"df = df.sort_values(by={by!r}, ascending={ascending!r}, kind='mergesort')"]


def _merge(p: dict, b: _Build) -> list[str]:
    right = _name(p["right"], "right")
    if right not in b.lookups:
        raise ScriptError(f"lookup table '{right}' was not provided")
    on = p["on"]
    keys = _names(on, "on")
    how = p.get("how", "left")
    if how not in ("left", "inner"):
        raise ScriptError("how must be 'left' or 'inner'")
    return [
        _need(keys),
        f"right = tables[{right!r}]",
        f"need_columns(right, {keys!r})",
        f"right = right.drop_duplicates(subset={keys!r})",
        f"df = df.merge(right, on={on!r}, how={how!r}, suffixes=('', '_lookup'))",
    ]


def _group(p: dict, b: _Build) -> list[str]:
    by = _names(p["by"], "by")
    agg = p["agg"]
    if not isinstance(agg, dict) or not agg:
        raise ScriptError("'agg' must be a non-empty {column: function} object")
    keys = _names(list(agg), "agg columns")
    for fn in agg.values():
        if not isinstance(fn, str) or fn not in AGGS:
            raise ScriptError(f"aggregation {fn!r} not allowed (use {', '.join(AGGS)})")
    return [
        _need(by),
        _need(keys),
        f"agg = {agg!r}",
        "for col, fn in agg.items():",
        "    if fn in ('sum', 'mean', 'median') and not pd.api.types.is_numeric_dtype(df[col]):",
        "        raise ValueError(f\"'{col}' is not numeric; cannot {fn}\")",
        f"df = df.groupby({by!r}, dropna=False).agg("
        "**{f'{c}_{fn}': (c, fn) for c, fn in agg.items()}).reset_index()",
    ]


def _add(p: dict, b: _Build) -> list[str]:
    name = p["name"]
    if not isinstance(name, str) or not name.strip():
        raise ScriptError("'name' must be a non-empty text")
    expression = p["expression"]
    if not isinstance(expression, str):
        raise ScriptError("expression must be text")
    # Column names are only known at run time, so check the expression's shape with its own names.
    try:
        names = sorted({n.id for n in ast.walk(ast.parse(expression, mode="eval")) if isinstance(n, ast.Name)})
        validate_expression(expression, names)
    except (SyntaxError, ExpressionError) as exc:
        raise ScriptError(str(exc)) from exc
    b.used.add("evaluate")
    return [f"df[{name!r}] = evaluate({expression!r}, df)"]


def _describe(p: dict, b: _Build) -> list[str]:
    return []  # describe_data only reports; the script keeps the data unchanged


def _auto_clean(p: dict, b: _Build) -> list[str]:
    return [
        f"df, report = auto_clean(df, mode={p.get('mode', 'safe')!r}, steps={p.get('steps')!r})",
        "print('\\n'.join(report.lines()))",
    ]


_STEP_WRITERS = {
    "select_columns": _select,
    "drop_columns": _drop,
    "rename_columns": _rename,
    "filter_rows": _filter,
    "drop_duplicates": _dedupe,
    "fill_missing": _fill,
    "drop_missing": _drop_missing,
    "standardize_text": _standardize,
    "parse_dates": _parse_dates,
    "change_dtype": _change_dtype,
    "sort": _sort,
    "merge": _merge,
    "group_summary": _group,
    "add_column": _add,
    "describe_data": _describe,
    "auto_clean": _auto_clean,
}


def _comment(text: str) -> str:
    return "".join(ch if ch.isprintable() else " " for ch in text)


_ROOT_FINDER = '''
def find_project_root():
    """Return the folder that holds core/: EXCEL_COPILOT_ROOT, then this file's folders."""
    candidates = [Path(os.environ["EXCEL_COPILOT_ROOT"])] if os.environ.get("EXCEL_COPILOT_ROOT") else []
    here = Path(__file__).resolve()
    candidates += [here.parent, *here.parents, Path.cwd()]
    for folder in candidates:
        if (folder / "core" / "engine.py").is_file():
            return str(folder.resolve())
    sys.exit("Cannot find the project folder (the one that holds core/). Set EXCEL_COPILOT_ROOT.")
'''

_HELPERS = '''
def need_columns(df, names):
    missing = [c for c in names if c not in df.columns]
    if missing:
        raise ValueError(f"column(s) not found: {', '.join(missing)}")


def clean_text(text, case):
    text = re.sub(r"\\s+", " ", text).strip()
    return {"title": text.title, "upper": text.upper, "lower": text.lower}.get(case, lambda: text)()
'''

_MAIN = '''
def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Re-run the cleaning steps on a file. The input is never changed.")
    parser.add_argument("input", help="file to read (.csv, .xlsx or .xlsm)")
    parser.add_argument("output", help="new .xlsx file to write; an existing file is never overwritten")
    parser.add_argument("--confirm-large-delete", action="store_true",
                        help="write even if the run removes more rows than max_delete_ratio allows")
    args = parser.parse_args(argv)
    source, target = Path(args.input), Path(args.output)
    if target.suffix.lower() != ".xlsx":
        print("The output must be a .xlsx file.", file=sys.stderr)
        return 2
    if target.exists():
        print("The output file already exists. Existing files are never overwritten.", file=sys.stderr)
        return 2
    checks = []
    try:
        table = read_table(str(source))
        tables = {name: read_table(path) for name, path in LOOKUPS.items()}
        if AUTO_CLEAN_FIRST:
            table, report = auto_clean(table)
            print("\\n".join(report.lines()))
            checks.append((report.rows_before, report.rows_after))
        before = len(table)
        table = run_steps(table, tables)
        checks.append((before, len(table)))
        limit = delete_limit()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 1
    for rows_before, rows_after in checks:
        if delete_ratio(rows_before, rows_after) > limit and not args.confirm_large_delete:
            print(delete_warning(rows_before, rows_after, limit), file=sys.stderr)
            print("Run again with --confirm-large-delete to write the file anyway.", file=sys.stderr)
            return 3
    target.parent.mkdir(parents=True, exist_ok=True)
    write_workbook(target, table, {})
    print(f"Wrote {len(table)} rows to {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''


def generate_script(plan: list[dict], lookups: dict[str, Any] | None = None,
                    auto_clean_first: bool = False) -> str:
    """Returns the source of a standalone script for the plan.

    lookups maps the table names used by merge steps to file paths. auto_clean_first runs Auto Clean
    before the plan, as the app does when the Auto Clean switch is on.
    """
    errors = validate_plan(plan)
    if errors:
        raise ScriptError(errors[0])
    lines = []
    for step in plan:
        try:
            lines.append(explain_step(step))
        except ValueError as exc:
            raise ScriptError(str(exc)) from exc
    build = _Build(lookups={str(k): str(v) for k, v in (lookups or {}).items()})
    body: list[str] = []
    for number, (step, text) in enumerate(zip(plan, lines), start=1):
        op = step["op"]
        params = {k: v for k, v in step.items() if k != "op"}
        for key, value in params.items():
            _check_literal(value, f"Step {number} ({op}) '{key}'")
        body.append(f"    # Step {number}: {_comment(text)}")
        for line in _STEP_WRITERS[op](params, build):
            body.append(f"    {line}" if line else "")
        body.append("")
    if body and body[-1] == "":
        body.pop()
    if auto_clean_first:
        body.insert(0, f"    # Runs in main() before these steps. {_comment(AUTO_CLEAN_FIRST_TEXT)}")
        body.insert(1, "")
    text_names = sorted(build.used & {"parse_bool", "parse_number"})

    lines = [
        '"""Cleaning script generated by the Excel Automation Copilot.',
        "",
        "The steps below are the saved plan written in pandas. They use the same rules as the app:",
        "same operations, same Auto Clean recipe, same row-delete limit and same writer.",
        "",
        "Run:  python this_file.py INPUT OUTPUT.xlsx",
        "INPUT (.csv, .xlsx or .xlsm) is never changed. OUTPUT must be a new .xlsx file.",
        "The script finds the project folder (the one that holds core/) itself. If you move this",
        "file, set EXCEL_COPILOT_ROOT to that folder.",
        '"""',
        "",
        "import argparse",
        "import os",
        "import re",
        "import sys",
        "from pathlib import Path",
        "",
    ]
    if "evaluate" in build.used or "parse_number" in build.used:
        lines.append("import numpy as np")
    lines += [
        "import pandas as pd",
        "",
        _ROOT_FINDER,
        "",
        "PROJECT_ROOT = find_project_root()",
        f"LOOKUPS = {build.lookups!r}",
        f"AUTO_CLEAN_FIRST = {auto_clean_first!r}",
        "",
        "sys.path.insert(0, PROJECT_ROOT)",
        "",
        "from core.autoclean import auto_clean",
        "from core.engine import delete_limit",
        "from core.io import read_table, write_workbook",
        "from core.report import delete_ratio, delete_warning",
    ]
    if "evaluate" in build.used:
        lines.append("from core.ops.expr import evaluate")
    if text_names:
        lines.append(f"from core.text_utils import {', '.join(text_names)}")
    lines += [
        _HELPERS,
        "",
        "def run_steps(df, tables):",
        "    df = df.copy()",
        *body,
        "    return df",
        "",
        _MAIN,
    ]
    return "\n".join(lines)
