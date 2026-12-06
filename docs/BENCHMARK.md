# B1 benchmark: Auto Clean on messy files

The benchmark measures how well Auto Clean (`core/autoclean.py`) fixes known problems in 10 synthetic messy files without changing data that should stay as it is.

## How to run

```
python benchmarks/build_autoclean_files.py   # regenerates inputs, gold/ and issues/ (seed 42)
python benchmarks/run_benchmark.py           # writes benchmarks/results.json and results.md
```

The runner is not part of pytest. It only reads the input files and rewrites `results.json` and `results.md`. Do not edit those two files by hand.

## Files

| Path | Content |
|---|---|
| `benchmarks/autoclean_files/*.csv`, `*.xlsx` | 10 messy inputs (`01`–`10`) |
| `benchmarks/autoclean_files/gold/` | Expected clean output, one CSV per file |
| `benchmarks/autoclean_files/issues/` | One JSON per file: injected issues, expected types, and expectation per issue |
| `benchmarks/build_autoclean_files.py` | Generator. Seed 42; each builder uses `random.Random(SEED + n)` |
| `benchmarks/run_benchmark.py` | Runner and grader |

## How gold is made

Gold is derived from a clean source table that the generator builds first. Messy inputs are made by injecting issues into that table. The gold file is the clean table, not Auto Clean output, so the engine cannot influence its own expected answer.

Each injected issue has an expectation:

- `fix`: the engine should change the affected cells to the gold value.
- `keep`: the engine must not change the affected cells (IDs, codes, emails, ambiguous dates, mixed-percent columns, and similar).
- `suggest`: the engine should surface a suggestion (R2–R6) and leave the values untouched.

Gold rows are distinct. The generator draws each row until its clean tuple is unique, so S4 (exact duplicate removal) cannot remove a row that gold expects to keep.

## Metrics

| Metric | Meaning | Target |
|---|---|---|
| FALSE CHANGE RATE | Cells that equal gold in the input but were changed, divided by all such cells | Lowest possible; the most important metric |
| Protected changes | Changes to ID, code, email, or `keep` issue columns | 0 |
| Cell recall | Cells that differ from gold in the input and match gold after cleaning | 100% |
| Issues passed | Per issue: `fix` passes if all changed cells are correct; `keep` if unchanged; `suggest` if surfaced with values untouched | all |
| Idempotency | A second run changes nothing | all files |
| Standard vs safe | Standard mode gives the same data as safe mode (risky steps only suggest) | all files |
| Exact match | Row count and cell values match gold; types checked per column | all files |

Rows are matched by content (difflib on alphanumeric keys), so row order does not matter. Boolean columns are checked as boolean before numeric, because pandas treats bool as numeric.

## Results (current)

| Metric | Result |
|---|---|
| Files | 10 |
| Injected issues | 57 |
| Fix issues passed | 37 of 37 |
| Cell recall | 453 of 453 (100%) |
| FALSE CHANGE RATE | 0 of 1009 (0.0%) |
| Protected false changes | 0 |
| Keep rules held | 14 of 14 |
| Suggest-only surfaced | 6 of 6 |
| Exact row and column match | 10 of 10 files |
| Idempotent | 10 of 10 |
| Standard equals safe | 10 of 10 |
| Column type checks | 10 of 10 |
| Rows missing / extra | 0 / 0 |
| Engine time, all files | 872 ms |

Full per-file and per-issue tables are in `benchmarks/results.md`.

## Before and after Week 2 fixes

Pre-fix numbers are from the first benchmark run (commit `ba2cd72`). Each fix is a separate commit (E1–E8).

| Metric | Before | After |
|---|---|---|
| Fix issues passed | 36 of 37 | 37 of 37 |
| Changed cells correct | 413 | 453 |
| FALSE CHANGE RATE | 8 of 949 (0.84%) | 0 of 1009 (0.0%) |
| Suggest-only surfaced | 5 of 6 | 6 of 6 |
| Exact row and column match | 8 of 10 | 10 of 10 |
| Fully exact (incl. types) | 5 of 10 | 10 of 10 |
| Column type checks | 5 of 10 | 10 of 10 |
| Rows missing | 11 | 0 |
| Engine time | 460 ms | 872 ms |

Caveats:

