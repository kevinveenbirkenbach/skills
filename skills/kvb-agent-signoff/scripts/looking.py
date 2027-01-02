"""The look before a window card: what of an agent is still open, written down with what was read."""

from __future__ import annotations

import collections
import hashlib
import json
import time

import holdings
import record

SUFFIX, PAGE = ".look.json", ".md"


def loops(found: dict) -> list[dict]:
    """Returns:
        The loops the agent wrote down and did not take back: no program can
        see those of a session.
    """
    answer = found["answers"]["loops"]
    return [] if answer.casefold() == record.NOTHING else [holdings.line("loop", "answer", answer, [])]


def went(found: dict) -> dict[str, int]:
    """Returns:
        How many lines each new owner confirmed.
    """
    return dict(collections.Counter(holdings.plain(owner["to"]) for owner in found["owners"].values() if "confirmed" in owner))


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def taken(found: dict, seen: holdings.Seen) -> tuple[list[dict], str]:
    """Args:
        found: the record of a finished sign-off.
        seen: everything its agent holds, read now.

    Returns:
        The points still open, and the sha256 of the look. What was read, how
        many lines each source gave and what is open stands beside the record
        afterwards; the hub takes that file only with this sha256.
    """
    left = [*(entry for entry in record.left(found, seen.lines) if holdings.openly(entry)), *loops(found)]
    page = holdings.council.nofollow.read_text(holdings.council.ROOT, record.path_of(found["agent"], PAGE))
    look = {"agent": found["agent"], "session": found["session"], "order": found["order"], "at": time.time(), "finished": found["finished"], "went": went(found), "open": [holdings.key(entry) for entry in left], "read": seen.counts, "page": sha256(page)}
    text = json.dumps(look, indent=1, sort_keys=True) + "\n"
    record.write(record.path_of(found["agent"], SUFFIX), text)
    return left, sha256(text)
