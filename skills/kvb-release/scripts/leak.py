"""Find the leak check of the kvb-check-leaks skill, beside this skill or below the home."""

from __future__ import annotations

import functools
import importlib.util
from pathlib import Path
from types import ModuleType

CHECK = Path("kvb-check-leaks") / "scripts" / "public_text.py"
SKILLS = (Path(__file__).resolve().parents[2], Path.home() / ".claude" / "skills")


@functools.cache
def check() -> ModuleType:
    """Raises:
        LookupError: it is not installed, so nobody can look.
    """
    there = [folder / CHECK for folder in SKILLS if (folder / CHECK).is_file()]
    if not there:
        raise LookupError(f"{SKILLS[1] / CHECK} is missing, so nobody can look for keys and personal data: load the skills first")
    spec = importlib.util.spec_from_file_location("kvb_release_public_text", there[0])
    known = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(known)
    return known


def leaks(text: str) -> list[str]:
    """Returns:
        The place and kind of what strangers may not read, never the value.
    """
    return check().leaks(text)


def hidden(text: str) -> str:
    """Returns:
        The text with spaces for what strangers may not read, each line as long as before.
    """
    known = check()
    shapes, rows = known.shapes(), []
    for line in text.split("\n"):
        for start, end, _ in known.places(line, shapes):
            line = line[:start] + " " * (end - start) + line[end:]
        rows.append(line)
    return "\n".join(rows)


def kinds(text: str) -> list[str]:
    return list(dict.fromkeys(place.partition(": ")[2] for place in leaks(text)))
