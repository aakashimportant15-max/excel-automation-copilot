"""Offline proof for the Excel Automation Copilot.

Two checks, both run from the project root:

1. Source scan: parse every .py file in core/, app/ and streamlit_app.py with ast.
   Fails on network or process modules, on eval/exec/compile/__import__, on os.system-style
   calls, and on any third-party import outside the allow-list.
2. Blocked-network pipeline: socket creation and name lookup are patched to raise, then a
   full run (read, Auto Clean, plan, preview, apply, explain, describe, script text, export,
   workflow save and rerun) is executed on a temporary folder.

Usage:  python scripts/verify_offline.py      (exit code 0 = pass, 1 = fail)

Only counts, module names and stage names are printed. No cell values.
"""

from __future__ import annotations

import ast
import contextlib
import hashlib
import socket
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCAN_TARGETS = ("core", "app", "streamlit_app.py")

LOCAL_PACKAGES = {"core", "app"}
ALLOWED_THIRD_PARTY = {"pandas", "numpy", "openpyxl", "yaml", "streamlit"}

FORBIDDEN_MODULES = {
    "socket", "ssl", "socketserver", "http", "urllib", "urllib3", "requests", "httpx", "aiohttp",
    "ftplib", "smtplib", "poplib", "imaplib", "telnetlib", "xmlrpc", "webbrowser", "wsgiref",
    "subprocess", "multiprocessing", "ctypes", "importlib", "pty",
}
FORBIDDEN_NAME_CALLS = {"eval", "exec", "compile", "__import__"}
FORBIDDEN_OS_CALLS = {"system", "popen", "fork", "kill"}
FORBIDDEN_OS_PREFIXES = ("spawn", "exec")


@dataclass
class ScanResult:
    files: list[str] = field(default_factory=list)
    third_party: set[str] = field(default_factory=set)
    violations: list[str] = field(default_factory=list)


def _top(module: str) -> str:
    return module.split(".")[0]


def scan_source(source: str, label: str, result: ScanResult) -> None:
    """Adds findings for one file to result. Works on source text, so tests can feed samples."""
    tree = ast.parse(source, filename=label)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:  # relative import: stays inside the project
                continue
            modules = [node.module or ""]
        elif isinstance(node, ast.Call):
            _check_call(node, label, result)
            continue
        else:
            continue
        for module in modules:
            top = _top(module)
            if top in FORBIDDEN_MODULES:
                result.violations.append(f"{label}:{node.lineno} imports '{module}' (forbidden)")
            elif top in LOCAL_PACKAGES or top in sys.stdlib_module_names:
                continue
            elif top in ALLOWED_THIRD_PARTY:
                result.third_party.add(top)
            else:
                result.violations.append(f"{label}:{node.lineno} imports '{module}' (not allowed)")


def _check_call(node: ast.Call, label: str, result: ScanResult) -> None:
    func = node.func
    if isinstance(func, ast.Name) and func.id in FORBIDDEN_NAME_CALLS:
        result.violations.append(f"{label}:{node.lineno} calls '{func.id}()' (forbidden)")
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id == "os":
        name = func.attr
        if name in FORBIDDEN_OS_CALLS or name.startswith(FORBIDDEN_OS_PREFIXES):
            result.violations.append(f"{label}:{node.lineno} calls 'os.{name}' (forbidden)")


def scan_sources(root: Path = ROOT) -> ScanResult:
    result = ScanResult()
    for target in SCAN_TARGETS:
        path = root / target
        files = [path] if path.is_file() else sorted(path.rglob("*.py"))
        for file in files:
            rel = file.relative_to(root).as_posix()
            result.files.append(rel)
            scan_source(file.read_text(encoding="utf-8"), rel, result)
    return result


@contextlib.contextmanager
def network_blocked():
    """Makes any socket creation or name lookup raise OSError until the block is removed."""
    real = (socket.socket, socket.getaddrinfo, socket.create_connection)

    def refuse(*_args, **_kwargs):
        raise OSError("network is blocked during the offline check")

    class BlockedSocket:
        def __init__(self, *args, **kwargs):
            refuse()

    socket.socket = BlockedSocket
    socket.getaddrinfo = refuse
    socket.create_connection = refuse
    try:
        yield
    finally:
        socket.socket, socket.getaddrinfo, socket.create_connection = real


