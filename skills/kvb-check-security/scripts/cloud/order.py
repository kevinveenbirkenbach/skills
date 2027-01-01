"""Output:
    The commit an order lets the work of this session start from.

    An agent that hands in a package opens no pull request, so none names its
    base. The one who orders the work writes it into the last line of the
    start text, and the session keeps that text in its transcript. Only a
    message that came from outside counts, neither what the agent says nor
    what a program prints. The transcript is a file of the agent's own
    machine, so the base of an order can only widen the range of a scan:
    span.py always adds the default branch to it.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator
from pathlib import Path

TRANSCRIPTS = "projects/*/*.jsonl"
COMMIT = re.compile(r"[0-9a-f]{40}")
KEYS = {"topic", "repository", "base", "number"}


def parsed(line: str) -> dict:
    """Returns:
        The object of one line of JSON, {} for anything else.
    """
    try:
        found = json.loads(line)
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def texts(record: dict) -> Iterator[str]:
    """Returns:
        The words of a message from outside, none for any other record.
    """
    origin, message = record.get("origin"), record.get("message")
    if record.get("type") != "user" or not isinstance(origin, dict) or origin.get("kind") != "human" or not isinstance(message, dict):
        return
    content = message.get("content")
    for part in content if isinstance(content, list) else [{"type": "text", "text": content}]:
        if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str):
            yield part["text"]


def told(transcript: Path) -> Iterator[dict]:
    with transcript.open(encoding="utf-8", errors="replace") as lines:
        records = [parsed(line) for line in lines if '"human"' in line and "base" in line]
    for record in records:
        for text in texts(record):
            yield from (found for line in text.splitlines() if line.startswith("{") and KEYS <= (found := parsed(line)).keys())


def bases(repository: str) -> list[str]:
    """Args:
        repository: owner/name of the origin.

    Returns:
        The base of every order for the repository this machine got, each
        once; none without an order.
    """
    folder = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    orders = [order for transcript in sorted(folder.glob(TRANSCRIPTS)) for order in told(transcript)]
    named = {str(order["base"]) for order in orders if str(order["repository"]).lower() == repository.lower()}
    return sorted(base for base in named if COMMIT.fullmatch(base))
