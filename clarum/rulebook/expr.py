"""A small, safe expression language for rule conditions and derived values.

Syntax is a whitelisted subset of Python expressions, so it is easy for an
LLM to write and trivial to compile. Anything outside the whitelist
(attributes, subscripts, lambdas, arbitrary calls...) is rejected.
"""
from __future__ import annotations

import ast

FUNCTIONS = {
    "days_between": "days_between(a, b): number of days from date a to date b (b - a)",
    "date": "date('YYYY-MM-DD'): a date literal",
    "abs": "abs(x)",
    "min": "min(a, b, ...)",
    "max": "max(a, b, ...)",
    "round": "round(x, n)",
    "len": "len(text_or_list)",
    "lower": "lower(text)",
    "upper": "upper(text)",
    "contains": "contains(text, sub): case-insensitive substring test",
    "is_missing": "is_missing(x): true if the value is empty/missing",
    "year": "year(d)",
    "month": "month(d)",
}

_ALLOWED = (
    ast.Expression, ast.BoolOp, ast.And, ast.Or, ast.UnaryOp, ast.Not, ast.USub, ast.UAdd,
    ast.BinOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod, ast.Compare, ast.Eq, ast.NotEq,
    ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn, ast.Is, ast.IsNot, ast.Call, ast.Name,
    ast.Load, ast.Constant, ast.List, ast.Tuple, ast.IfExp,
)


class ExprError(ValueError):
    pass


def parse(expr: str) -> ast.Expression:
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError as e:
        raise ExprError(f"syntax error in `{expr}`: {e.msg}") from None
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED):
            raise ExprError(f"`{expr}`: construct '{type(node).__name__}' is not allowed")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS:
                fn = getattr(node.func, "id", "?")
                raise ExprError(f"`{expr}`: function '{fn}' is not allowed. Allowed: {', '.join(FUNCTIONS)}")
            if node.keywords:
                raise ExprError(f"`{expr}`: keyword arguments are not allowed")
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float, str, bool, type(None))):
            raise ExprError(f"`{expr}`: constant {node.value!r} is not allowed")
        if isinstance(node, ast.Compare):
            for op, right in zip(node.ops, node.comparators):
                if isinstance(op, (ast.Is, ast.IsNot)) and not (
                    isinstance(right, ast.Constant) and right.value is None
                ):
                    raise ExprError(f"`{expr}`: 'is' may only be used with None")
    return tree


def names(expr: str) -> set[str]:
    """Value names (ids) referenced by an expression."""
    tree = parse(expr)
    called = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call)}
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id not in called}


def _wrap_b(node: ast.AST) -> ast.AST:
    return ast.Call(func=ast.Name(id="_b", ctx=ast.Load()), args=[node], keywords=[])


class _ToPython(ast.NodeTransformer):
    def visit_Call(self, node: ast.Call):
        node.args = [self.visit(a) for a in node.args]
        node.func = ast.Name(id=f"_f_{node.func.id}", ctx=ast.Load())
        return node

    def visit_UnaryOp(self, node: ast.UnaryOp):
        node.operand = self.visit(node.operand)
        if isinstance(node.op, ast.Not):
            return ast.Call(func=ast.Name(id="_not", ctx=ast.Load()), args=[node.operand], keywords=[])
        return node

    def visit_BoolOp(self, node: ast.BoolOp):
        node.values = [_wrap_b(self.visit(v)) for v in node.values]
        return node

    def visit_Compare(self, node: ast.Compare):
        """== and in accept a missing value and answer "no"; < and > refuse it. All of them must refuse, unless None is asked for."""
        sides = [node.left, *node.comparators]
        asks_none = any(isinstance(x, ast.Constant) and x.value is None for x in sides)
        same = any(isinstance(op, (ast.Eq, ast.NotEq, ast.In, ast.NotIn)) for op in node.ops)
        fixed = (ast.Constant, ast.List, ast.Tuple)
        node.left, *node.comparators = [
            ast.Call(func=ast.Name(id="_v", ctx=ast.Load()), args=[self.visit(x)], keywords=[])
            if same and not asks_none and not isinstance(x, fixed) else self.visit(x) for x in sides]
        return node

    def visit_IfExp(self, node: ast.IfExp):
        node.test = _wrap_b(self.visit(node.test))
        node.body, node.orelse = self.visit(node.body), self.visit(node.orelse)
        return node

    def visit_Name(self, node: ast.Name):
        return ast.Call(func=ast.Name(id="V", ctx=ast.Load()), args=[ast.Constant(node.id)], keywords=[])

    def visit_Constant(self, node: ast.Constant):
        if isinstance(node.value, float):  # exact decimal arithmetic for money
            return ast.Call(func=ast.Name(id="Decimal", ctx=ast.Load()), args=[ast.Constant(repr(node.value))], keywords=[])
        return node


def to_python(expr: str) -> str:
    """Compile to a Python expression where names are resolved through V('name')."""
    tree = _ToPython().visit(parse(expr))
    ast.fix_missing_locations(tree)
    return ast.unparse(tree)


def numbers(expr: str) -> set[float]:
    return {float(n.value) for n in ast.walk(parse(expr)) if isinstance(n, ast.Constant) and type(n.value) in (int, float)}


def thresholds(expr: str) -> list[tuple[str | None, object]]:
    """(name, constant) pairs from comparisons, used to generate boundary samples.

    name is None when the constant is compared to a computed value
    (e.g. days_between(a, b) > 30).
    """
    out: list[tuple[str | None, object]] = []
    for node in ast.walk(parse(expr)):
        if not isinstance(node, ast.Compare):
            continue
        sides = [node.left, *node.comparators]
        for a, b in zip(sides, sides[1:]):
            for x, y in ((a, b), (b, a)):
                if isinstance(y, ast.Constant) and y.value is not None and not isinstance(y.value, bool):
                    out.append((x.id if isinstance(x, ast.Name) else None, y.value))
                elif isinstance(y, (ast.List, ast.Tuple)):
                    for elt in y.elts:
                        if isinstance(elt, ast.Constant):
                            out.append((x.id if isinstance(x, ast.Name) else None, elt.value))
                elif isinstance(y, ast.Call) and getattr(y.func, "id", "") == "date" and y.args:
                    arg = y.args[0]
                    if isinstance(arg, ast.Constant):
                        out.append((x.id if isinstance(x, ast.Name) else None, ("date", arg.value)))
    return out
