# Real-data Auto Clean check

**Label: real data, no gold, manual spot-check.** This is not B1. B1 uses synthetic files with hand-written gold outputs and gives a measured false-change rate. This check has no gold file. Each result below is a comparison of the input and the Auto Clean output, done by hand. It does not produce a rate that can be compared with B1.

- **Input:** `data/real/WA_Fn-UseC_-Telco-Customer-Churn.csv` (public telco churn file, 7,043 rows, 21 columns; not committed). Source and license: see `docs/CASE_STUDY.md`.
- **Run:** `auto_clean(raw)` in safe mode, then standard mode for suggestions only.
- **Scripts:** the one-off comparison scripts were kept outside the repo (temp folder) and are not part of the deliverable. The method is described here so it can be repeated.

The check was run twice: before the Week 5 fixes (sections 1–3 describe that state) and after fixes a–d (section 4). The sample in section 2 was drawn before the fixes and is kept as drawn.

## 1. Mapping audit before the fixes (every column)

Compared each input column with its cleaned column, row by row. Exactly one output value for each input value in every column; no rows added or removed.

| Input column | Output column | Changed cells | Change |
|---|---|---|---|
| customerID | customer_id | 0 | renamed; skipped as identifier |
| SeniorCitizen | senior_citizen | 0 | |
| Partner | partner | 7,043 | `Yes`→True, `No`→False (3,402 / 3,641) |
| Dependents | dependents | 7,043 | `Yes`→True, `No`→False (2,110 / 4,933) |
| PhoneService | phone_service | 0 | **not converted; typed `id`** (fixed by fix b) |
| MultipleLines … StreamingMovies (6 cols) | same, snake_case | 0 | |
| InternetService | internet_service | 2,421 | `DSL`→`Dsl` (**defect**, fixed by fix a) |
| Contract | contract | 3,875 | `Month-to-month`→`Month-To-Month` |
| PaperlessBilling | paperless_billing | 7,043 | `Yes`→True (4,171), `No`→False (2,872) |
| PaymentMethod | payment_method | 0 | |
| MonthlyCharges | monthly_charges | 0 content; 392 text-form | whole numbers printed as `44.0` in CSV (see section 4) |
| TotalCharges | total_charges | 11 blank→NaN; 7,032 text→float; 324 text-form | whole numbers printed as `44.0` in CSV (see section 4) |
| Churn | churn | 7,043 | `Yes`→True (1,869), `No`→False (5,174) |
| gender, tenure | same | 0 | |

Totals before the fixes: 34,468 cells with a content change (2,421 + 3,875 + 4×7,043). Plus 11 blank→NaN and 7,032 numeric type conversions with identical values.

**Note on the earlier 34,803 figure:** comparing string forms of every cell gives 34,803 differing cells. That count is 34,468 + 11 (blank→NaN) + 324 cells where a number changed only in text form (e.g. `44` → `44.0`). The 324 cells have the same value. The 34,803 figure should be read with this breakdown. Section 4 gives the same breakdown after the fixes.

## 2. Random sample of 20 changed cells (drawn before the fixes)

Frame: the 34,803 cells whose string form changed before the fixes. Draw: `numpy.random.default_rng(42)`, 20 without replacement. Verdicts are manual, against the rule stated in the comment.

