# Case study: telco customer churn (real public dataset)

This study runs the engine on a real public dataset, not on the synthetic files used for B1–B3. Every number below comes from a command run on this file, and each one was checked against pandas.

## Data and status

- **File:** `WA_Fn-UseC_-Telco-Customer-Churn.csv`, 7,043 rows, 21 columns. Kept in `data/real/` and not committed.
- **Source and license:** `[PENDING: source line and license, to be confirmed by the author]`. IEEE DataPort lists a dataset with this name under Creative Commons Attribution. The IBM sample repository is Apache 2.0. The file on disk is 977,501 bytes; the IEEE listing says 878.92 KB. So the file's identity is not confirmed yet.
- **Scenario:** a monthly churn check. The file is a single snapshot, so the "next month" rerun is simulated by splitting it into rows 1–3,500 (build) and rows 3,501–7,043 (rerun). This is not a real monthly file.
- **Method:** engine calls only (`auto_clean`, `run_plan`, `preview`, `describe`, `save_workflow`, `rerun`, generated script). The browser click-through was not run for this study.

## 1. Upload and Auto Clean

Safe mode (`auto_clean(raw)`) result:

| Step | Count | Column | Change |
|---|---|---|---|
| Rename (S1) | 19 | all but `customer_id` | to snake_case |
| S8 placeholders to blank | 11 | total_charges | blank strings to blank |
| S2 text standardised | 2,421 | internet_service | `DSL` to `Dsl` (see failures) |
| S2 text standardised | 3,875 | contract | `Month-to-month` to `Month-To-Month` |
| S5 text to number | 7,032 | total_charges | numeric strings to floats |
| S7 Yes/No to True/False | 7,043 each | partner, dependents, paperless_billing, churn | |

- `customer_id` is skipped as an identifier (7,043 values left unchanged).
- Rows 7,043 → 7,043; columns 21 → 21. `is_clean` is false (actions were applied).
- Standard mode adds one suggestion (R6: 42 exact-duplicate rows, not applied). Safe mode gives no suggestions.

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

Typing issue: `phone_service` is typed `id`. See failures.

## 3. Step Builder tasks

Three plans built as steps (`validate_plan` passed for all; `preview` ok for all). Output matched a pandas computation on the cleaned file.

| Task | Plan | Rows out | Matches pandas |
|---|---|---|---|
| T1 | tenure ≥ 12 → group by contract: count customer_id, sum churn | 3 | yes |
| T2 | contract = Month-To-Month, monthly_charges > 70, sort desc, keep 4 columns | 2,097 | yes |
| T3 | drop blank total_charges, add `avg_monthly_spend = total_charges / tenure` | 7,032 | yes (max diff < 1e-9) |

## 4. Workflow save, rerun, and script

- **Save:** T1 saved as workflow `churn-by-contract-tenure-12` (Auto Clean on) from rows 1–3,500. It is the only workflow in the library, with no broken entries.
- **Rerun:** on rows 3,501–7,043 (3,543 rows), with auto clean first. Output: 3 rows, matching pandas.
- **Delete gate:** T1 is a summary, so it replaces 7,043 rows with 3 (99.9% "removed"). `preview` sets `needs_confirm`; `apply_plan` without confirmation raised `LargeDeleteError`. The rerun needed `confirm_large_delete=True`. This is the designed gate, but summary steps always trip it, so the user must confirm each time.
- **Mismatch:** rerunning the workflow on a 2-column file was blocked with `WorkflowMismatch` before any step ran.
- **Script:** the generated script for T1 ran on the full file with `--confirm-large-delete` (exit 0). Its `Cleaned` sheet matched the engine output (3 rows).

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

Stated plainly, since these are the things the tool got wrong or the check exposed:

1. **`DSL` becomes `Dsl` (2,421 cells).** The title-case rule changes the acronym, and `keep_upper` in `config/autoclean.yaml` does not list `DSL`. This is a one-to-one change, but the label is wrong. Not fixed; adding `DSL` to `keep_upper` needs a test and your agreement.
2. **`phone_service` stays `Yes`/`No`** while `partner`, `dependents`, `paperless_billing` and `churn` become True/False. Cause: the ID-name rule in `core/profiler.py:15` matches `phone`, so the column is typed `id`, not `boolean`, and the Yes/No rule only runs on `boolean` columns. The skipped list in the report does not mention it. 7,043 values were left unconverted. Not fixed; decision pending.
3. **R6 message is misleading.** On the full row, 42 rows are exact duplicates (excluding `customer_id`) in 20 groups. On seven key columns, 270 rows fall in 119 groups. The sample groups have different `customer_id`s, and some differ in `churn`. The message "different elsewhere" overstates what the check knows.

## 7. Time table

| Step | Manual | First run | Rerun |
|---|---|---|---|
| Measured | PENDING (not measured) | PENDING | PENDING |

No time figure is given until someone measures it. See `docs/TIME_STUDY.md`.

## Limitations

- One snapshot, split to simulate a monthly rerun.
- Engine calls only; no browser click-through for this study.
- Source and license line unconfirmed (see Data and status).
- Real-data cell check is a manual spot-check of 20 random cells, with no gold labels (see `benchmarks/real_check.md`).
