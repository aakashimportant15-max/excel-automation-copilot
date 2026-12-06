"""Offline checks: source scan, blocked-network pipeline, generated script run with no network."""

import os
import socket
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from scripts.verify_offline import (
    ROOT,
    ScanResult,
    network_blocked,
    run_pipeline,
    scan_source,
    scan_sources,
)


def _scan(source: str) -> ScanResult:
    result = ScanResult()
    scan_source(source, "sample.py", result)
    return result


@pytest.mark.parametrize("source", [
    "import requests",
    "import socket",
    "from urllib import request",
    "import urllib.request",
    "import ollama",
    "import rapidfuzz",
    "import xlwings",
    "import watchdog.observers",
    "import subprocess",
    "import importlib",
    "eval('1+1')",
    "exec('x = 1')",
    "__import__('os')",
    "import os\nos.system('dir')",
    "import os\nos.popen('dir')",
    "import os\nos.spawnv(0, 'x', [])",
])
def test_scanner_flags_forbidden_imports_and_calls(source):
    assert _scan(source).violations, source


def test_scanner_allows_stdlib_allowed_third_party_and_local_imports():
    source = (
        "import json\n"
        "from pathlib import Path\n"
        "import pandas as pd\n"
        "import numpy\n"
        "import openpyxl\n"
        "import yaml\n"
        "from core.io import read_table\n"
        "from . import sibling\n"
    )
    result = _scan(source)
    assert result.violations == []
    assert result.third_party == {"pandas", "numpy", "openpyxl", "yaml"}


def test_scanner_flags_unlisted_third_party_import():
    result = _scan("import somelib\n")
    assert len(result.violations) == 1
    assert "somelib" in result.violations[0]


def test_project_sources_have_no_forbidden_imports_or_calls():
    scan = scan_sources(ROOT)
    assert scan.files, "scan must find project files"
    assert scan.violations == []
    assert "streamlit_app.py" in scan.files


def test_network_block_refuses_sockets_and_lookups_then_restores():
    real_socket = socket.socket
    with network_blocked():
        with pytest.raises(OSError):
            socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        with pytest.raises(OSError):
            socket.create_connection(("localhost", 9))
        with pytest.raises(OSError):
            socket.getaddrinfo("localhost", 80)
    assert socket.socket is real_socket


def test_pipeline_runs_with_network_blocked(tmp_path):
    stages = run_pipeline(tmp_path)
    assert stages[0] == "read"
    assert stages[-1] == "source_unchanged"
    assert "workflow_save_rerun" in stages


def test_generated_script_runs_with_network_blocked(tmp_path):
    from core.script_gen import generate_script

    plan = [{"op": "filter_rows", "column": "city", "operator": "!=", "value": "Nowhere"}]
    script = tmp_path / "clean.py"
    script.write_text(generate_script(plan, auto_clean_first=True), encoding="utf-8")
    source = tmp_path / "input.csv"
    original = "Order ID,City\n1001,Pune\n1002,Delhi\n1003,Mumbai\n1004,Chennai\n1004,Chennai\n"
    source.write_text(original, encoding="utf-8")
    output = tmp_path / "out.xlsx"

    runner = (
        "import runpy, sys\n"
        f"sys.path.insert(0, {str(ROOT)!r})\n"
        "from scripts.verify_offline import network_blocked\n"
        "sys.argv = [sys.argv[1], sys.argv[2], sys.argv[3]]\n"
        "with network_blocked():\n"
        "    runpy.run_path(sys.argv[0], run_name='__main__')\n"
    )
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    done = subprocess.run(
        [sys.executable, "-c", runner, str(script), str(source), str(output)],
        capture_output=True, text=True, env=env, cwd=str(ROOT), timeout=120,
    )
    assert done.returncode == 0, done.stderr
    assert output.exists()
    assert len(pd.read_excel(output)) == 4  # one duplicate removed (1 of 5 rows, under the limit)
    assert source.read_text(encoding="utf-8") == original  # input untouched
