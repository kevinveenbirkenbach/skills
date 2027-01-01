"""The block every task text of a cloud agent carries (requirement 532)."""

from __future__ import annotations

import re
from pathlib import Path

HEADING = "Reuse before you build"
PART = re.compile(rf"^## {HEADING}$(.*?)(?=^## |\Z)", re.MULTILINE | re.DOTALL)
POINT = re.compile(r"^- ", re.MULTILINE)


def points_of(rules: Path) -> list[str]:
    """Args:
        rules: cloud/CLAUDE.md of a checkout of the skills.

    Returns:
        The points of the block, each as one line.

    Raises:
        ValueError: the page holds no such block.
    """
    part = PART.search(rules.read_text(encoding="utf-8"))
    points = [" ".join(point.split()) for point in POINT.split(part[1])[1:]] if part else []
    if not points:
        raise ValueError(f"{rules} holds no part '## {HEADING}' with its points; take cloud/CLAUDE.md of a checkout of the skills")
    return points


def missing_in(text: str, points: list[str]) -> list[str]:
    """Returns:
        Every point the text does not hold word for word, wherever its lines
        break.
    """
    said = " ".join(text.split())
    return [point for point in points if point not in said]


def with_block(text: str, points: list[str]) -> str:
    """Returns:
        The text with the block below it, once.
    """
    return text if not missing_in(text, points) else "\n".join((text, "", f"{HEADING}:", *(f"- {point}" for point in points)))
