"""Whether the diff a card is approved by is still in the hub (requirement 553)."""

from __future__ import annotations

import functools
from pathlib import Path

from .diffs import DIFF_SUFFIX, bound, bound_diff, stored_diff
from .errors import Missing, ToolError
from .signed import signing

GONE = "Its diff is no longer in the hub: {agent} has to send the card again"
OTHER = "Its stored diff does not fit the hash an approval signs: {agent} has to send the card again"
FAILED = "Its diff could not be drawn ({error}): {agent} has to send the card again"
NOBODY = "its agent"
PARTS = ("sealed_sha256", "files_sha256", "rules_sha256", "parent", "branch", "message")
CHECKED = 512


def drawn_files(review: dict) -> int | None:
    """Returns:
        How many files the diff of a review holds, the one it shipped or the
        one the runner drew for it; None while it has neither.
    """
    shipped = review.get("diff_files")
    return review.get("drawn_files") if shipped is None else shipped


def fits(kind_name: str, diff: list[dict], record: dict) -> bool:
    """Args:
        kind_name: review or ask.
        diff: the stored diff.
        record: the review or ask it belongs to.

    Returns:
        Whether diff is the one the record's diff_sha256 binds, which the
        operator's signature covers.
    """
    if kind_name == "review":
        return bound(diff, record)
    return signing.ask_digest(diff, {name: record.get(name, "") for name in PARTS}) == record["diff_sha256"]


@functools.lru_cache(maxsize=CHECKED)
def checked(folder: Path, kind_name: str, stamp: tuple[int, int, int], fields: tuple[tuple[str, str], ...]) -> bool:
    """Args:
        folder: the hub's page folder.
        kind_name: review or ask.
        stamp: inode, change time and size of the stored diff, so a file that
            changed is read again and an unchanged one is not.
        fields: the texts of its record, sorted.
    """
    record = dict(fields)
    try:
        return fits(kind_name, stored_diff(folder, kind_name, record["id"])["diff"], record)
    except Missing:
        return False


def stored_gap(folder: Path, kind_name: str, record: dict) -> str:
    """Returns:
        GONE or OTHER for a record whose stored diff is missing or not the
        one it binds, "" for one that fits.
    """
    try:
        found = (folder / f"{record['id']}{DIFF_SUFFIX[kind_name]}").stat()
    except FileNotFoundError:
        return GONE
    texts = tuple(sorted((key, value) for key, value in record.items() if isinstance(value, str)))
    return "" if checked(folder, kind_name, (found.st_ino, found.st_ctime_ns, found.st_size), texts) else OTHER


class CardDiffs:
    def diff_gap(self, kind_name: str, record: dict, agent: str) -> str:
        """Args:
            kind_name: review or ask.
            record: the review or ask.
            agent: who sent it, "" when nobody is known.

        Returns:
            Why its card takes no approval: the diff its signature binds left
            the store, or another one lies there, or the runner could not
            draw it; each names agent, who has to send the card again. "" for
            a card whose diff fits, and for one that binds none.
        """
        preview = self.review_preview(record["id"]) if kind_name == "review" else None
        if preview is not None:
            words = FAILED if "error" in preview else ""
            return words.format(error=preview.get("error"), agent=agent or NOBODY)
        if not record.get("diff_sha256") or record.get("raw"):
            return ""
        return stored_gap(self.reviews.pages, kind_name, record).format(agent=agent or NOBODY)

    def waiting_gap(self, review: dict) -> str:
        """Returns:
            diff_gap() of a review that waits, "" for an answered one.
        """
        return self.diff_gap("review", review, review.get("agent", "")) if review["status"] == "pending" else ""

    def shown_diff(self, kind_name: str, item_id: str) -> dict:
        """Returns:
            The diff the list shows for a review or ask: the one Match shows,
            the runner's while it fits, else the stored one.

        Raises:
            Missing for a diff that left the store or is not the one the
            item binds.
        """
        if kind_name == "review" and (review := self.reviews.get(item_id)) is not None:
            preview = self.review_preview(item_id) or {}
            return {"kind": kind_name, "id": item_id, "diff": preview["diff"]} if "diff" in preview else bound_diff(self.reviews.pages, review)
        ask = self.asks.get(item_id) if kind_name == "ask" else None
        if ask is not None and self.diff_gap("ask", ask, ""):
            raise Missing(item_id)
        return stored_diff(self.reviews.pages, kind_name, item_id)

    def drawn(self, kind_name: str, record: dict) -> None:
        """Raises:
            ToolError with diff_gap() for a review or ask whose diff the hub
            cannot show any more, before its approval is taken.
        """
        why = self.diff_gap(kind_name, record, record.get("agent", "") if kind_name == "review" else "")
        if why:
            raise ToolError(f"no approval without the diff it signs. {why}")
