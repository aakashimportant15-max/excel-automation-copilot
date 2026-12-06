# Saved workflows

A workflow is a saved cleaning recipe. You save it once after a good run, then rerun it on next
month's file with one click. Nothing in a workflow is executed as code: it stores a list of
engine steps, which are checked again on load.

## What is saved

One JSON file per workflow in `workflows/` (created on first save; ignored by git because it can
hold personal data). Fields:

| Field | Meaning |
|---|---|
| `format`, `name`, `created` | File version, the name you gave, and the save time |
| `plan` | The list of steps (same format as [OPERATIONS.md](OPERATIONS.md)) |
| `signature` | Column names and column kinds (id, text, categorical, numeric, datetime, boolean) of the file it was built on |
| `dictionary` | Optional `meaning`, `unit`, `notes` per column |
| `auto_clean` | `true` or `false`: whether Auto Clean runs before the plan on rerun. Default is on. |
| `purpose`, `notes` | Optional text: up to 120 and 500 characters |

Old files without `purpose` or `notes` load with those fields empty. A damaged value
(for example a number where text belongs) is refused with a message naming the workflow.

## Saving

- Names: 1 to 80 characters. The file name is a slug (`a–z`, `0–9`, `-`, `_`, at most 60 characters).
- Saving never overwrites. A taken name gets `-2`, `-3`, and so on.
- A plan that uses `merge` cannot be saved yet, because the lookup table is not stored.

## Rerun

Before any step runs, the new file is compared with the saved signature:

| Situation | Result |
|---|---|
| A saved column is missing | Blocked. The message suggests close matches from the new file. |
| A saved column has a different kind (for example numeric became text) | Blocked. |
| The new file has extra columns | Allowed; a note is shown. |
| Same columns and kinds | Runs the plan. Large deletes still need confirmation (see [SAFETY.md](SAFETY.md)). |

A blocked rerun changes nothing. A run that goes through is recorded in undo history as `workflow <slug>`.

## Using it

- Save: on the "Preview and approve" page, after the steps are approved ("Ye steps workflow mein save karo").
- Rerun: on the "Setup" page, choose the workflow under "Saved workflow" and upload the new file. If the workflow has Auto Clean on, Auto Clean runs first, then the plan.
- Browse: "Workflows & history" page shows each saved workflow's steps and Auto Clean setting.
- From code: `save_workflow(...)`, `list_workflows(...)`, `load_workflow(...)`, and `rerun(...)` in `core/workflows.py`.
- Tests write only to temporary folders, never to `workflows/`.

## Limits

- Auto Clean on a rerun only applies the safe steps; suggestions (R1–R6, TOTAL) are never applied.
- Column kinds are read from the new file's content. A column that changes meaning but keeps its kind is not caught.
- Workflows cannot store lookup tables, so `merge` is refused on save.
