"""Foreign text for merge_routine.py: one line, no markdown, no link (requirement 433)."""

from __future__ import annotations

import importlib.util
import re
import unicodedata
from pathlib import Path
from types import ModuleType

SKILLS = Path(__file__).resolve().parents[2]
KEPT = 200
MARKUP = re.compile(r"[*`~<>\[\]|\\!#@&]+")
LOOSE_UNDERSCORE = re.compile(r"(?<!\w)_+|_+(?!\w)")
LINK = re.compile(r"\b[a-z][a-z0-9+.-]*:/+|\bwww\.", re.IGNORECASE)
SPACES = re.compile(r"\s+")
FILLERS = "\u115f\u1160\u3164\uffa0"
NO_LETTER = re.compile(r"[^a-z0-9]+")


def load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_routine_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


TRACK = load("track", SKILLS / "kvb-ci-observe" / "scripts" / "track.py")


def one_line(text: str) -> str:
    """Returns:
        text on one line without control characters and with every credential
        shape of track.py masked, at most KEPT characters.
    """
    return SPACES.sub(" ", TRACK.masked(text)).strip()[:KEPT]


def shown(text: str) -> str:
    """Returns:
        text without combining marks, variation selectors and fillers: the
        hub refuses a card with a character no prompt shows as itself.
    """
    return "".join(char for char in unicodedata.normalize("NFC", text) if unicodedata.category(char)[0] not in "MC" and char not in FILLERS)


def plain(text: str) -> str:
    """Returns:
        shown() of one_line() without a character that opens markdown, a
        mention or a link.
    """
    return SPACES.sub(" ", LOOSE_UNDERSCORE.sub(" ", MARKUP.sub(" ", LINK.sub("", shown(one_line(text)))))).strip()


def code(text: str) -> str:
    """Returns:
        one_line() as a markdown code span that nothing in it can close.
    """
    line = one_line(text).replace("`", chr(39))
    return f"`{line}`" if line else "`-`"


def squeezed(text: str) -> str:
    """Returns:
        text in lower case with nothing but letters and digits, so a job
        named `🐳 Bridgy·Fed#0` compares with the role web-app-bridgy-fed.
    """
    return NO_LETTER.sub("", text.lower())
