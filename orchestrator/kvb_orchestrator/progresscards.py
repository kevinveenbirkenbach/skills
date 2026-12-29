from __future__ import annotations

from dataclasses import dataclass

from .handover import (
    APPROVAL_EXPIRED,
    DONE,
    HANDED,
    handed_row,
    progress_of,
)
from .records import digest

HANDED_KINDS = ("queued", HANDED, "running", "needs_you", "failed", APPROVAL_EXPIRED)
ROW_FACE = ("ref", "command", "directory", "sha256", "blocked", "declinable", "blocked_by", "cli_since", "not_before", "awaits", "stale", "stale_reason")


def faced_id(face: dict, task: str) -> str:
    """Returns:
        The id of the approved card that fronts the handed row task: the
        face's own; for a multi decision, which hands over a row per picked
        option (414), the face's id and task joined by ":", one card each.
    """
    return f"{face['id']}:{task}" if face.get("multi") else face["id"]


def progress_card(card: dict, job: dict, face: dict | None) -> dict:
    """Args:
        card: the command card of a row a handover added (383).
        job: the row's latest handover job.
        face: the card of the approved review or decided decision that
            handed it over, None when that record is gone.

    Returns:
        The approved card in place of the row's own: face, with the row's
        entry, ref, command and block, so a drop and a needs-you answer act
        on the row, its stamp walking HANDED (APPROVED), running or
        failed, and progress (handover.progress_of()). The row's own card
        unchanged without a face, and once the row is no longer the one
        handed over: another command or directory, or a row added again
        after its job ended, so a face never fronts a row it did not
        approve.
    """
    if face is None or (card["command"], card["directory"]) != (job["command"], job["directory"]) or card["blocked_kind"] not in HANDED_KINDS:
        return card
    progress = progress_of(job)
    kind = HANDED if card["blocked_kind"] == "queued" else card["blocked_kind"]
    blocked = f"Failed: exit {progress['code']}; fix the cause, then Retry under a new passkey signature, or dismiss it" if kind == "failed" else card["blocked"]
    return {**face, **{key: card[key] for key in ROW_FACE}, "id": faced_id(face, job["task"]), "entry": "operator", "blocked": blocked, "blocked_kind": kind, "progress": progress}


def done_card(job: dict, face: dict) -> dict:
    """Returns:
        The approved card of a handover job that ended done and closed its
        row: greyed DONE with its result, until handover.DONE_KEPT passed;
        the page fades it out about three seconds after it shows.
    """
    progress = progress_of(job)
    row = {"ref": job["task"], "command": job["command"], "directory": job["directory"], "sha256": digest(job["command"]), "blocked_by": "", "cli_since": None, "not_before": None, "awaits": [], "stale": False, "stale_reason": ""}
    return {**face, **row, "id": faced_id(face, job["task"]), "entry": "operator", "blocked": f"Done: {progress['result']}", "blocked_kind": DONE, "progress": progress}


def handover_of(review: dict) -> dict | None:
    """Returns:
        The handed_row() the approval of review adds, None for a review
        without a row.
    """
    return handed_row(review["row"], review["id"]) if review.get("row") else None


@dataclass(frozen=True)
class Backdrop:
    """Args:
        names: the sighted agent names.
        claims: the council claims.
        scan: the branch tree.
        labels: the score labels.
    """

    names: list[dict]
    claims: list[dict]
    scan: dict
    labels: dict | None
