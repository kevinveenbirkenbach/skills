from __future__ import annotations

from .errors import ToolError
from .records import digest, shown
from .signed import signing

ROW_KEYS = ("slug", "command", "dir", "reason")
CHECK = "manual"
ROW_KIND = "operator"
MARK = "{review}"
PLACEHOLDER = "0" * 16
HANDED = "handed"
APPROVAL_EXPIRED = "approval_expired"
LAPSE_SHOWN = ("", "queued", HANDED)


def row_spec(raw: object) -> dict:
    """Args:
        raw: the row argument of review_request.

    Returns:
        slug, command, dir and reason as given, and check (CHECK unless
        given).

    Raises:
        ToolError for anything but an object of those texts.
    """
    allowed = {*ROW_KEYS, "check"}
    texts = isinstance(raw, dict) and set(raw) <= allowed and all(isinstance(raw.get(key), str) and raw[key].strip() for key in ROW_KEYS)
    if not texts or not isinstance(raw.get("check", CHECK), str):
        raise ToolError("row must be an object of slug, command, dir and reason as text, and optionally check")
    return {**{key: raw[key] for key in ROW_KEYS}, "check": raw.get("check", CHECK)}


def add_args(spec: dict, review_id: str, session: str, sid: str, dry: bool) -> list[str]:
    """Args:
        spec: a row_spec().
        review_id: replaces MARK in its command.
        session: the requesting agent, the row's adder; empty for none.
        sid: that agent's session id, stored as the row's session so its
            outcome reaches the session; empty when the request named none.
        dry: whether operator.py only checks the row.

    Returns:
        The operator.py arguments that add the row, under the queue kind
        ROW_KIND (requirement 279).
    """
    args = ["add", spec["slug"], "--dir", spec["dir"], "--command", spec["command"].replace(MARK, review_id), "--reason", spec["reason"], "--check", spec["check"], "--kind", ROW_KIND]
    return [*args, *(["--session", session] if session else []), *(["--sid", sid] if session and sid else []), *(["--dry-run"] if dry else [])]


def handed_row(review: dict) -> dict:
    """Returns:
        task, command and directory of the row a review with a row_spec()
        hands over, its command naming the review.
    """
    spec = review["row"]
    return {"task": f"operator/{spec['slug']}", "command": spec["command"].replace(MARK, review["id"]), "directory": spec["dir"]}


def handover_item(review: dict) -> dict:
    """Returns:
        The batch item that approves the handed_row() of a review together
        with the review under the same passkey signature; settling it adds
        the row first.
    """
    row = handed_row(review)
    signed = signing.operator_item(row["task"], row["command"], row["directory"])
    return {"kind": "operator", "id": row["task"], "verb": "approve", "label": "", "sha256": digest(row["command"]), "title": shown(row["command"])[:200], "gate": "",
            "signed": signed, "note": None, "handover": review["id"]}


def handed_kind(row: dict, kind: str, approved: set[str]) -> str:
    """Args:
        row: an open operator row.
        kind: its row_blocked_kind().
        approved: the ids of the approved reviews.

    Returns:
        HANDED for a queued row whose verify steps name only approved
        reviews: the approved commit card waiting for its row; else kind.
    """
    reviews = signing.verified_reviews(row["command"])
    return HANDED if kind == "queued" and reviews and set(reviews) <= approved else kind


def lapsed_kind(kind: str, lapsed: list[str]) -> str:
    """Args:
        kind: a row's handed_kind().
        lapsed: the approved reviews its verify steps check whose proof has
            expired (records.linked_status() expired).

    Returns:
        APPROVAL_EXPIRED (172) for a row free to run, queued or handed over
        while one of them has lapsed, since its run would skip it; else
        kind, a running, failed, waiting or CLI only row keeping its own.
    """
    return APPROVAL_EXPIRED if lapsed and kind in LAPSE_SHOWN else kind


def lapsed_words(lapsed: list[str]) -> str:
    """Returns:
        Why a lapsed_kind() row is greyed: the reviews to approve again in
        the hub before it runs.
    """
    return f"Approval expired: re-approve review {', '.join(lapsed)} in the hub, then run the row; a run now skips it."
