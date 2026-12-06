# Safety

What the engine guarantees today, with the code that enforces each point. Items marked **Not implemented** are blueprint rules that the current code does not yet enforce.

## Guarantees

| Rule | How it is enforced | Where |
|---|---|---|
| Original file is never modified | Auto Clean starts with `df.copy()`. Preview never changes its source (test `test_preview_never_changes_source`). Output goes to a new file. | `core/autoclean.py`, `core/engine.py` |
| Output never overwrites an existing file | `output_path` adds `_2`, `_3`, ... until the name is free | `core/io.py` |
| Auto Clean safe steps run on a copy only | Safe steps S1–S8 run on the copy; their results are returned, not written back | `core/autoclean.py` |
| Risky steps are suggestions only | R1–R6 call `report.suggest(...)` and never change data, including in standard mode | `core/autoclean.py` (`_suggest_risky`) |
| Ambiguous dates are not guessed | Day/month order unclear: value is skipped and surfaced as R4 | `core/autoclean.py`, `core/dates.py` |
| IDs, codes, and emails are not case-changed | `skip_types` in `config/autoclean.yaml` (`id`); emails treated as `id` | `core/autoclean.py`, `core/profiler.py` |
| Size cap: 200,000 rows | `read_table` raises `ValueError` above `MAX_ROWS` | `core/io.py` |
| LLM or user text is never executed | Expressions go through an AST whitelist (columns, numbers, `+ - * /`, brackets). `eval`, `exec` and `import` are rejected. | `ops/expr.py` |
| Plans are checked before they run | Static validation (operation whitelist, argument checks); plans run on a copy | `core/engine.py`, `ops/transforms.py` |
| Row deletes above 30% need confirmation | `preview` sets `needs_confirm`; `apply_plan` and `apply_auto_clean` raise `LargeDeleteError` (nothing committed) unless `confirm_large_delete=True`. Limit is `max_delete_ratio` in `config/autoclean.yaml` (0 < value ≤ 1). Counts only in the message. `run_plan` on its own does not check (it returns a result, it does not commit). | `core/engine.py`, `core/report.py`, `config/autoclean.yaml` (tests: `tests/test_delete_gate.py`) |
| Undo for applied changes | `apply_plan` pushes the previous state to `History` (kept in the Streamlit session only, last 20 states, each a full copy; lost on refresh or restart; nothing written to disk) | `core/engine.py`, `core/history.py` |
| No network access | AST scan of `core/`, `app/` and `streamlit_app.py` finds no network, process, or `os.system`-style imports or calls; only `pandas`, `numpy`, `openpyxl`, `yaml`, `streamlit` are allowed as third-party imports. A full pipeline run with sockets blocked passes. | `scripts/verify_offline.py`, `tests/test_offline.py` |
| No telemetry | No telemetry code in `core/` or `ops/`; `.streamlit/config.toml` sets `gatherUsageStats = false` | grep, `.streamlit/config.toml` |
| No eval or exec | AST scan rejects `eval`, `exec`, `compile` and `__import__` calls in `core/`, `app/` and `streamlit_app.py` | `scripts/verify_offline.py`, `tests/test_offline.py` |
| Container runs as non-root | `Dockerfile` creates `appuser` (uid 10001) and switches to it | `Dockerfile`; checked with `docker run` (uid 10001) |
| Container port is local only | Compose publishes `127.0.0.1:8501:8501`; `scripts/run_local.ps1` binds `127.0.0.1` | `docker-compose.yml`, `scripts/run_local.ps1` |
| App runs with no network | Image run with `--network none` answers the health check and the offline check passes | checked with `docker run --network none` (Part E) |
| Offline check and tests run in CI | `.github/workflows/ci.yml` runs `verify_offline.py` and pytest with coverage gate 90 (core + app); docker job runs the tests inside the image | `.github/workflows/ci.yml` |

## What is written to disk

- Only the cleaned workbook produced by `write_workbook` (sheets `Cleaned` plus extra sheets).
- The core engine writes no log file. Counts and messages exist only in the in-memory Auto Clean report.
- Auto Clean report messages can quote example values, for example R3 "Similar values 'a' and 'b'" and R4 "Day/month order unclear (e.g. '07/09/2025')". Treat reports as containing data.

## Not implemented

- **Output path check in `write_workbook`.** `write_workbook` writes to whatever path it receives. Overwrite protection relies on `output_path`, so callers must use it.
- **Settings-level safeguards** from the blueprint (for example `dates.ask_if_ambiguous`) are not in the config yet. Ambiguous dates are always skipped and reported.

## Verification

Offline check (run after each change to `core/`, `app/` or `streamlit_app.py`):

```
python scripts/verify_offline.py
```

It prints counts and stage names only. It fails if the source scan finds a forbidden import or call, or if the pipeline (read, Auto Clean, preview, apply, undo, explain, summary, script text, export, workflow save and rerun) fails with sockets blocked. `tests/test_offline.py` also runs the generated cleaning script in a subprocess with sockets blocked, and checks that the blocker refuses sockets and name lookups.

Other checks for this document: grep for `telemetry` in `core/`, `app/` and `streamlit_app.py` (none found); `MAX_ROWS` in `core/io.py`; source-unchanged test in `tests/test_engine.py`; code reading of the rules above.
