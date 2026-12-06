# UI audit (Week 4, Part A)

Compares the Streamlit app with the 7-step mockup. Each row lists what the mockup asks for, what the app does now, the gap found, and the fix or decision.

| # | Mockup step | Current state (page / file) | Gap found | Fix or decision |
|---|---|---|---|---|
| 1 | Upload | Page 1 "Upload" (`app/screens/upload.py`). Loads the file once per `file_id`; shows preview. | None for the flow. Read errors are shown as messages (`ValueError` only). | Kept. Source file is never changed. |
| 2 | Setup popup | Page 2 "Setup" (`app/screens/workflow.py`, `url_path="setup"`). Has workflow name, saved-workflow picker, Auto Clean toggle, mode choice, Purpose and Notes. | Week 3 had no Auto Clean mode choice, no Purpose/Notes, and the page was called "Workflow". | Added Safe / Standard radio, Purpose and Notes, and renamed page to Setup. Purpose shows in top bar. Notes are not saved to the workflow file (not in blueprint). |
| 3 | Cleaning report | Page 3 "Cleaning report" (`app/screens/report.py`). Shows rename map, actions, skipped items, and risky items as decision cards. | Undo and Export were on this page only. Risky items were plain text. | Undo and Export moved to top bar. Risky items shown as decision cards. Risky items are suggestions only and are never applied. |
| 4 | Step Builder | Page 4 "Step Builder" (was "Custom task") (`app/screens/custom.py`). Form per operation; fields come from `SPECS`. | Step Builder and Preview were on one page. | Split: Step Builder is page 4; Preview is page 5. |
| 5 | Preview and approve | Page 5 "Preview and approve" (`app/screens/preview.py`). Preview is tied to the plan (`repr(plan)` in `preview_state`); Approve runs on a copy and pushes history. | Week 3 had preview and approve on the "Custom task" page with the >30% confirm already in place; no separate page. | Moved to its own page. Approve stays disabled until `confirm_plan` is ticked when more than 30% of rows would be deleted (same gate, now on this page). |
| 6 | Data summary | Page 6 "Summary & script" (was page 5) (`app/screens/summary.py`). Dictionary, summary, explanation, and script boxes. Shown only on request. | None found for the 7-step flow. | Kept. Numbers come from pandas only. |
| 7 | History and workflows | Page 7 "Workflows & history" (was page 6) (`app/screens/library.py`). Read-only: saved workflows and session batches. | Undoing a saved-workflow run left its batch in session. | Fixed: `state.undo_last` pops the batch for workflow labels too. Test: `tests/test_app.py`. |
| T1 | Top bar chips | `app/screens/topbar.py` `_chips()`. File, size, Auto Clean state, mode, risky count, workflow name. | Not present in Week 3. | Added. Shown on every page. |
| T2 | Undo on every page | `topbar.py` `_actions()`. Calls `state.undo_last`, then reruns. | Only on report page in Week 3. | Moved to top bar. |
| T3 | Export on every page | `topbar.py` `_actions()`. Writes a new `.xlsx` to a temp dir; source untouched. Stale export is cleared on undo and on new result. | Only on report page in Week 3. | Moved to top bar. |

## How the top bar is drawn

`streamlit_app.py` puts the top bar in a container above the page. It fills the container after `st.navigation(...).run()`, so Undo and chips show this run's changes.

## Verified by

- `tests/test_app.py` (14 tests): end-to-end flow through all pages; delete-gate confirm; Standard mode passes `"standard"`; undo of saved-workflow run.
- `streamlit_app.py` loaded with `AppTest`: renders "1. Upload" with no exception.
- Button labels checked by grep: "Continue", "Ye workflow is file par chalao", "Plan mein jodo", "Preview dekho", "Ye steps workflow mein save karo", "Excel file banao", "Approve karo aur chalao".

## Open items

- None blocking. Notes field is UI-only (not in blueprint).
- Blueprint names the popup "Workflow popup"; the app uses page "Setup".
