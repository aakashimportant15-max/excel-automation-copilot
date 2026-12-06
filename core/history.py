"""In-memory undo stack. Each push stores the state *before* a change."""

from __future__ import annotations

import pandas as pd


class History:
    def __init__(self, limit: int = 20):
        self._limit = limit
        self._stack: list[tuple[str, pd.DataFrame]] = []

    def push(self, label: str, df: pd.DataFrame) -> None:
        self._stack.append((label, df.copy()))
        del self._stack[: -self._limit]

    def undo(self) -> tuple[str, pd.DataFrame] | None:
        return self._stack.pop() if self._stack else None

    def __len__(self) -> int:
        return len(self._stack)