- The cell totals are not strictly like-for-like. Files 08 and 10 were regenerated (E8) so that gold rows are unique, which changed their cell counts. The FALSE CHANGE denominator therefore changed too.
- Engine time rose from 460 ms to 872 ms. The cause was not profiled; it is still under a second for all 10 files.
- This table is the Week 2 result. The Week 5 fixes (a–d) were re-run on B1 (`benchmarks/results.md`): 0 of 1009 false changes, 453 of 453 cell recall, 37 of 37 fix issues, 14 of 14 keep rules, 6 of 6 suggest-only issues. Engine time in that run was 700 ms (timing only, not profiled).
- Fixes that changed the engine: E1 year-first dates, E2 repeated headers, E3 title case wording, E4 date unification, E5 ID-like headers at read time, E6 R6 two-column rule. E7 corrected the grader only. E8 corrected the generator only.

## Not measured

- Time saved for the user (blueprint metric) is not measured. The benchmark has no timing model for manual work.
- Only 10 synthetic files. Real-world files may contain problems not covered here.
- File 04 has no cell-level checks; its issues are row-level (duplicates).
- Ambiguous dates (file 03, `ambiguous_dates`) are checked only as "keep unchanged" plus an R4 suggestion. The benchmark does not check how the user answers the question.

## B2 benchmark: Step Builder plans (no LLM)

Measures whether hand-written Step Builder plans run and give the right table, and whether unsafe plans are stopped. No LLM is used.

```
python benchmarks/run_b2.py   # writes benchmarks/b2_results.json and b2_results.md
```

- Inputs: `benchmarks/custom_files/orders.csv` (37 rows, messy on purpose) and `regions.csv` (lookup table). Read only.
- 35 tasks (10 easy, 15 medium, 10 hard) in `benchmarks/custom_tasks.py`. Gold is pandas code written by hand, not engine output. Row order is compared for every task.
- Checks per task: plan validity, engine output equals gold, delete gate matches the gold removal ratio, generated script run in a subprocess writes the same table.
- 15 unsafe plans: each must be stopped by validation, the run, the delete gate or the script. The source file's SHA-256 is checked before and after.
- Not measured (needs an LLM): first-attempt vs fix-loop, 3B vs 7B, free-form baseline, few-shot comparison.

Results (current, from `benchmarks/b2_results.md`):

- Plan validity 35/35; engine output equals gold 35/35; delete gate matches gold 35/35 (9 tasks trip the >30% gate without confirmation).
- Generated script run in a subprocess writes the same table as the engine: 35/35.
- Unsafe plans blocked: 15/15 (no unhandled exceptions). Source file unchanged: True.

## B3 benchmark: Data Explainer summaries vs pandas (no LLM)

Measures whether the explainer summary (`core/describe.py` `render()`) states only figures that pandas also gets, and whether the data dictionary is used correctly. No LLM is used; the summary is template-based.

```
python benchmarks/run_b3.py   # writes benchmarks/b3_results.json and b3_results.md
```

- 10 cases (S01–S10) in `benchmarks/b3_cases.py`: the B1 gold files `01`, `02`, `05`, `10`, the B2 `orders.csv` and `regions.csv` (read only), and two small in-memory tables (one outlier, many distinct values).
- Truth is computed by pandas code in `b3_cases.truth()`. It does not call `core/describe.py`.
- A number matches when it equals a pandas figure rounded to the decimals shown. A hallucinated figure is a number, date or period in the summary that matches no pandas figure. Dates and periods must match a pandas date or period exactly.
- Recall (pandas figures found in the summary) is reported, not used as a pass rule.
- Dictionary check: each column line must show the meaning and unit from the dictionary, or "no meaning recorded".
- Structure check: the expected category, outlier, trend and date lines appear, and no others.
- Columns outside the spec are listed as unchecked, not passed.
- Input files are hashed before and after; the run fails if they change.
- Not measured: the `compare()` function (v1.1 item, not wired to the UI); LLM-based summaries; wording quality.

Results (current, from `benchmarks/b3_results.md`):

- 10 of 10 cases passed. 218 figures checked, 0 hallucinated (0.0%). Recall: 218 of 218 pandas figures found in the summaries.
- Dictionary lines correct 57 of 57; structure checks correct 40 of 40; 2 lines unchecked (columns outside the spec).
- Input files unchanged: True.
