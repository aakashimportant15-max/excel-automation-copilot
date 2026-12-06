"""Cleaning Report: what Auto Clean changed, skipped and only suggested."""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from core.config import DEFAULT_MAX_DELETE_RATIO


def delete_ratio(rows_before: int, rows_after: int) -> float:
    """Share of rows removed (0.0 when the table was empty)."""
    if rows_before <= 0:
        return 0.0
    return max(0, rows_before - rows_after) / rows_before


def delete_warning(rows_before: int, rows_after: int, limit: float) -> str:
    """Counts only: never quotes cell values."""
    removed = max(0, rows_before - rows_after)
    return (f"This run removes {removed} of {rows_before} rows ({delete_ratio(rows_before, rows_after):.1%}), "
            f"more than the {limit:.0%} limit. Confirm before applying.")


@dataclass
class Action:
    step: str
    count: int
    message: str
    column: str = ""


@dataclass
class Suggestion:
    code: str       # R1..R6 (blueprint risky-step code) or TOTAL (A3)
    column: str
    message: str


@dataclass
class CleanReport:
    rows_before: int = 0
    rows_after: int = 0
    cols_before: int = 0
    cols_after: int = 0
    actions: list[Action] = field(default_factory=list)
    renamed: dict[str, str] = field(default_factory=dict)
    skipped: list[tuple[str, str]] = field(default_factory=list)
    suggestions: list[Suggestion] = field(default_factory=list)
    delete_limit: float = DEFAULT_MAX_DELETE_RATIO

    @property
    def delete_ratio(self) -> float:
        return delete_ratio(self.rows_before, self.rows_after)

    @property
    def needs_confirm(self) -> bool:
        """True when this run removes more rows than delete_limit (counts only, no cell values)."""
        return self.delete_ratio > self.delete_limit

    def add(self, step: str, count: int, message: str, column: str = "") -> None:
        if count:
            self.actions.append(Action(step, int(count), message, column))

    def skip(self, column: str, reason: str) -> None:
        self.skipped.append((column, reason))

    def suggest(self, code: str, column: str, message: str) -> None:
        self.suggestions.append(Suggestion(code, column, message))

    @property
    def is_clean(self) -> bool:
        return not self.actions

    def lines(self) -> list[str]:
        if self.is_clean:
            return ["File already clean."]
        warn = [self.delete_warning()] if self.needs_confirm else []
        return warn + [a.message for a in self.actions] + [f"Skipped '{c}': {r}" for c, r in self.skipped]

    def delete_warning(self) -> str:
        return delete_warning(self.rows_before, self.rows_after, self.delete_limit)

    def to_frame(self) -> pd.DataFrame:
        rows = [
            ("Summary", "Rows", f"{self.rows_before} -> {self.rows_after}"),
            ("Summary", "Columns", f"{self.cols_before} -> {self.cols_after}"),
        ]
        if self.needs_confirm:
            rows.append(("Warning", "Rows removed", self.delete_warning()))
        rows += [("Action", a.step, a.message) for a in self.actions]
        rows += [("Renamed", old, new) for old, new in self.renamed.items()]
        rows += [("Skipped", col, reason) for col, reason in self.skipped]
        rows += [("Suggestion", f"{s.code} {s.column}".strip(), s.message) for s in self.suggestions]
        return pd.DataFrame(rows, columns=["Section", "Item", "Detail"])
