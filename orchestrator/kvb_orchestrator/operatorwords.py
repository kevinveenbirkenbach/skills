"""Which questions of a cloud agent only the operator answers (requirement 464)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from .cardrules import plain

THINGS = json.loads(Path(__file__).with_name("operator-words.json").read_text(encoding="utf-8"))
ASKS = {what: re.compile(rf"(?<![\w-])(?:{'|'.join(words)})(?![\w-])", re.IGNORECASE) for what, words in THINGS.items()}


def asks_for(text: str) -> str:
    """Args:
        text: the question of a cloud agent, title and words, English or
            German.

    Returns:
        What it asks for that no line may give: a key or an access, a right,
        another repository, another goal or the word of the operator; "" for
        a question the line answers.
    """
    return next((what for what, pattern in ASKS.items() if pattern.search(plain(text))), "")
