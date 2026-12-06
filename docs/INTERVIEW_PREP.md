# Interview prep

Every number here comes from the benchmark files in `benchmarks/` (see [BENCHMARK.md](BENCHMARK.md)).
Synthetic test data was used. No time-saved figure is claimed; that needs the measurement in
[TIME_STUDY.md](TIME_STUDY.md), which is still pending.

## 60-second pitch

An offline tool for analysts who clean CSV and Excel files by hand each month. It cleans a copy of
the file with safe, logged steps, turns plain-language requests into a checked plan, previews the
result, and saves the plan as a workflow for the next file. There is no LLM and no network access in
the core. The source file is never changed.

## Likely questions and short answers

**Why no LLM?**
The main risk is a wrong number or a changed value. Without a model in the core, every result comes
from pandas code and every plan goes through a validator. Text is only used for explanation. Using a
model would have needed a benchmark to prove it adds value; that was not part of this build.

**How do you know Auto Clean does not damage data?**
B1 runs Auto Clean on 10 messy files and compares every cell with a hand-derived gold result:
0 false changes out of 1,009 cells, 0 changes to protected columns, and 453 of 453 injected
fixes found. The main target was the false-change rate, not the number of fixes.

**What happens with risky cleanup, like filling missing values or fuzzy matching?**
It is only suggested. Auto Clean reports the suggestion with a count and the reason, and the user
decides. Examples: R1 fill missing (over 5% blank), R3 fuzzy match, R4 ambiguous dates (day/month
order never guessed), R6 near-duplicate rows, and the TOTAL-row check (never removed).

**How do you stop a bad plan from deleting data?**
Plans are validated before any step runs: allowed operations, known parameters, required fields. Each
plan is previewed on a sample. If a plan removes more than 30% of rows, it is blocked until the user
confirms. B2 has 15 unsafe plans, and all 15 were blocked.

**Is generated code safe?**
Scripts come from fixed templates. Values are written with `repr()`, so the plan text is never run as
code. A generated script writes only a new `.xlsx` and will not overwrite a file. B2 checks that the
script output matches the engine output on all 35 tasks.

**Why not `eval` for `add_column` expressions?**
The expression is parsed with `ast`, and only a whitelist of nodes is allowed. Anything else is
rejected with a clear message.

**How is undo done?**
In memory, in the Streamlit session: the last 20 states, each a full copy of the table. It is lost on
refresh or restart. The docs say so. Writing undo to disk was out of scope.

**What would you do next?**
1. Measure time saved with the timer template and report the median and range.
2. Run Auto Clean on more real public datasets. So far there is one file (Telco churn, no gold labels), reported separately from the synthetic benchmark.
3. Store lookup tables so workflows can use `merge`.
4. Test on Python versions other than 3.13.

## Weak spots to be ready to admit

- B1–B3 use synthetic data. The real-data work is one case study on one public churn file (no gold labels) and a 20-cell manual spot-check.
- Time saved is not measured yet.
- Auto Clean does not strip unit words ("4 pcs" stays text).
- Column names are renamed to snake_case before later steps, so plans must use the new names.
- `describe.compare()` exists but is not in the UI.
- Only Python 3.13 is tested.
- The app is a single-user local tool; it has no login.
