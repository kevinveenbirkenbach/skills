from __future__ import annotations

import hashlib
import re
from pathlib import Path

from .payloads import words_of

SUDO = re.compile(r"\bsudo\b")
PIN = "--pin"
END = "--"


def pins_of(command: str) -> list[tuple[str, str]]:
    """Returns:
        The (path, sha256) pairs of the --pin options a pins.py run command
        lists before its -- separator, [] for a command without any.
    """
    words = words_of(command)
    head = words[: words.index(END)] if END in words else []
    return [(head[at + 1], head[at + 2]) for at in range(len(head) - 2) if head[at] == PIN]


def pin_runs_sudo(path: str, digest: str) -> bool:
    """Returns:
        True when the pinned file holds the word sudo, cannot be read or no
        longer has the sha256 the pin names: an unverifiable file counts as
        risky, never as safe.
    """
    try:
        data = Path(path).read_bytes()
    except OSError:
        return True
    return hashlib.sha256(data).hexdigest() != digest or bool(SUDO.search(data.decode("utf-8", "replace")))


def runs_sudo(command: str) -> bool:
    """Args:
        command: the command of an operator row.

    Returns:
        Whether the word sudo stands in the command or in a file it pins
        (392 decision 3).
    """
    return bool(SUDO.search(command)) or any(pin_runs_sudo(path, digest) for path, digest in pins_of(command))


def hands_sudo(choices: list[dict]) -> bool:
    """Args:
        choices: the options of a question, or a review, each with the
            handover its approval adds, None or no such key for none.

    Returns:
        Whether one of these rows runs sudo.
    """
    return any(runs_sudo(one["handover"]["command"]) for one in choices if one.get("handover"))
