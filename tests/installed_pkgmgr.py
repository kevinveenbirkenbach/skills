from __future__ import annotations

import ast
import subprocess
from pathlib import Path

ASK = "import pkgmgr.actions.branch.gc as gc; from pkgmgr.actions.branch.sweep.model import VOLUMES; print(gc.__file__, VOLUMES)"


def is_down(node: ast.AST) -> bool:
    """Returns:
        Whether node is a call of _docker() with a list that holds "down".
    """
    if not isinstance(node, ast.Call) or not node.args or not isinstance(node.args[0], ast.List):
        return False
    name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", None)
    return name == "_docker" and any(isinstance(part, ast.Constant) and part.value == "down" for part in node.args[0].elts)


def word(part: ast.expr, project: str) -> str:
    if isinstance(part, ast.Constant):
        return part.value
    return "-v" if isinstance(part, ast.Starred) else project


def compose_downs(pkgmgr: str, project: str) -> tuple[str, list[list[str]]]:
    """Args:
        pkgmgr: the installed program.
        project: the Compose project to name.

    Returns:
        The mark the program puts before a project whose volumes go, and each
        `docker compose down` its source of branch gc holds, volumes included.
    """
    command = [str(Path(pkgmgr).parent / "python"), "-I", "-c", ASK]
    found = subprocess.run(command, capture_output=True, text=True, timeout=60, check=True)
    place, marked = found.stdout.split()
    sources = [source.read_text(encoding="utf-8") for source in sorted(Path(place).parent.rglob("*.py"))]
    return marked, [["docker", *(word(part, project) for part in node.args[0].elts)] for source in sources for node in ast.walk(ast.parse(source)) if is_down(node)]
