"""Keyword router: decides whether a typed request asks for a summary (read-only) or a task.

Rules:
- A summary request is read-only and goes to core/describe.py.
- Any request with an action word (remove, filter, rename, ...) is a task, even if it also
  asks for a summary. A task changes data only through the normal preview-and-confirm path.
- Matching uses whole words, so "summary" does not match "summarybox".
- No LLM. Unknown requests are treated as tasks, which never change data without a preview.
"""

from __future__ import annotations

import re

EMPTY = "empty"
SUMMARY = "summary"
TASK = "task"

SUMMARY_WORDS = (
    "summary", "summarize", "summarise", "overview", "explain", "describe",
    "what is", "kya hua", "kya hai", "samjhao",
)
TASK_WORDS = (
    "remove", "delete", "drop", "filter", "keep", "sort", "rename", "fill", "replace",
    "merge", "group", "add", "change", "convert", "clean", "standardize", "standardise",
    "select", "dedupe", "duplicate", "duplicates", "format", "parse", "apply", "save",
    "undo", "run",
)

_SUMMARY_RE = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in SUMMARY_WORDS) + r")\b")
_TASK_RE = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in TASK_WORDS) + r")\b")


def classify(text: str | None) -> str:
    """Returns EMPTY, SUMMARY or TASK."""
    if text is None or not text.strip():
        return EMPTY
    lowered = " ".join(text.lower().split())
    if _TASK_RE.search(lowered):
        return TASK
    if _SUMMARY_RE.search(lowered):
        return SUMMARY
    return TASK
