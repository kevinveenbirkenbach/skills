"""The log of one start of a cloud agent, read and written without following a link (requirement 480)."""

from __future__ import annotations

import contextlib
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO

import cloud_door as door

SESSION = re.compile(r"https://claude\.ai/code/(?:session|cse)_[A-Za-z0-9]{8,64}(?![A-Za-z0-9_-])")
NOTE_LINES = 30
NOTE_CHARS = 300
NOTE = re.compile(r"github|installation|bundle|\[error\]", re.IGNORECASE)
PRIVATE = re.compile(r"(?:gh[a-z]_|github_pat_|sk-ant-|bearer\s+)\S+|[\w.+-]+@[\w.-]+|(?=[A-Za-z_-]*[0-9])[A-Za-z0-9_-]{20,}", re.IGNORECASE)


def begun(log: Path, account: str, lane: dict[str, str]) -> None:
    """Begins a start log anew with the line cloudstat.py reads."""
    at = datetime.now(UTC).isoformat(sep=" ", timespec="seconds")
    door.nofollow().replace(log.parents[1], log, f'Script started on {at} [ACCOUNT="{account}" MODEL="{lane["model"]}" EFFORT="{lane["effort"]}"]\n', 0o600)


def opened(log: Path) -> BinaryIO:
    """Returns:
        log, begun() before, to append to; whatever takes its place later
        gets nothing.
    """
    return open(door.nofollow().open_below(log.parents[1], log, os.O_WRONLY | os.O_APPEND, 0), "ab", buffering=0)


def kept(log: BinaryIO, data: bytes) -> None:
    """Appends data as far as the disk takes it: a session that runs counts without its log."""
    with contextlib.suppress(OSError):
        log.write(data)


def session_in(log: Path) -> str:
    """Returns:
        The session address a start log holds, "" without one.

    Raises:
        OSError: a link, a pipe or a folder nobody can read is in its place.
    """
    try:
        found = SESSION.search(door.nofollow().read_text(log.parents[1], log))
    except FileNotFoundError:
        return ""
    return found.group(0) if found else ""


def public(line: str) -> str:
    """Returns:
        The start of line, without tokens, ids and addresses.
    """
    return PRIVATE.sub("<hidden>", line)[:NOTE_CHARS]


def notes_of(debug: Path) -> str:
    """Returns:
        The last lines of Claude's debug file on GitHub, the upload and
        errors, as public() shows them.
    """
    try:
        lines = debug.read_text(encoding="utf-8", errors="replace").splitlines() if debug.is_file() else []
    except OSError:
        lines = []
    return "".join(f"{public(line)}\n" for line in [line for line in lines if NOTE.search(line)][-NOTE_LINES:])
