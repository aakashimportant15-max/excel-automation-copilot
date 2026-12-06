"""Row-delete gate (Week 3 Part A): changes that remove more than max_delete_ratio need confirmation."""

import pandas as pd
import pytest

from core.autoclean import auto_clean
from core.config import load_config
from core.engine import (LargeDeleteError, apply_auto_clean, apply_plan, delete_limit,
                         preview)
from core.history import History
from core.report import delete_ratio


def ten_rows(prefix="Name"):
    """10 rows, all distinct. Filtering on 'Score' lets the test choose how many rows go."""
    return pd.DataFrame({
        "Label": [f"{prefix}{i}" for i in range(10)],
        "Score": list(range(10)),
    })


def keep_scores_at_least(n):
    return [{"op": "filter_rows", "column": "Score", "operator": ">=", "value": n}]


# ---- ratio helpers and config ------------------------------------------------

def test_delete_ratio_is_share_of_rows_removed():
    assert delete_ratio(10, 7) == pytest.approx(0.3)
    assert delete_ratio(0, 0) == 0.0
    assert delete_ratio(5, 9) == 0.0  # adding rows is never a delete


def test_default_limit_comes_from_config_file():
    assert load_config()["max_delete_ratio"] == 0.30
    assert delete_limit() == 0.30


@pytest.mark.parametrize("bad", [0, -0.1, 1.5])
def test_limit_outside_zero_to_one_is_rejected(bad):
    with pytest.raises(ValueError, match="max_delete_ratio"):
        delete_limit({"max_delete_ratio": bad})


# ---- preview ------------------------------------------------------------------

def test_preview_flags_more_than_thirty_percent_without_quoting_values():
    result = preview(ten_rows(), keep_scores_at_least(4))  # 4 of 10 removed = 40%
    assert result.ok
    assert result.needs_confirm is True
    assert "4 of 10 rows" in result.warning
    assert "Name" not in result.warning  # counts only, no cell values


def test_exactly_thirty_percent_is_not_flagged():
    result = preview(ten_rows(), keep_scores_at_least(3))  # 3 of 10 = 30%
    assert result.needs_confirm is False
    assert result.warning == ""


def test_below_thirty_percent_is_not_flagged():
    assert preview(ten_rows(), keep_scores_at_least(2)).needs_confirm is False


def test_config_can_raise_the_limit():
    result = preview(ten_rows(), keep_scores_at_least(4), config={"max_delete_ratio": 0.5})
    assert result.needs_confirm is False


def test_failed_preview_is_not_flagged():
    result = preview(ten_rows(), [{"op": "select_columns", "columns": ["Nope"]}])
    assert not result.ok and result.needs_confirm is False


# ---- apply_plan gate ----------------------------------------------------------

def test_apply_plan_blocks_large_delete_without_confirmation():
    history = History()
    df = ten_rows()
    with pytest.raises(LargeDeleteError) as info:
        apply_plan(df, keep_scores_at_least(4), history=history)
    assert "4 of 10 rows" in str(info.value)
    assert len(history) == 0  # nothing committed
    pd.testing.assert_frame_equal(df, ten_rows())


def test_apply_plan_with_confirmation_commits_and_undo_restores():
    history = History()
    df = ten_rows()
    result, _ = apply_plan(df, keep_scores_at_least(4), history=history,
                           label="drop low scores", confirm_large_delete=True)
    assert len(result) == 6
    label, previous = history.undo()
    assert label == "drop low scores"
    pd.testing.assert_frame_equal(previous, ten_rows())


def test_apply_plan_small_delete_needs_no_confirmation():
    result, _ = apply_plan(ten_rows(), keep_scores_at_least(2))
    assert len(result) == 8


def test_apply_plan_respects_config_limit():
    result, _ = apply_plan(ten_rows(), keep_scores_at_least(4), config={"max_delete_ratio": 0.5})
    assert len(result) == 6


# ---- Auto Clean gate ------------------------------------------------------------

def dup_heavy():
    """10 rows; the last 4 are exact copies, so Auto Clean removes 4 (40%)."""
    names = ["Asha Rao", "Ravi Kumar", "Meena Iyer", "Dev Patel", "Kiran Shah", "Lata Mishra"]
    return pd.DataFrame({"Name": names + names[:4], "City": ["Pune"] * 10})


def test_auto_clean_report_flags_large_delete():
    _, report = auto_clean(dup_heavy())
    assert report.rows_before == 10 and report.rows_after == 6
    assert report.needs_confirm is True
    assert report.delete_ratio == pytest.approx(0.4)
    assert report.lines()[0] == report.delete_warning()
    assert "Asha" not in report.delete_warning()


def test_auto_clean_report_frame_shows_warning_row():
    _, report = auto_clean(dup_heavy())
    frame = report.to_frame()
    warning = frame[frame["Section"] == "Warning"]
    assert len(warning) == 1
    assert "removes 4 of 10 rows" in warning["Detail"].iloc[0]


def test_apply_auto_clean_blocks_large_delete_without_confirmation():
    history = History()
    df = dup_heavy()
    with pytest.raises(LargeDeleteError):
        apply_auto_clean(df, history=history)
    assert len(history) == 0
    pd.testing.assert_frame_equal(df, dup_heavy())


def test_apply_auto_clean_with_confirmation_commits_and_undo_restores():
    history = History()
    df = dup_heavy()
    cleaned, report = apply_auto_clean(df, history=history, confirm_large_delete=True)
    assert len(cleaned) == 6 and report.needs_confirm
    label, previous = history.undo()
    assert label == "auto clean"
    pd.testing.assert_frame_equal(previous, dup_heavy())


def test_apply_auto_clean_small_delete_needs_no_confirmation():
    df = dup_heavy().iloc[:6]
    df = pd.concat([df, df.iloc[[0]]], ignore_index=True)  # 7 rows, 1 exact copy -> 1 of 7 (about 14%)
    cleaned, report = apply_auto_clean(df)
    assert report.needs_confirm is False
    assert len(cleaned) == 6


def test_empty_frame_never_needs_confirmation():
    cleaned, report = apply_auto_clean(pd.DataFrame({"A": []}))
    assert report.needs_confirm is False
    assert len(cleaned) == 0


def test_auto_clean_uses_limit_from_explicit_config():
    cfg = dict(load_config(), max_delete_ratio=0.5)
    _, report = auto_clean(dup_heavy(), config=cfg)
    assert report.delete_limit == 0.5 and report.needs_confirm is False
