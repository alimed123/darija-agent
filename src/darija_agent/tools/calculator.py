"""A safe arithmetic evaluator (AST whitelist, no eval)."""

from __future__ import annotations

import ast
import math
import operator
import re
from collections.abc import Callable
from typing import Any, ClassVar

from pydantic import BaseModel, Field

from darija_agent.tools.base import Tool, ToolContext, ToolError

_BINOPS: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY: dict[type[ast.unaryop], Callable[[Any], Any]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}
_FUNCS: dict[str, Callable[..., Any]] = {
    "sqrt": math.sqrt,
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
    "log": math.log,
    "log10": math.log10,
    "sin": math.sin,
    "cos": math.cos,
}
_CONSTS = {"pi": math.pi, "e": math.e}


def _prepare(expr: str) -> str:
    expr = expr.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩×÷^", "0123456789*/^"))
    expr = expr.replace("^", "**")
    expr = re.sub(r"(?<=\d),(?=\d{1,2}\b)", ".", expr)  # decimal comma: 2,5 -> 2.5
    expr = re.sub(r"(?<=\d)\s*[xX]\s*(?=\d|\()", "*", expr)  # 3 x 4
    expr = re.sub(r"(\d+(?:\.\d+)?)\s*%(?!\s*[\d(])", r"(\1/100)", expr)  # 15% -> (15/100)
    return expr


def evaluate(expression: str) -> float | int:
    try:
        tree = ast.parse(_prepare(expression), mode="eval")
    except SyntaxError as exc:
        raise ToolError(f"cannot parse expression {expression!r}") from exc
    value = _eval(tree.body)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ToolError("result is not a number")
    return value


def _eval(node: ast.AST) -> Any:
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ToolError("exponent too large")
        try:
            return _BINOPS[type(node.op)](left, right)
        except ZeroDivisionError as exc:
            raise ToolError("division by zero") from exc
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.Name) and node.id in _CONSTS:
        return _CONSTS[node.id]
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in _FUNCS
        and not node.keywords
    ):
        try:
            return _FUNCS[node.func.id](*(_eval(a) for a in node.args))
        except (ValueError, TypeError) as exc:
            raise ToolError(f"math error: {exc}") from exc
    raise ToolError(f"unsupported expression element: {ast.dump(node)[:60]}")


class CalcArgs(BaseModel):
    expression: str = Field(
        description="Arithmetic expression, e.g. '1500*12', '(250+40)/3', '15% * 8000', 'sqrt(2)'."
    )


class CalculatorTool(Tool[CalcArgs]):
    name: ClassVar[str] = "calculator"
    description: ClassVar[str] = (
        "Evaluate an arithmetic expression exactly. Use it for any calculation instead of "
        "doing math in your head."
    )
    Args = CalcArgs

    async def run(self, args: CalcArgs, ctx: ToolContext) -> dict[str, Any]:
        value = evaluate(args.expression)
        if isinstance(value, float):
            if math.isnan(value) or math.isinf(value):
                raise ToolError("result is not a finite number")
            value = int(value) if value.is_integer() and abs(value) < 1e15 else round(value, 6)
        return {"expression": args.expression, "result": value}
