"""Read JSON fields strictly: a missing, mistyped or unknown field is refused, never guessed."""

from __future__ import annotations

import json
import math
from pathlib import Path


class Refused(Exception):
    pass


def load(path: Path) -> dict:
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise Refused(f"{path}: {error}") from error
    if not isinstance(found, dict):
        raise Refused(f"{path}: a JSON object is needed")
    return found


def need(source: dict, name: str, kind: type, where: str):
    if not isinstance(source, dict) or not isinstance(source.get(name), kind):
        raise Refused(f"{where}: '{name}' is missing or not a {kind.__name__}")
    return source[name]


def text(source: dict, name: str, where: str) -> str:
    found = need(source, name, str, where)
    if not found.strip():
        raise Refused(f"{where}: '{name}' is empty")
    return found


def number(source: dict, name: str, where: str) -> float:
    """Returns:
        The finite number at name, zero or more.
    """
    found = source.get(name) if isinstance(source, dict) else None
    if isinstance(found, bool) or not isinstance(found, (int, float)) or not math.isfinite(found) or found < 0:
        raise Refused(f"{where}: '{name}' must be a finite number, zero or more")
    return found


def positive(source: dict, name: str, where: str) -> float:
    found = number(source, name, where)
    if found == 0:
        raise Refused(f"{where}: '{name}' must be above zero")
    return found


def count(source: dict, name: str, where: str) -> int:
    found = positive(source, name, where)
    if not isinstance(found, int):
        raise Refused(f"{where}: '{name}' must be a whole number")
    return found


def only(source: dict, allowed: tuple[str, ...], where: str) -> None:
    unknown = sorted(set(source) - set(allowed))
    if unknown:
        raise Refused(f"{where}: unknown field {', '.join(unknown)}")
