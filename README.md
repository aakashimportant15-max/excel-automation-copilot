# Excel Automation Copilot

Offline tool for cleaning and transforming Excel and CSV files. No LLM, no network access, no telemetry. Status: the engine (Weeks 1–2), the Streamlit UI (Week 3), and packaging, benchmarks, and the offline proof (Week 4) are complete. Week 5 adds purpose and notes for workflows, a portable script path, TOTAL-row suggestions, a blank-header fix, and the docs. Results are in [docs/BENCHMARK.md](docs/BENCHMARK.md). A real-dataset case study (one public churn file, no gold labels) is in [docs/CASE_STUDY.md](docs/CASE_STUDY.md). The time study has no measurements yet (see [docs/TIME_STUDY.md](docs/TIME_STUDY.md)).

## What works now

- **Read**: CSV and XLSX; UTF-8 (with BOM) then Latin-1 fallback; header row detection; merged Excel cells unmerged; 200,000-row cap. Blank rows and columns are removed by Auto Clean, not on read. Password-protected files are refused with a clear message.
- **Auto Clean**: safe steps S1–S8 run on a copy; risky steps R1–R6 are suggestions only and are never applied. See [docs/AUTOCLEAN.md](docs/AUTOCLEAN.md).
- **Plans**: 16 operations (filter, sort, merge, group summary, date parsing, type change, and more) with validation, preview, apply, and undo. See [docs/OPERATIONS.md](docs/OPERATIONS.md).
- **Explain and script**: plans are explained in plain sentences, and a standalone Python script can be generated for a plan. Script generation uses fixed templates only; plan text is never run as code.
- **Data dictionary**: optional `meaning`, `unit` and `notes` per column; the describe summary reads from it. All numbers come from pandas, never from text generation.
- **Saved workflows**: a cleaning recipe plus custom steps and dictionary, saved as JSON in `workflows/` (ignored by git, because it holds personal data). Workflows cannot use `merge` yet.
- **Safety rules**: see [docs/SAFETY.md](docs/SAFETY.md). Row deletes above 30% need confirmation (`max_delete_ratio`).

## Setup

Python 3.13 (the version the project is tested on) with the packages in `requirements.txt`:

```
pip install -r requirements.txt
```

## Run the app

Local, on Windows (creates `.venv` on first run, then starts Streamlit on 127.0.0.1):

```
powershell -ExecutionPolicy Bypass -File scripts\run_local.ps1 [-Port 8501]
```

Or directly:

```
streamlit run streamlit_app.py
```

Docker (app only; bound to 127.0.0.1 on the host):

```
docker compose up --build
```

Then open http://127.0.0.1:8501. Saved workflows are kept in `./workflows` on the host. The image runs as a non-root user and has a health check on `/_stcore/health`.

Pages (in order):

1. **Upload**: load a CSV or XLSX file. The original is never changed.
2. **Setup**: enter a workflow name, choose Auto Clean ON or OFF, pick Safe or Standard mode, and optionally add a purpose and notes (saved with the workflow). Or run a saved workflow on this file. Saved workflows are checked against the file's columns before any step runs.
3. **Cleaning report**: what Auto Clean changed, what it only suggests (risky items are never applied), and the rename map.
4. **Step Builder**: add steps one at a time and see the generated plan.
5. **Preview and approve**: preview the plan, then approve it. Deleting more than 30% of rows needs a checkbox. Approving runs on a copy and can be undone.
6. **Summary & script**: plain-language summary, data dictionary, and the generated Python script.
7. **Workflows & history**: saved workflows with their explanations (read-only), and the steps approved in this session.

The top bar on every page shows status chips, Undo, and the Excel export. The export is built in a temporary folder and offered as a download; the source file is not changed.

The UI calls only `core/`. Logs contain counts and column names, never cell values. The app writes no telemetry (`.streamlit/config.toml` sets `gatherUsageStats = false`).

## Quick use (engine only)

```python
from core.io import read_table
from core.autoclean import auto_clean
from core.engine import preview, apply_plan, LargeDeleteError

df = read_table("benchmarks/autoclean_files/01_customers_basic.csv")
clean, report = auto_clean(df)          # safe steps, on a copy
print(report.rows_before, report.rows_after)   # 35 30

plan = [{"op": "filter_rows", "column": "city", "operator": "==", "value": "Pune"}]
p = preview(clean, plan)                # never changes clean
if p.ok:
    try:
        result, outputs = apply_plan(clean, plan)
    except LargeDeleteError as exc:     # "removes 26 of 30 rows (86.7%) ... Confirm before applying."
        # Nothing was applied. Confirm only after the user has agreed.
        result, outputs = apply_plan(clean, plan, confirm_large_delete=True)
```

## Tests and benchmarks

