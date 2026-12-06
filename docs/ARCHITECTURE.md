# Architecture

The tool has two layers. The **core** (`core/`) holds all logic and has no UI and no network code.
The **app** (`app/`, Streamlit) only calls the core and shows results. A user's plan is never run as
code: it is checked, then executed by a fixed set of pandas operations.

```
 upload (CSV/XLSX)
    │
    ▼
 io.read_table ──► profiler (column kinds) ──► autoclean.auto_clean (S1–S8 on a copy)
                                                  │            └─► CleanReport (actions, suggestions R1–R6, TOTAL)
                                                  ▼
 "what you want" text ──► intent.classify (EMPTY / SUMMARY / TASK; unknown → TASK)
    │                              │
    │                              └─► describe.render (numbers from pandas; dictionary text only)
    ▼
 plan (JSON list of steps)
    │
    ▼
 engine.validate_plan ──► engine.preview (run on a sample, show diff, confirm_needed)
    │
    ▼
 engine.apply_plan ──► History.push (copy of table, last 20) ──► write_workbook (new .xlsx only)
    │
    ├─► explain.explain_plan   (one plain sentence per step)
    ├─► script_gen.generate_script (fixed templates; values via repr(); writes only a new .xlsx)
    └─► workflows.save_workflow / rerun (JSON file per workflow, checked on rerun)
```

## Modules

| Module | Role |
|---|---|
| `core/io.py` | Reads CSV and XLSX. Detects header row, decodes text, applies the 200,000-row cap. Raises only `ValueError` with a clear message. |
| `core/profiler.py` | Classifies each column: id, text, categorical, numeric, datetime, boolean. |
| `core/autoclean.py` | Auto Clean. Safe steps S1–S8 change a copy. Risky steps R1–R6 and the TOTAL check only produce suggestions. |
| `core/report.py` | `CleanReport`: actions, suggestions, row-delete ratio and warning. |
| `core/engine.py` | Plan validation, preview, apply, rerun. Row-delete gate (>30% needs confirmation). |
| `core/ops/transforms.py` | The 16 operations as pandas code. Shared constants (`FILL_METHODS`, `KEEPS`, `JOINS`, `OPERATORS`). |
| `core/ops/expr.py` | Expression evaluator for `add_column`. Parses with `ast` and allows only a whitelist; no `eval`/`exec`. |
| `core/history.py` | In-memory undo: last 20 states, each a full copy. Held in the Streamlit session. |
| `core/intent.py` | Routes text to empty, summary, or task. Task words win. |
| `core/describe.py` | Read-only summary from a template. Numbers come from pandas. |
| `core/data_dictionary.py` | Optional `meaning`, `unit`, `notes` per column. Used only as text. |
| `core/explain.py` | Plain-language sentences for a plan. |
| `core/script_gen.py` | Generates a standalone script from fixed templates. Finds the project folder through `EXCEL_COPILOT_ROOT` or by searching nearby folders. |
| `core/workflows.py` | Saves and reruns workflows as JSON. Never overwrites. |
| `core/step_builder.py` | Field specs for the UI step form. The UI receives only these specs. |
| `core/config.py` | Loads `config/autoclean.yaml`; falls back to built-in defaults. |
| `app/` | Streamlit pages: upload, setup, report, step builder, preview, summary, history, workflows, custom. |

## Rules the design enforces

- **Source file is never changed.** Work is done on a copy; output goes to a new `.xlsx` with a dated name. Existing files are not overwritten.
- **Risky changes are suggestions.** R1–R6 and TOTAL are reported and never applied.
- **Plans are checked before they run.** Unknown ops, unknown parameters, and missing fields are rejected by `validate_plan` before any step runs.
- **Large deletes need confirmation.** A plan that would remove more than 30% of rows is blocked until the user confirms.
- **No LLM and no network in the core.** The offline check (`scripts/verify_offline.py`) scans the code with `ast` and the tests block sockets.
- **No log file is written.** Messages (reports, errors) show counts and column names, not cell values.

## Known gaps (see README for the full list)

- Auto Clean does not strip unit words; column names are snake_case before later steps.
- Workflows cannot store `merge` lookup tables yet.
- `describe.compare()` exists but is not in the UI.
- Only Python 3.13 is tested.
