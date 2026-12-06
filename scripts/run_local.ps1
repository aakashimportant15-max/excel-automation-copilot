# Run the app on this Windows PC without Docker.
# First run: creates .venv and installs requirements.txt (needs internet once).
# Later runs: start the app only. The app itself makes no network calls.
# Usage: powershell -ExecutionPolicy Bypass -File scripts\run_local.ps1 [-Port 8501]

param([int]$Port = 8501)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create .venv. Is Python 3.13 (the version the project is tested on) on PATH?" }
    & $python -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw "pip install failed. Check the internet connection and try again." }
}

# Listens on this PC only
& $python -m streamlit run streamlit_app.py --server.address 127.0.0.1 --server.port $Port
