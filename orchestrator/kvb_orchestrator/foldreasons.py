"""
Returns:
    LISTED: templates/fold-reasons.json: marks, audited, reasons (one fixed
        text per reason) and aliases (DiffModes.fold() reasons that stand
        for one of them).
    REASONS: the reason texts by reason.
    AUDITED: the reasons whose fold the operator saw or signed, marked 🧾.
    NOTE_REASONS: the reason of each note a diff entry ships without its
        patch, or with a patch that names foreign code.
    EMITTED: every reason diff_reason() and payload_reason() can give.
    FILE_KIND: the audit kind of a decided file's row.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .signed import imageparts, limits

LISTED = json.loads((Path(__file__).resolve().parent.parent / "templates" / "fold-reasons.json").read_text(encoding="utf-8"))
REASONS = LISTED["reasons"]
AUDITED = tuple(LISTED["audited"])
BINARY = "binary"
UNSHOWN = "unshown"
CHECKOUT = "checkout"
RULE = "rule"
SIZE = "size"
STEPS = "steps"
NOTE_REASONS = {
    limits.OVER_DIFF: SIZE,
    limits.OVER_BLOB: SIZE,
    limits.DENIED: RULE,
    limits.WITHHELD: RULE,
    limits.EXTERNAL: "external",
    limits.GITLINK_NOTE: "submodule",
}
PAYLOAD_REASONS = (CHECKOUT, RULE, SIZE, BINARY, STEPS)
EMITTED = tuple(dict.fromkeys((*NOTE_REASONS.values(), BINARY, UNSHOWN, *PAYLOAD_REASONS)))
FILE_KIND = "file.decided"
EXECUTABLE = "=> 100755"


def text_of(reason: str) -> str:
    """Returns:
        The fixed text of a reason of REASONS; KeyError for any other, so a
        file never closes without its text.
    """
    return REASONS[reason]


def diff_reason(entry: dict) -> str:
    """Args:
        entry: a checked diff entry (diffs.DIFF_KEYS).

    Returns:
        Why the hub ships it closed: binary for an opaque file no browser
        shows as a picture (336), the NOTE_REASONS reason of its note,
        unshown for a file without a patch whose mode does not turn
        executable; "" for a file that opens.
    """
    if entry["status"] == "B":
        return "" if imageparts.shows(entry["path"]) else BINARY
    if entry["note"] in NOTE_REASONS:
        return NOTE_REASONS[entry["note"]]
    if not entry["patch"] and not entry["mode"].endswith(EXECUTABLE):
        return UNSHOWN
    return ""


def payload_reason(entry: dict) -> str:
    """Args:
        entry: a payload file of a command card (scriptpins.pages()).

    Returns:
        "" for a file read or a pinned one that differs or is missing, else
        the why it was refused with; unshown for an entry a snapshot kept
        from before the why was recorded.
    """
    if entry["state"] == "read":
        return ""
    return entry.get("why", UNSHOWN)


def file_digest(entry: dict) -> str:
    """Returns:
        The sha256 a diff entry's audit rows are kept under: over its path,
        status, mode, patch and note, and a moved one's from, so the same
        change on any card finds the same rows.
    """
    moved = [entry["from"]] if "from" in entry else []
    return hashlib.sha256(json.dumps([entry["path"], entry["status"], entry["mode"], entry["patch"], entry["note"], *moved], ensure_ascii=False).encode("utf-8")).hexdigest()


def file_item(digest: str) -> str:
    return f"file:{digest}"


def diff_folds(diff: list[dict] | None) -> dict[str, dict]:
    """Returns:
        Per path of the diff {reason, digest}: diff_reason() and
        file_digest().
    """
    return {entry["path"]: {"reason": diff_reason(entry), "digest": file_digest(entry)} for entry in diff or []}


def payload_folds(files: list[dict]) -> dict[str, dict]:
    """Returns:
        Per payload file path {reason, digest}: payload_reason(), and no
        digest, since no grant decides a payload file on its own.
    """
    return {entry["path"]: {"reason": payload_reason(entry), "digest": ""} for entry in files}