SAMPLE_CSV = (
    "  Order ID ,Customer Name,Order Date,City,Qty,Amount\n"
    "1001,  asha rao ,2025-01-03,Pune,2,\"\u20b91,20,000\"\n"
    "1002,Ravi  Kumar,2025-01-04,Delhi,NA,\"\u20b9500\"\n"
    "1002,Ravi  Kumar,2025-01-04,Delhi,NA,\"\u20b9500\"\n"
    "1003,Meera,2025-01-05,mumbai,5,\"\u20b92,000\"\n"
    ",,,,,\n"
)


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_pipeline(workdir: Path) -> list[str]:
    """Runs the whole core flow with the network blocked. Returns the stage names that passed."""
    from core.autoclean import auto_clean
    from core.describe import describe, render
    from core.engine import apply_plan, preview, validate_plan
    from core.explain import explain_plan
    from core.history import History
    from core.intent import SUMMARY, classify
    from core.io import output_path, read_table, write_workbook
    from core.script_gen import generate_script
    from core.workflows import list_workflows, load_workflow, rerun, save_workflow

    stages: list[str] = []
    source = workdir / "sample.csv"
    source.write_bytes(SAMPLE_CSV.encode("utf-8"))
    before = _digest(source)

    with network_blocked():
        raw = read_table(source.read_bytes(), filename=source.name)
        stages.append("read")
        cleaned, report = auto_clean(raw, mode="standard")
        stages.append("auto_clean")
        plan = [{"op": "filter_rows", "column": "city", "operator": "!=", "value": "Nowhere"}]
        assert validate_plan(plan) == [], "plan must validate"
        stages.append("validate")
        result = preview(cleaned, plan)
        assert result.ok, "preview must succeed"
        stages.append("preview")
        history = History()
        applied, _ = apply_plan(cleaned, plan, history=history, label="offline check")
        stages.append("apply")
        assert history.undo() is not None, "undo must restore the previous state"
        stages.append("undo")
        assert explain_plan(plan), "explanation must not be empty"
        facts = describe(applied, None, report)
        assert render(facts), "summary must render"
        assert classify("summary of this data") == SUMMARY
        stages.append("explain_describe")
        script = generate_script(plan, auto_clean_first=True)
        compile(script, "<generated script>", "exec")  # syntax only: the script is not run here
        stages.append("script_text")
        out = output_path(workdir, source.name)
        write_workbook(out, applied, {"Report": report.to_frame()})
        assert out.exists()
        stages.append("export")
        base = workdir / "workflows"
        saved = save_workflow("offline check", plan, cleaned, base_dir=base, auto_clean=True)
        summaries, broken = list_workflows(base)
        assert not broken and len(summaries) == 1
        loaded = load_workflow(saved.slug, base_dir=base)
        rerun_df, _ = rerun(loaded, cleaned, history=History())
        assert len(rerun_df) <= len(cleaned)
        stages.append("workflow_save_rerun")

    assert _digest(source) == before, "source file must not change"
    stages.append("source_unchanged")
    return stages


def main() -> int:
    scan = scan_sources()
    print(f"Files scanned: {len(scan.files)} ({', '.join(SCAN_TARGETS)})")
    print(f"Third-party imports seen: {', '.join(sorted(scan.third_party)) or 'none'}")
    print(f"Forbidden imports or calls: {len(scan.violations)}")
    for line in scan.violations:
        print(f"  {line}")

    ok = not scan.violations
    try:
        with tempfile.TemporaryDirectory(prefix="offline_check_") as tmp:
            stages = run_pipeline(Path(tmp))
        print(f"Blocked-network pipeline: OK ({' > '.join(stages)})")
    except Exception as exc:  # report and fail; do not print cell values
        print(f"Blocked-network pipeline: FAILED ({type(exc).__name__}: {exc})")
        ok = False

    print("RESULT: PASS" if ok else "RESULT: FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