```
python -m pytest -q                              # 525 passed, 2 skipped
python -m pytest --cov=core --cov=app            # combined coverage 93%
python scripts/verify_offline.py                 # offline check: PASS
python benchmarks/run_benchmark.py               # B1: rewrites benchmarks/results.md and results.json
python benchmarks/run_b2.py                      # B2: rewrites benchmarks/b2_results.*
python benchmarks/run_b3.py                      # B3: rewrites benchmarks/b3_results.*
```

The 2 skipped tests are the "missing column" check for `auto_clean` and `describe_data`, which take no column arguments. The app tests use Streamlit's `AppTest` and write only to temp folders, never to `workflows/`.

CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs the tests with a coverage gate of 90% (core + app) and the offline check on Python 3.13. A second job builds the Docker image and runs the tests inside it.

### Benchmark headlines

| Benchmark | Result |
|---|---|
| B1 Auto Clean, 10 messy files | False change rate 0 of 1009 cells (0.0%); protected-column changes 0; injected fixes found 453 of 453; fix issues 37 of 37 |
| B2 plan validity and execution, 35 tasks | Valid 35/35; engine matches gold 35/35; script matches engine 35/35; unsafe plans blocked 15/15 |
| B3 summary checks, 10 cases | Figures checked 218, hallucinated 0; dictionary lines correct 57/57; structure checks 40/40 |

### Real-data check (not part of B1)

[docs/CASE_STUDY.md](docs/CASE_STUDY.md) and [benchmarks/real_check.md](benchmarks/real_check.md) use one public file: Kaggle Telco Customer Churn, <https://www.kaggle.com/datasets/blastchar/telco-customer-churn>, license "Data files © Original Authors". The file is not committed. To repeat the steps, download it to `data/real/WA_Fn-UseC_-Telco-Customer-Churn.csv`. This check has no gold labels; its numbers are separate from B1.

The benchmarks use synthetic files and hand-derived gold results. LLM metrics (first-attempt rate, fix loop, model size comparison) are not measured because no LLM is part of this build. Ollama is skipped by default and is not in `requirements.txt`.

## Layout

| Path | Content |
|---|---|
| `core/` | Read, profile, Auto Clean, history, engine, workflows, explain, script generation, step builder |
| `core/ops/` | Operation specs and the safe expression evaluator |
| `app/` | Streamlit pages (`app/screens/`) and session state (`app/state.py`) |
| `streamlit_app.py` | Streamlit entry point |
| `config/autoclean.yaml` | Auto Clean settings (defaults used if missing) |
| `tests/` | Pytest suite |
| `benchmarks/` | B1, B2, B3 generators, runners, inputs, gold files, and results |
| `scripts/` | `run_local.ps1` (local run), `verify_offline.py` (offline check), `make_messy_files.py` (sample files in `data/messy/`) |
| `data/real/` | Local real dataset for the case study (not committed) |
| `docs/` | Architecture, operations, Auto Clean, workflows, benchmark, safety, UI audit, time study, and interview/demo notes |
| `Dockerfile`, `docker-compose.yml`, `.dockerignore` | Container build and run |
| `.github/workflows/ci.yml` | CI: tests, offline check, Docker build |
| `.streamlit/config.toml` | Streamlit settings (usage stats off) |

## Known limitations

- Auto Clean does not strip unit words (for example "4 pcs").
- Columns that mix whole and decimal numbers stay float, so whole values are written as `44.0`. The values are equal. In the Telco check this was 716 cells (see [benchmarks/real_check.md](benchmarks/real_check.md)).
- Acronym capitals are kept only for `DSL` (set in `config/autoclean.yaml`). There is no general all-caps rule.
- Auto Clean does not remove a TOTAL row. In Standard mode it is suggested (code `TOTAL`) and the user removes it with `filter_rows`.
- Column names are cleaned to snake_case before later steps, so plans must use the new names.
- Workflows cannot use `merge` yet, because the lookup table is not stored with the workflow.
- Undo history is kept in the browser's Streamlit session only: the last 20 states, each a full copy of the table. Nothing is written to disk. It is lost on page refresh, when the session ends, or when the app restarts.
- A generated script does not embed the project path. It finds the folder that holds `core/` from `EXCEL_COPILOT_ROOT`, or by searching its own folder and parents and the current folder. A script moved away from the project needs `EXCEL_COPILOT_ROOT` set. Lookup files for `merge` are read as given, without Auto Clean.
- `describe_data` produces no code in the generated script.
- `compare()` (period-to-period comparison) is in `core/describe.py` but not in the UI; it is a v1.1 item.
- Only Python 3.13 is tested.
- Not in this build: LLM plan generation, Ollama, Excel Mode, folder watching, rapidfuzz, xlwings, and network features.
- The blueprint's quality tools (ruff, black, pre-commit) are not installed or configured.

## License

MIT. See [LICENSE](LICENSE). The Telco dataset is not part of this repository and keeps its own license (see above).
