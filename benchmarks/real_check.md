# Real-data Auto Clean check

**Label: real data, no gold, manual spot-check.** This is not B1. B1 uses synthetic files with hand-written gold outputs and gives a measured false-change rate. This check has no gold file. Each result below is a comparison of the input and the Auto Clean output, done by hand. It does not produce a rate that can be compared with B1.

- **Input:** `data/real/WA_Fn-UseC_-Telco-Customer-Churn.csv` (public telco churn file, 7,043 rows, 21 columns; not committed). Source and license line still pending, see `docs/CASE_STUDY.md`.
- **Run:** `auto_clean(raw)` in safe mode, then standard mode for suggestions only.
- **Scripts:** the one-off comparison scripts were kept outside the repo (temp folder) and are not part of the deliverable. The method is described here so it can be repeated.

## 1. Mapping audit (every column)

Compared each input column with its cleaned column, row by row. Exactly one output value for each input value in every column; no rows added or removed.

| Input column | Output column | Changed cells | Change |
|---|---|---|---|
| customerID | customer_id | 0 | renamed; skipped as identifier |
| SeniorCitizen | senior_citizen | 0 | |
| Partner | partner | 7,043 | `Yes`→True, `No`→False (3,402 / 3,641) |
| Dependents | dependents | 7,043 | `Yes`→True, `No`→False (2,110 / 4,933) |
| PhoneService | phone_service | 0 | **not converted; typed `id` (see below)** |
| MultipleLines … StreamingMovies (6 cols) | same, snake_case | 0 | |
| InternetService | internet_service | 2,421 | `DSL`→`Dsl` (**defect**, see below) |
| Contract | contract | 3,875 | `Month-to-month`→`Month-To-Month` |
| PaperlessBilling | paperless_billing | 7,043 | `Yes`→True (4,171), `No`→False (2,872) |
| PaymentMethod | payment_method | 0 | |
| MonthlyCharges | monthly_charges | 0 | |
| TotalCharges | total_charges | 11 blank→NaN; 7,032 text→float | all 7,032 numeric values equal exactly |
| Churn | churn | 7,043 | `Yes`→True (1,869), `No`→False (5,174) |
| gender, tenure | same | 0 | |

Totals: 34,468 cells with a content change (2,421 + 3,875 + 4×7,043). Plus 11 blank→NaN and 7,032 numeric type conversions with identical values.

**Note on the earlier 34,803 figure:** comparing string forms of every cell gives 34,803 differing cells. That count is 34,468 + 11 (blank→NaN) + 324 cells where a number changed only in text form (e.g. `44` → `44.0`). The 324 cells have the same value. The 34,803 figure should be read with this breakdown.

## 2. Random sample of 20 changed cells

Frame: the 34,803 cells whose string form changed. Draw: `numpy.random.default_rng(42)`, 20 without replacement. Verdicts are manual, against the rule stated in the comment.

| # | Row (file line) | Column | Before | After | Verdict |
|---|---|---|---|---|---|
| 1 | 2992 | Partner | No | False | OK (S7 boolean rule) |
| 2 | 3106 | Partner | No | False | OK |
| 3 | 3278 | Partner | No | False | OK |
| 4 | 4460 | Partner | Yes | True | OK |
| 5 | 7011 | Partner | No | False | OK |
| 6 | 2908 | InternetService | DSL | Dsl | **Defect**: acronym case changed |
| 7 | 3481 | InternetService | DSL | Dsl | **Defect** |
| 8 | 4663 | InternetService | DSL | Dsl | **Defect** |
| 9 | 2461 | Contract | Month-to-month | Month-To-Month | OK, cosmetic (same meaning) |
| 10 | 3308 | Contract | Month-to-month | Month-To-Month | OK, cosmetic |
| 11 | 2389 | PaperlessBilling | No | False | OK |
| 12 | 3882 | PaperlessBilling | Yes | True | OK |
| 13 | 4586 | PaperlessBilling | No | False | OK |
| 14 | 5221 | PaperlessBilling | No | False | OK |
| 15 | 6105 | PaperlessBilling | No | False | OK |
| 16 | 6542 | PaperlessBilling | No | False | OK |
| 17 | 6974 | PaperlessBilling | Yes | True | OK |
| 18 | 1466 | Churn | No | False | OK |
| 19 | 2111 | Churn | No | False | OK |
| 20 | 6188 | Churn | Yes | True | OK |

Result: 15 correct boolean mappings; 2 correct cosmetic changes; 3 defects (`DSL`→`Dsl`). No sampled cell has a wrong value. Three of 20 is 15%, but 20 cells is far too few for a rate. The defect is the same one in every `DSL` cell (2,421 in total).

## 3. Findings

1. **`DSL`→`Dsl` (2,421 cells): false change.** The title-case rule on `text.case` changes an acronym. `keep_upper` in `config/autoclean.yaml` does not list `DSL`. This matches the G1 gap in `docs/AUTOCLEAN.md`. Not tuned here; fixing it needs a test and your agreement.
2. **`phone_service` is not converted.** The column is typed `id` because of the ID-name rule (`core/profiler.py:15` matches `phone`). The Yes/No rule (S7) runs only on columns typed `boolean` (`_unify_booleans`, `core/autoclean.py:258`), so its values stay `No`/`Yes` while the other Yes/No columns become True/False. The report does not list it as skipped. Not fixed.
3. **R6 suggestion message overstates.** Standard mode suggests 42 near-duplicate rows (exact duplicates excluding `customer_id`, 20 groups). On seven key columns the check finds 270 rows in 119 groups. Those groups have different `customer_id`s, and some differ in `churn`. The text "different elsewhere" overstates what the check knows. Suggestion only; nothing removed.
4. **`customer_id` is skipped** as an identifier. No values changed.
5. **TotalCharges blanks (11)** are real blanks, all on rows with `tenure` 0. They become NaN. Correct.

## What this check does not show

- No gold outputs, so no false-change rate on real data.
- One dataset, one language (English labels), one domain.
- The 20-cell sample is a single random draw. Its result cannot be extended to all 34,803 cells.
- Verdicts are one reviewer's judgement against the stated rules.
