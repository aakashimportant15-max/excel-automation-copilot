# Demo script (about 4 minutes)

Use the synthetic files in `data/messy/` (`customers.csv`, `sales.csv`, `orders.xlsx`). Do not use
real customer data in a recorded demo. Start the app with `scripts/run_local.ps1`, then open
http://127.0.0.1:8501. Pages: Upload, Setup, Cleaning report, Step Builder,
Preview and approve, Summary & script, Workflows & history.

| Time | Screen | What to show | What to say |
|---|---|---|---|
| 0:00 | (slide or README) | The problem: a monthly file that needs manual cleaning | "Offline, no LLM in the core, source file never changed." |
| 0:20 | Upload | Drop `customers.csv` | "Loaded once. A copy goes to a temp folder; the original stays as it was." |
| 0:40 | Setup | Set the Auto Clean mode to Standard | "Safe steps run on the copy. Standard adds risky suggestions only." |
| 1:00 | Cleaning report | Show the safe actions with counts, then the suggestion cards | "Each action has a count and a reason. Suggestions do not change data; the user decides." |
| 1:40 | Step Builder | Type "duplicate rows hatao" in the question box, then build a "Remove duplicate rows" step | "The question box only routes; it never changes data. Steps come from a form with fixed fields." |
| 2:10 | Preview and approve | Show the sample result and diff, then approve | "Preview on a sample first. Approved steps are applied to the copy." |
| 2:40 | Summary & script | Show the one-line explanations and the generated script | "The script is generated from fixed templates and writes only a new file." |
| 3:00 | Preview and approve (save) | Save the approved steps as a workflow | "Saved for next month's file." |
| 3:20 | Upload, then Setup | Upload a file with the same columns (for example a second copy of `customers.csv`), pick the saved workflow on Setup, run it. To show the block, upload `sales.csv` instead. | "Columns are checked first. A missing column is blocked and nothing changes." |
| 3:45 | Top bar | Click Undo | "Undo works in this session only; it resets on refresh." |

## Before recording

- Run `python -m pytest -q` and confirm it passes.
- Clear `workflows/` of test files so the demo starts clean.
- Check that the browser does not show personal bookmarks or tabs.

## Honest notes for the presenter

- Say "synthetic data" in the demo. The real-dataset case study is not done yet.
- Do not say the tool saves X minutes until the time study is measured.
- Mention the known limits if asked: no `merge` in saved workflows, no unit stripping, undo is per session.
