import pandas as pd
import pytest

from core.ops.expr import ExpressionError, evaluate, validate_expression

COLS = ["sales", "qty"]


@pytest.mark.parametrize("expr", [
    "__import__('os')",
    "__import__('os').system('dir')",
    "os.system('dir')",
    "sales.__class__",
    "lambda: 1",
    "(lambda x: x)(1)",
    "exec('x=1')",
    "eval('1')",
    "sales[0]",
    "sales if qty else qty",
    "sales ** 2",
    "sales == qty",
    "'text'",
    "True",
    "[1, 2]",
    "unknown_col * 2",
    "sales +",
    "",
])
def test_rejects_unsafe_or_invalid(expr):
    with pytest.raises(ExpressionError):
        validate_expression(expr, COLS)


def test_accepts_arithmetic_on_columns():
    validate_expression("(sales + 1) * qty / 2 - -3", COLS)


def test_evaluates_arithmetic():
    df = pd.DataFrame({"sales": [10.0, 20.0], "qty": [2, 3]})
    assert evaluate("sales * qty", df).tolist() == [20.0, 60.0]


def test_non_numeric_becomes_nan_not_error():
    df = pd.DataFrame({"sales": ["10", "abc"], "qty": [2, 3]})
    result = evaluate("sales * qty", df)
    assert result.iloc[0] == 20
    assert pd.isna(result.iloc[1])


def test_does_not_mutate_input():
    df = pd.DataFrame({"sales": [1.0], "qty": [2]})
    before = df.copy()
    evaluate("sales + qty", df)
    pd.testing.assert_frame_equal(df, before)