| # | Row (file line) | Column | Before | After (before fixes) | Verdict before fixes | Status after fixes |
|---|---|---|---|---|---|---|
| 1 | 2992 | Partner | No | False | OK (S7 boolean rule) | unchanged |
| 2 | 3106 | Partner | No | False | OK | unchanged |
| 3 | 3278 | Partner | No | False | OK | unchanged |
| 4 | 4460 | Partner | Yes | True | OK | unchanged |
| 5 | 7011 | Partner | No | False | OK | unchanged |
| 6 | 2908 | InternetService | DSL | Dsl | **Defect**: acronym case changed | fixed (fix a): stays `DSL` |
| 7 | 3481 | InternetService | DSL | Dsl | **Defect** | fixed (fix a): stays `DSL` |
| 8 | 4663 | InternetService | DSL | Dsl | **Defect** | fixed (fix a): stays `DSL` |
| 9 | 2461 | Contract | Month-to-month | Month-To-Month | OK, cosmetic (same meaning) | unchanged |
| 10 | 3308 | Contract | Month-to-month | Month-To-Month | OK, cosmetic | unchanged |
| 11 | 2389 | PaperlessBilling | No | False | OK | unchanged |
| 12 | 3882 | PaperlessBilling | Yes | True | OK | unchanged |
| 13 | 4586 | PaperlessBilling | No | False | OK | unchanged |
| 14 | 5221 | PaperlessBilling | No | False | OK | unchanged |
| 15 | 6105 | PaperlessBilling | No | False | OK | unchanged |
| 16 | 6542 | PaperlessBilling | No | False | OK | unchanged |
| 17 | 6974 | PaperlessBilling | Yes | True | OK | unchanged |
| 18 | 1466 | Churn | No | False | OK | unchanged |
| 19 | 2111 | Churn | No | False | OK | unchanged |
| 20 | 6188 | Churn | Yes | True | OK | unchanged |

Result before the fixes: 15 correct boolean mappings; 2 correct cosmetic changes; 3 defects (`DSL`→`Dsl`). No sampled cell had a wrong value. Three of 20 is 15%, but 20 cells is far too few for a rate. The defect was the same one in every `DSL` cell (2,421 in total). After fix a, those three cells keep `DSL`. The sample was not redrawn, so no after-fix sample verdict is claimed.

## 3. Findings before the fixes

1. **`DSL`→`Dsl` (2,421 cells): false change.** The title-case rule on `text.case` changed an acronym. **Fixed** (fix a, `52f02d6`): `DSL` is in `keep_upper`. This is a DSL-only entry, not a general all-caps rule, so other acronyms are not protected by it.
2. **`phone_service` was not converted.** The column was typed `id` because of the ID-name rule (`core/profiler.py`, `phone` matched). **Fixed** (fix b, `08ca5a0`): Yes/No values are boolean even when the name says phone; 0/1 id columns stay id.
3. **R6 suggestion message overstated.** It said "different elsewhere". **Fixed** (fix c, `dcf761f`): the message names only the compared columns and says nothing was removed.
4. **`customer_id` is skipped** as an identifier. No values changed.
5. **TotalCharges blanks (11)** are real blanks, all on rows with `tenure` 0. They become NaN. Correct.
6. **Whole numbers printed as `.0` in CSV.** Numeric columns with blanks were float, so `44` was written as `44.0`. **Partly fixed** (fix d, `7704942`): a column becomes Int64 when every non-blank value is a whole number. Columns with mixed decimal and whole values (TotalCharges, MonthlyCharges) stay float64 and still show `.0` in CSV. This is a known limitation; see section 4.

## 4. After the fixes

Rerun of the same check on the same file, after fixes a–d.

| Measure | Before fixes | After fixes | Change |
|---|---|---|---|
| Content-changed cells | 34,468 | 39,090 | +4,622 |
| Text-form-only cells (same value) | 716 | 716 | 0 |
| Blank→NaN cells | 11 | 11 | 0 |
| R6 suggestion rows | 42 | 42 | message only |

Content-changed cells after the fixes = 3,875 (Contract) + 5×7,043 (partner, dependents, phone_service, paperless_billing, churn). Per-fix attribution:

- **Fix a** (DSL): removes the 2,421 `DSL`→`Dsl` changes.
- **Fix b** (phone_service): adds 7,043 Yes/No→True/False changes that were not converted before.
- **Fix c** (R6 message): wording only; no cell changes.
- **Fix d** (Int64): removes the `.0` text form from whole-number columns. It does not change any content cell.

The 716 text-form-only cells remain: 324 in TotalCharges and 392 in MonthlyCharges. Both columns mix whole and decimal values, so they stay float64 and CSV prints whole values as `44.0`. Values are equal; the text form is the only difference.

Dtypes after the fixes: phone_service bool; monthly_charges and total_charges float64; internet_service and contract text.

## What this check does not show

- No gold outputs, so no false-change rate on real data.
- One dataset, one language (English labels), one domain.
- The 20-cell sample is a single random draw, taken before the fixes. Its result cannot be extended to all cells.
- Verdicts are one reviewer's judgement against the stated rules.
