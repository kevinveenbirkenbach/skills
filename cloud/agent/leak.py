"""No text of this agent leaves with a key or personal data in it."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import door

PART = Path("kvb-check-leaks") / "scripts" / "public_text.py"
FOLDERS = (Path(__file__).resolve().parents[2] / "skills", Path.home() / ".claude" / "skills")


def checked(text: str) -> None:
    """Raises:
        door.Refused: the text holds what strangers may not read, named by
            its place and never shown, or nobody can look for it.
    """
    there = [folder / PART for folder in FOLDERS if (folder / PART).is_file()]
    if not there:
        raise door.Refused(f"{FOLDERS[1] / PART} is missing, so nobody can look for keys in your text: load the skills first")
    spec = importlib.util.spec_from_file_location("cloud_agent_public_text", there[0])
    known = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(known)
    found = known.leaks(text)
    if found:
        raise door.Refused(f"everybody can read your text there, and it holds something they may not: {'; '.join(found)}; leave it out")
