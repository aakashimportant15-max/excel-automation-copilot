# Case study: telco customer churn (real public dataset)

This study runs the engine on a real public dataset, not on the synthetic files used for B1–B3. Every number below comes from a command run on this file, and each one was checked against pandas. The study found four defects. Week 5 fixed three (one commit each, each with a test) and partly fixed the fourth. Sections 1 and 6 describe the state after those fixes.

## Data and status

- **File:** `WA_Fn-UseC_-Telco-Customer-Churn.csv`, 7,043 rows, 21 columns. Kept in `data/real/` and not committed.
- **Source and license:** Kaggle, Telco Customer Churn, <https://www.kaggle.com/datasets/blastchar/telco-customer-churn>. License as listed by the source: "Data files © Original Authors". Download it from the source to `data/real/`. The file on disk is 977,501 bytes. Byte-level identity with the Kaggle download was not checked; the layout (7,043 rows, 21 columns, Telco churn fields) matches.
- **Scenario:** a monthly churn check. The file is a single snapshot, so the "next month" rerun is simulated by splitting it into rows 1–3,500 (build) and rows 3,501–7,043 (rerun). This is not a real monthly file.
- **Method:** engine calls only (`auto_clean`, `run_plan`, `preview`, `describe`, `save_workflow`, `rerun`, generated script). The browser click-through was not run for this study.

## 1. Upload and Auto Clean

Safe mode (`auto_clean(raw)`) result after the Week 5 fixes:

| Step | Count | Column | Change |
|---|---|---|---|
| Rename (S1) | 19 | all but `customer_id` | to snake_case |
| S8 placeholders to blank | 11 | total_charges | blank strings to blank |
| S2 text standardised | 3,875 | contract | `Month-to-month` to `Month-To-Month` |
| S5 text to number | 7,032 | total_charges | numeric strings to floats |
| S7 Yes/No to True/False | 7,043 each | partner, dependents, phone_service, paperless_billing, churn | |

- `customer_id` is skipped as an identifier.
- `internet_service` values (`DSL`, `Fiber optic`, `No`) are not changed; see failure 1 in section 6.
- Rows 7,043 → 7,043; columns 21 → 21. `is_clean` is false (actions were applied).
- Standard mode adds one suggestion (R6: 42 rows match on the compared columns but are not exact duplicates; not applied). Safe mode gives no suggestions.

## 2. Data Explainer

Checked against pandas on the cleaned file:

| Fact | Explainer | pandas |
|---|---|---|
| Rows / columns | 7,043 / 21 | 7,043 / 21 |
| tenure mean, min–max | 32.37, 0–72 | 32.37, 0–72 |
| monthly_charges min–max | 18.25–118.75 | 18.25–118.75 |
| total_charges missing | 11 (0.2%) | 11 |
| Duplicate rows | 0 | 0 |
| Gender split | Male 50.5%, Female 49.5% | 3,555 / 3,488 |

`phone_service` is now typed boolean (see failure 2 in section 6).

## 3. Step Builder tasks

Three plans built as steps. Output matched a pandas computation on the cleaned file.

| Task | Plan | Rows out | Matches pandas |
|---|---|---|---|
| T1 | tenure ≥ 12 → group by contract: count customer_id, sum churn | 3 | yes |
| T2 | contract = Month-To-Month, monthly_charges > 70 | 2,097 | yes |
| T3 | drop blank total_charges, add `avg_monthly_spend = total_charges / tenure` | 7,032 | yes |

## 4. Workflow save, rerun, and script

- **Save:** T1 saved as workflow `churn-by-contract-tenure-12` (Auto Clean on) from rows 1–3,500.
- **Rerun:** on rows 3,501–7,043 (3,543 rows), with auto clean first. Output: 3 rows, matching pandas.
- **Delete gate:** T1 is a summary, so it replaces 7,043 rows with 3 (99.9% "removed"). `preview` sets `needs_confirm`; `apply_plan` without confirmation raised `LargeDeleteError`. The rerun needed `confirm_large_delete=True`. This is the designed gate, but summary steps always trip it, so the user must confirm each time.
- **Mismatch:** a rerun on a file with a different shape raises `WorkflowMismatch` before any step runs (`core/workflows.py`, `rerun`).
- **Script:** the generated script for T1 ran on the full file with `--confirm-large-delete` (exit 0). The script exited 0.

## 5. Insights

Churn is 26.5% overall (1,869 of 7,043).

| Group | Customers | Churned | Rate |
|---|---|---|---|
| Month-to-month contract | 3,875 | 1,655 | 42.7% |
| One-year contract | 1,473 | 166 | 11.3% |
| Two-year contract | 1,695 | 48 | 2.8% |
| Fiber optic internet | 3,096 | 1,297 | 41.9% |
| DSL internet | 2,421 | 459 | 19.0% |
| No internet | 1,526 | 113 | 7.4% |
| Tenure under 12 months | 2,069 | 999 | 48.3% |
| Tenure 12+ months | 4,974 | 870 | 17.5% |

T1 by contract, tenure 12+ only (matches pandas): Month-to-month 664 of 1,967 (33.8%); one-year 158 of 1,371 (11.5%); two-year 48 of 1,636 (2.9%).

**Recommendation (analyst view):** the first year of a month-to-month fiber contract is the highest-risk group in this file. These are correlations in one sample dataset, not causes. The 12-month cut-off is a demo choice, not a tuned threshold.

## 6. Failures found

Stated plainly, since these are the things the tool got wrong or the check exposed. Each of items 1–3 was fixed in Week 5 with a test; item 4 is still open.

1. **`DSL` became `Dsl` (2,421 cells). Fixed** (commit `52f02d6`). The title-case rule changed the acronym. `DSL` is now in `keep_upper` (`config/autoclean.yaml`, `core/config.py`). This is a DSL-only entry, not a general all-caps rule.
2. **`phone_service` stayed `Yes`/`No`. Fixed** (commit `08ca5a0`). The ID-name rule matched `phone`, so the column was typed `id` and its 7,043 Yes/No values were not converted. Yes/No values are now boolean even when the name says phone; 0/1 id columns stay id.
3. **R6 message was misleading. Fixed** (commit `dcf761f`). It said "different elsewhere", which overstated what the check knows. The message now names only the compared columns and says nothing was removed. The 42 rows match on every column except `customer_id`, which differs on each row. Churn is one of the compared columns, so no group differs on it.
4. **Whole numbers print as `44.0` in CSV. Partly fixed** (commit `7704942`). A column with blanks is now Int64 when every non-blank value is a whole number. `TotalCharges` (324 cells) and `MonthlyCharges` (392 cells) mix whole and decimal values, so they stay float64, and 716 cells still print `.0` in CSV. The values are equal; only the text form differs. Not fixed.

## 7. Time table

| Step | Manual | First run | Rerun |
|---|---|---|---|
| Measured | PENDING (not measured) | PENDING | PENDING |

No time figure is given until someone measures it. See `docs/TIME_STUDY.md`.

## Limitations

- One snapshot, split to simulate a monthly rerun.
- Engine calls only; no browser click-through for this study.
- The file is not committed; download it from the Kaggle source above.
- Real-data cell check is a manual spot-check of 20 random cells, with no gold labels (see `benchmarks/real_check.md`).
- Known open issue: 716 text-form cells in CSV output (failure 4).
