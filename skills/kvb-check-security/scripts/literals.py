from __future__ import annotations

import ast
import operator
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

COUNTS = {ast.Mult: operator.mul, ast.Add: operator.add, ast.Sub: operator.sub}


def counted(node: ast.BinOp) -> int:
    """Returns:
        the value of an integer product, sum or difference; raises
        ValueError for one of anything else.
    """
    left, right = literal(node.left), literal(node.right)
    if type(left) is not int or type(right) is not int:
        raise ValueError("not an integer")
    return next(done(left, right) for kind, done in COUNTS.items() if isinstance(node.op, kind))


def factory_of(node: ast.expr | None) -> ast.expr | None:
    """Returns:
        what the default_factory lambda of a field gives, else node itself.
    """
    given = [word.value for word in node.keywords if word.arg == "default_factory"] if isinstance(node, ast.Call) else []
    return given[0].body if given and isinstance(given[0], ast.Lambda) else node


def literal(node: ast.expr | None) -> object:
    """Returns:
        the value of a literal, of an integer product, sum or difference, or of
        a field's default_factory lambda; raises ValueError for anything else.
    """
    if isinstance(node, ast.BinOp) and isinstance(node.op, tuple(COUNTS)):
        return counted(node)
    given = factory_of(node)
    if given is not node:
        return literal(given)
    if node is None:
        raise ValueError("assigned more than once or not at all")
    return ast.literal_eval(node)


def named(node: ast.AST) -> str | None:
    """Returns:
        the one name an assignment gives a value, None for anything else.
    """
    target = node.targets[0] if isinstance(node, ast.Assign) and len(node.targets) == 1 else None
    target = node.target if isinstance(node, ast.AnnAssign) and node.value else target
    return target.id if isinstance(target, ast.Name) else None


def fits(value: object, kind: type) -> bool:
    return type(value) is kind and (kind not in (str, int) or bool(value))


def assigned(path: Path, names: dict[str, type]) -> dict[str, object]:
    """Returns:
        the value of each name assigned exactly once in the module at path,
        checked against its type; raises ValueError for any other.
    """
    found = {}
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        name = named(node)
        if name in names:
            found[name] = None if name in found else node.value
    values = {name: literal(found.get(name)) for name in names}
    if not all(fits(values[name], kind) for name, kind in names.items()):
        raise ValueError("a rule of an unexpected shape")
    return values
