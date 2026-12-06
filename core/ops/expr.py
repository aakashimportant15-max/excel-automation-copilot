"""Safe arithmetic for add_column. Only column names, numbers, + - * / and parentheses.

No function calls, attributes, subscripts or imports are allowed, so an expression such as
"__import__('os')" is rejected before anything is evaluated.
"""

from __future__ import annotations

import ast
import operator

import pandas as pd

_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}


class ExpressionError(ValueError):
    pass


def _check(node: ast.AST, columns: set[str]) -> None:
    if isinstance(node, ast.Expression):
        _check(node.body, columns)
    elif isinstance(node, ast.BinOp) and type(node.op) in _BIN:
        _check(node.left, columns)
        _check(node.right, columns)
    elif isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        _check(node.operand, columns)
    elif isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) \
            and not isinstance(node.value, bool):
        return
    elif isinstance(node, ast.Name):
        if node.id not in columns:
            raise ExpressionError(f"unknown column '{node.id}' in expression")
    else:
        raise ExpressionError(f"'{ast.unparse(node)}' is not allowed (only columns, numbers, + - * / and brackets)")


def validate_expression(expression: str, columns: list[str]) -> None:
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ExpressionError(f"invalid expression: {exc.msg}") from exc
    _check(tree, set(columns))


def evaluate(expression: str, df: pd.DataFrame) -> pd.Series:
    validate_expression(expression, list(df.columns))
    tree = ast.parse(expression, mode="eval")

    def run(node):
        if isinstance(node, ast.Expression):
            return run(node.body)
        if isinstance(node, ast.BinOp):
            return _BIN[type(node.op)](run(node.left), run(node.right))
        if isinstance(node, ast.UnaryOp):
            return _UNARY[type(node.op)](run(node.operand))
        if isinstance(node, ast.Constant):
            return node.value
        return pd.to_numeric(df[node.id], errors="coerce")

    return run(tree.body if isinstance(tree, ast.Expression) else tree)
