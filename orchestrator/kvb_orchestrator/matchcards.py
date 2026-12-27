from __future__ import annotations

import functools
import time
from collections.abc import Callable
from dataclasses import dataclass

SHOWN_ONLY = ("patch", "content")
BUILD_FAILED = "build_failed"
DECK_REUSE = 30.0


@dataclass
class MatchWatch:
    """Args:
        polled: when a browser last read /api/match, in epoch seconds; None
            before the first read since the hub started.
        served: the cards the last /api/match read built, which the diff
            reads of its cards reuse for DECK_REUSE seconds instead of
            building the whole deck once per card.
        served_at: when served was built, in monotonic seconds.
    """

    polled: float | None = None
    served: list[dict] | None = None
    served_at: float = 0.0

    def serve(self, cards: list[dict]) -> list[dict]:
        self.served, self.served_at = cards, time.monotonic()
        return cards

    def recent(self, card_id: str) -> dict | None:
        """Returns:
            The card card_id of served while it is at most DECK_REUSE
            seconds old, else None; the browser keeps its text only while
            its hash and files are those of the card it listed.
        """
        if self.served is None or time.monotonic() - self.served_at > DECK_REUSE:
            return None
        return next((card for card in self.served if card["id"] == card_id), None)


def error_card(card_id: str, kind: str, ref: str, error: Exception) -> dict:
    """Returns:
        The card of a record whose build raised: greyed with blocked_kind
        BUILD_FAILED and the exception named in its title and block, no
        files, and a hash no release can sign.
    """
    why = f"the hub could not build this card: {type(error).__name__}: {error}"[:300]
    return {
        "id": card_id, "kind": kind, "ref": ref, "agent": "", "born": None, "created_ts": None, "repo": "", "branch": "", "worktree": "", "title": f"Card {card_id} failed to build",
        "score": "", "metrics": [], "gate": "", "hash": BUILD_FAILED, "live_hash": BUILD_FAILED, "stale": False, "stale_reason": "", "files": [], "folds": {}, "verdicts": {}, "hunks": {},
        "command": "", "directory": "", "reason": why, "blocked": why, "blocked_kind": BUILD_FAILED,
    }


def isolated(ident: Callable[[dict], tuple[str, str, str]]) -> Callable:
    """Args:
        ident: from the record a per-card build takes first to its (card id,
            kind, ref).

    Returns:
        A decorator of that build: an exception inside it yields
        error_card() for that one record, so every other card of
        match_cards() still shows.
    """

    def wrap(build: Callable) -> Callable:
        @functools.wraps(build)
        def guarded(self: object, record: dict, *args: object) -> dict:
            try:
                return build(self, record, *args)
            except Exception as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; one broken record becomes an error card, every other card still shows
                return error_card(*ident(record), error)

        return guarded

    return wrap


def listed_card(card: dict) -> dict:
    """Returns:
        The card as /api/match lists it: its files and its pull requests'
        files without SHOWN_ONLY text, which match_diff() serves once the
        card is shown.
    """
    def bare(entries: list) -> list:
        return [{key: value for key, value in entry.items() if key not in SHOWN_ONLY} for entry in entries]

    shown = {"files": bare(card["files"])} if isinstance(card.get("files"), list) else {}
    if isinstance(card.get("pr_diffs"), list):
        shown["pr_diffs"] = [{**diff, "files": bare(diff["files"])} for diff in card["pr_diffs"]]
    return {**card, **shown}
