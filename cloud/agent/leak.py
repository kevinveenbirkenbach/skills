"""No text of this agent leaves with a key or personal data in it."""

from __future__ import annotations

import importlib.util
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

import door
import memory

PART = Path("kvb-check-leaks") / "scripts" / "public_text.py"
PLAIN = re.compile(r"[A-Za-z]?[a-z._-]*|.{1,7}")
FOLDERS = (Path(__file__).resolve().parents[2] / "skills", Path.home() / ".claude" / "skills")


def keys_of(address: str) -> set[str]:
    """Returns:
        What of the address for packages lets everybody write there who knows
        it: a login and the parts of the path that are no plain words.
    """
    parts = urlsplit(address)
    return {part for part in (parts.username, parts.password, *parts.path.split("/")) if part and not PLAIN.fullmatch(part)}


def tells_the_folder(text: str) -> bool:
    """Tells whether the text holds a key of the folder for packages of this environment."""
    known = (os.environ.get(memory.UPLOAD), memory.read(memory.SETTINGS).get("upload"))
    return any(key in text for address in known if address for key in keys_of(address))


def checked(text: str) -> None:
    """Raises:
        door.Refused: the text holds what strangers may not read, named by
            its place and never shown, or nobody can look for it.
    """
    if tells_the_folder(text):
        raise door.Refused("your text holds the address for packages, and everybody who knows it can write there; leave it out")
    there = [folder / PART for folder in FOLDERS if (folder / PART).is_file()]
    if not there:
        raise door.Refused(f"{FOLDERS[1] / PART} is missing, so nobody can look for keys in your text: load the skills first")
    spec = importlib.util.spec_from_file_location("cloud_agent_public_text", there[0])
    known = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(known)
    found = known.leaks(text)
    if found:
        raise door.Refused(f"everybody can read your text there, and it holds something they may not: {'; '.join(found)}; leave it out")
