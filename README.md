# Excel Automation Copilot

Offline tool for cleaning and transforming Excel and CSV files. No LLM, no network access, no telemetry. Week 3 status: the engine (Weeks 1–2) is complete, and the Streamlit UI has seven pages on top of `core/`. Auto Clean is verified on a 10-file benchmark (see [docs/BENCHMARK.md](docs/BENCHMARK.md)).

## What works now

- **Read**: CSV and XLSX; UTF-8 (with BOM) then Latin-1 fallback; header row detection; merged Excel cells unmerged; 200,000-row cap. Blank rows and columns are removed by Auto Clean, not on read.
- **Auto Clean**: safe steps S1–S8 run on a copy; risky steps R1–R6 are suggestions only. See [docs/AUTOCLEAN.md](docs/AUTOCLEAN.md).
- **Plans**: 16 operations (filter, sort, merge, group summary, date parsing, type change, and more) with validation, preview, apply, and undo. See [docs/OPERATIONS.md](docs/OPERATIONS.md).
- **Explain and script**: plans are explained in plain sentences, and a standalone Python script can be generated for a plan. Script generation uses fixed templates only; plan text is never run as code.
- **Data dictionary**: optional `meaning`, `unit` and `notes` per column; the describe summary reads from it. All numbers come from pandas, never from text generation.
- **Saved workflows**: a cleaning recipe plus custom steps and dictionary, saved as JSON in `workflows/` (ignored by git, because it holds personal data).
- **Safety rules**: see [docs/SAFETY.md](docs/SAFETY.md). Row deletes above 30% need confirmation (`max_delete_ratio`).

## Setup

Python 3.13 with the packages in `requirements.txt`:

```
pip install -r requirements.txt
```

## Run the app

```
streamlit run streamlit_app.py
```

Pages (in order):

1. **Upload**: load a CSV or XLSX file. The original is never changed.
2. **Setup**: enter a workflow name, choose Auto Clean ON or OFF, pick Safe or Standard mode, and optionally add a purpose and notes. Or run a saved workflow on this file. Saved workflows are checked against the file's columns before any step runs.
3. **Cleaning report**: what Auto Clean changed, what it only suggests (risky items are never applied), and the rename map.
4. **Step Builder**: add steps one at a time and see the generated plan.
5. **Preview and approve**: preview the plan, then approve it. Deleting more than 30% of rows needs a checkbox. Approving runs on a copy and can be undone.
6. **Summary & script**: plain-language summary, data dictionary, and the generated Python script. Exports write a new `.xlsx` file in a temp folder.
7. **Workflows & history**: saved workflows with their explanations, and the steps approved in this session.

The top bar on every page shows status chips, Undo, and Excel export.

The UI calls only `core/`. Logs contain counts and column names, never cell values. The app writes no telemetry (`.streamlit/config.toml` sets `gatherUsageStats = false`).

## Quick use (engine only)

```python
from core.io import read_table
from core.autoclean import auto_clean
from core.engine import preview, apply_plan

df = read_table("benchmarks/autoclean_files/01_customers_basic.csv")
clean, report = auto_clean(df)          # safe steps, on a copy
print(report.rows_before, report.rows_after)

plan = [{"op": "filter_rows", "column": "city", "operator": "==", "value": "Pune"}]
p = preview(clean, plan)                # never changes clean
if p.ok:
    # Raises LargeDeleteError when the step removes more than 30% of rows.
    # Pass confirm_large_delete=True only after the user has agreed to that.
    result, outputs = apply_plan(clean, plan)
```

## Tests and benchmark

```
python -m pytest -q                              # 477 passed, 2 skipped
python -m pytest --cov=core --cov=app            # core + app coverage 92%; core alone 96%
python benchmarks/run_benchmark.py               # rewrites benchmarks/results.md and results.json
```

The 2 skipped tests check that an operation with no column arguments is rejected; they are skipped by design. The app tests use Streamlit's `AppTest` and write only to temp folders, never to `workflows/`.

## Layout

| Path | Content |
|---|---|
| `core/` | Read, profile, Auto Clean, history, engine, workflows, explain, script generation, step builder |
| `core/ops/` | Operation specs and the safe expression evaluator |
| `app/` | Streamlit pages (`app/screens/`) and session state (`app/state.py`) |
| `streamlit_app.py` | Streamlit entry point |
| `config/autoclean.yaml` | Auto Clean settings (defaults used if missing) |
| `tests/` | Pytest suite |
| `benchmarks/` | Benchmark generator, runner, inputs, gold files, and results |
| `scripts/make_messy_files.py` | Makes the messy sample files in `data/messy/` |
| `docs/` | Operations, Auto Clean, benchmark, and safety docs |
| `.streamlit/config.toml` | Streamlit settings (usage stats off) |

## Known limitations

- Auto Clean does not strip unit words (for example "4 pcs").
- If a header cell is blank, the header row can be missed (`Name,,Qty`).
- Auto Clean does not remove a TOTAL row; use `filter_rows` for that.
- Column names are cleaned to snake_case before later steps, so plans must use the new names.
- Workflows cannot use `merge` yet, because the lookup table is not stored with the workflow.
- Excel Mode, folder watching, and fuzzy matching are outside the MVP.
