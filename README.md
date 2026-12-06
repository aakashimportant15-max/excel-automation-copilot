# Excel Automation Copilot

Offline engine for cleaning and transforming Excel and CSV files. It has no UI, no LLM, and no network access. Week 2 status: Auto Clean is verified on a 10-file benchmark (see [docs/BENCHMARK.md](docs/BENCHMARK.md)).

## What works now

- **Read**: CSV and XLSX; UTF-8 (with BOM) then Latin-1 fallback; header row detection; merged Excel cells unmerged; 200,000-row cap. Blank rows and columns are removed by Auto Clean, not on read.
- **Auto Clean**: safe steps S1–S8 run on a copy; risky steps R1–R6 are suggestions only. See [docs/AUTOCLEAN.md](docs/AUTOCLEAN.md).
- **Plans**: 16 operations (filter, sort, merge, group summary, date parsing, type change, and more) with validation, preview, apply, and undo. See [docs/OPERATIONS.md](docs/OPERATIONS.md).
- **Safety rules**: see [docs/SAFETY.md](docs/SAFETY.md). One blueprint rule (row-delete confirmation above 30%) is not implemented yet.

## Setup

Python 3.13 with the packages in `requirements.txt`:

```
pip install -r requirements.txt
```

## Quick use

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
    result, outputs = apply_plan(clean, plan)
```

## Tests and benchmark

```
python -m pytest -q                      # 261 passed, 2 skipped
python -m pytest --cov=core --cov=ops    # total coverage 94%
python benchmarks/run_benchmark.py       # rewrites benchmarks/results.md and results.json
```

The 2 skipped tests check that an operation with no column arguments is rejected; they are skipped by design.

## Layout

| Path | Content |
|---|---|
| `core/` | Read, profile, Auto Clean, history, engine |
| `ops/` | Operation specs and the safe expression evaluator |
| `config/autoclean.yaml` | Auto Clean settings (defaults used if missing) |
| `tests/` | Pytest suite |
| `benchmarks/` | Benchmark generator, runner, inputs, gold files, and results |
| `scripts/make_messy_files.py` | Makes the messy sample files in `data/messy/` |
| `docs/` | Operations, Auto Clean, benchmark, and safety docs |

## Known limitations

- Auto Clean does not strip unit words (for example "4 pcs").
- If a header cell is blank, the header row can be missed (`Name,,Qty`).
- Auto Clean does not remove a TOTAL row; use `filter_rows` for that.
- Column names are cleaned to snake_case before later steps, so plans must use the new names.
