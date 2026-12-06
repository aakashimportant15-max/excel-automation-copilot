"""Cleaning Report: what Auto Clean changed, skipped and only suggested."""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd


@dataclass
class Action:
    step: str
    count: int
    message: str
    column: str = ""


@dataclass
class Suggestion:
    code: str       # R1..R6, the risky-step code from the blueprint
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
        return [a.message for a in self.actions] + [f"Skipped '{c}': {r}" for c, r in self.skipped]

    def to_frame(self) -> pd.DataFrame:
        rows = [
            ("Summary", "Rows", f"{self.rows_before} -> {self.rows_after}"),
            ("Summary", "Columns", f"{self.cols_before} -> {self.cols_after}"),
        ]
        rows += [("Action", a.step, a.message) for a in self.actions]
        rows += [("Renamed", old, new) for old, new in self.renamed.items()]
        rows += [("Skipped", col, reason) for col, reason in self.skipped]
        rows += [("Suggestion", f"{s.code} {s.column}".strip(), s.message) for s in self.suggestions]
        return pd.DataFrame(rows, columns=["Section", "Item", "Detail"])
