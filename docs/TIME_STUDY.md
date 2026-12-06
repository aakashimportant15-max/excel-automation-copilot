# Time study (template)

Purpose: measure how long a monthly cleanup takes by hand in Excel, the first time
with the Copilot, and on a rerun with a saved workflow.

**Status: no measurements yet.** Every time value below is `Pending`. Nothing in this
file is estimated. A number is entered only after someone times the work with a
stopwatch or phone timer, and the run is recorded in the table with its date and
who timed it.

## What is timed

| Phase | Start | Stop |
|---|---|---|
| A. Manual Excel | Raw file opened in Excel | Cleaned file saved and checked |
| B. Copilot first run | File uploaded in the app | Cleaned workbook downloaded |
| C. Copilot rerun | Next month's file uploaded, saved workflow chosen | Cleaned workbook downloaded |

Time includes checking the output. Time spent setting up a new workflow is recorded
separately in phase B.

## Rules

1. Use the same raw file (or the same month's file) for phases A and B. Copy it first;
   never time on the original.
2. Use the same person for A and B where possible. Note who timed each phase.
3. Do not stop the timer for breaks. Note any interruption in the notes column.
4. Record the number of issues fixed (counted by hand, not by the app) so the time can be
   compared per issue.
5. Repeat each phase at least 3 times if time allows. Report median and range, not a single run.
6. Do not round or replace a measured value with an estimate.

## Record

| Run | Date | Timed by | Phase | File (name, rows) | Issues fixed (by hand) | Time (min) | Notes |
|---|---|---|---|---|---|---|---|
| 1 | Pending | Pending | A. Manual Excel | Pending | Pending | Pending | Pending |
| 2 | Pending | Pending | A. Manual Excel | Pending | Pending | Pending | Pending |
| 3 | Pending | Pending | A. Manual Excel | Pending | Pending | Pending | Pending |
| 4 | Pending | Pending | B. Copilot first run | Pending | Pending | Pending | Pending |
| 5 | Pending | Pending | B. Copilot first run | Pending | Pending | Pending | Pending |
| 6 | Pending | Pending | B. Copilot first run | Pending | Pending | Pending | Pending |
| 7 | Pending | Pending | C. Copilot rerun | Pending | Pending | Pending | Pending |
| 8 | Pending | Pending | C. Copilot rerun | Pending | Pending | Pending | Pending |
| 9 | Pending | Pending | C. Copilot rerun | Pending | Pending | Pending | Pending |

## Summary (fill after measuring)

| Phase | Runs | Median (min) | Range (min) | Minutes per issue (median) |
|---|---|---|---|---|
| A. Manual Excel | Pending | Pending | Pending | Pending |
| B. Copilot first run | Pending | Pending | Pending | Pending |
| C. Copilot rerun | Pending | Pending | Pending | Pending |

Time saved on a rerun = median A − median C. Report it only with the run count
and the file used. Do not carry numbers from synthetic test files into this table.

## Limits of this study

- Small sample; one analyst; one dataset. It does not show general speed-up.
- Phase B includes learning the app, so it is usually slower than phase C.
- Time spent checking the output is included, because skipping the check is not a
  fair comparison.
