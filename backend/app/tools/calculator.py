"""Calculator: arithmetic over numbers only. Parsed with ast; no names, calls or attribute access are evaluated."""

import ast
import operator
from typing import Any

from .base import ToolContext, ToolError, ToolSpec

SPEC = ToolSpec(
    name="calculator",
    description="Evaluate +, -, *, / and parentheses over numeric literals.",
    required_role="reader",
    schema_hint={"expression": "string, max 100 characters"},
)
_OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def _evaluate(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _evaluate(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
        return _OPERATORS[type(node.op)](_evaluate(node.left), _evaluate(node.right))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_evaluate(node.operand)
    raise ToolError("INVALID_ARGUMENT", "Only numbers and + - * / are allowed")


async def run(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    expression = arguments.get("expression")
    if not isinstance(expression, str) or not expression or len(expression) > 100:
        raise ToolError("INVALID_ARGUMENT", "expression must be a string of 1 to 100 characters")
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ToolError("INVALID_ARGUMENT", "expression is not valid arithmetic") from exc
    value = _evaluate(tree)
    return {"value": round(value, 6)}
