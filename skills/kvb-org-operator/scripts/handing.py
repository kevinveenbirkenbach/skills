"""Args:
    The checks operator.py add runs for a row an approved card hands over
    (requirement 383); operator.py loads this file beside itself:
    commit_refusal(), foreign_refusal(), joinable(), marker(),
    stopped_failed().
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

COMMIT_STEP = re.compile(r"approval\.py\s+commit\b")
REVIEW_FLAG = re.compile(r"--review[\s=]+([0-9a-f]{16})\b")
SEPARATE_COMMIT = ("runs approval.py commit: a commit row is never added on its own (383); send the commit card with its row "
                   "(match.py add --repo, or approval.py request --row), and the card's one approval adds and runs it; "
                   "this check reads the command text and its --handover marker only, so it is advisory: the hub's review approval is the bound")
FOREIGN_ROW = ("is an open row, or a failed row added without a handover, with another command or directory: a handover never replaces it, "
               "whoever added it (383); pick another slug")


def stopped_failed(row: dict) -> bool:
    return row.get("status") == "stopped" and isinstance(row.get("failed"), dict)


def handed_commit(command: str, handover: str | None) -> bool:
    """Args:
        command: the row's command.
        handover: --handover, review:<id> when the Orchestrator adds the row
            its approved review hands over (handover.add_args()), else None.

    Returns:
        Whether add may record the row: always for a command running no
        approval.py commit, read as shell words too so quoting hides no
        call; for one that does only with the marker of the one review all
        its --review flags name.
    """
    try:
        words = shlex.split(command)
    except ValueError:
        words = command.split()
    unquoted = " ".join(words)
    calls = any(Path(word).name in ("approval.py", "approval") and "commit" in words[index + 1:] for index, word in enumerate(words))
    if not (calls or COMMIT_STEP.search(command) or COMMIT_STEP.search(unquoted)):
        return True
    kind, _, review = (handover or "").partition(":")
    return kind == "review" and set(REVIEW_FLAG.findall(command)) | set(REVIEW_FLAG.findall(unquoted)) == {review}


def commit_refusal(command: str, handover: str | None) -> str | None:
    """Returns:
        The words that refuse a command running approval.py commit without
        the marker of its review (handed_commit()), None to record it.
    """
    return None if handed_commit(command, handover) else SEPARATE_COMMIT


def blocks_handover(held: dict | None, command: str, directory: str, closed: tuple[str, ...]) -> bool:
    """Args:
        held: the register row of the slug a --handover add names, None for
            none.
        command: the command the add records.
        directory: its --dir.
        closed: the statuses of a finished row.

    Returns:
        Whether the add must refuse it (383): an open or stopped-failed row
        with another command or directory, unless that row is a failed one
        a handover recorded itself, which the next approved card of the
        slug may take over; a row added without a handover stays protected.
    """
    if held is None or (held.get("status") in closed and not stopped_failed(held)):
        return False
    if (held.get("title"), held.get("workdir")) == (command, directory):
        return False
    return not (stopped_failed(held) and held.get("handover"))


def foreign_refusal(held: dict | None, command: str, directory: str, handover: str | None, closed: tuple[str, ...]) -> str | None:
    """Returns:
        FOREIGN_ROW for an add with a handover that blocks_handover(), else
        None; an add without a handover is never refused here.
    """
    return FOREIGN_ROW if handover and blocks_handover(held, command, directory, closed) else None


def joinable(gate: dict, handover: str | None) -> bool:
    """Returns:
        Whether add may join a twin row: never for a gated row or a row an
        approved card hands over.
    """
    return not (gate or handover)


def marker(handover: str | None) -> dict:
    """Returns:
        {"handover": handover} for the register entry of a handed-over row,
        empty for any other.
    """
    return {"handover": handover} if handover else {}
