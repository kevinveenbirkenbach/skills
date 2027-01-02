"""What client/matrix.py reads in rooms: who is in a mirrored one (373) and who read a message (374)."""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterator
from pathlib import Path

import channelitems
import matrix_jobs
import signing
import verifier

MEMBERS_LIMIT = 1000
NAME_LIMIT = 80
RECEIPTS_LIMIT = 200
RECEIPT = "m.receipt"
LATEST = 10**14
ERRCODE = re.compile(r"M_[A-Z_]{1,57}")
NO_ROOM = "the item maps no Matrix room"
NOT_IN = "{}; invite the Matrix account of the laptop into this room and let it join"
AGAIN = "{}; the laptop tries again every few minutes"
MAYBE = "the message may have gone out: ask its recipient before you send it again ({})"
UNSIGNED = "{}; map the circle again"
LEFT_OUT = "matrix: the hub did not take the event {} (HTTP {}), it is left out; read it in your Matrix client"


class MatrixError(Exception):
    """Args:
        words: the method, the path and what went wrong, never the token.
        status: the HTTP status of the homeserver, 0 without an answer.
    """

    def __init__(self, words: str, status: int) -> None:
        super().__init__(words)
        self.status = status


def errcode_of(answer: object) -> str:
    """Returns:
        The errcode of a homeserver's answer, or that it has none the
        Matrix specification could hold: its own words can repeat a token.
    """
    code = answer.get("errcode") if isinstance(answer, dict) else None
    return code if isinstance(code, str) and ERRCODE.fullmatch(code) else "without a Matrix errcode"


def unread(error: MatrixError) -> str:
    """Returns:
        Why a room cannot be read and what ends that.
    """
    return (NOT_IN if error.status in (403, 404) else AGAIN).format(error)


def unsent(error: MatrixError) -> MatrixError:
    """Returns:
        error as it is when the homeserver refused the message, else with
        the words that it may have gone out.
    """
    return error if 400 <= error.status < 500 else MatrixError(MAYBE.format(error), error.status)


def fields(raw: object, name: str) -> dict:
    """Returns:
        The object raw holds under name, {} for anything else.
    """
    found = raw.get(name) if isinstance(raw, dict) else None
    return found if isinstance(found, dict) else {}


def rows(raw: dict, name: str) -> list[dict]:
    found = raw.get(name)
    return [row for row in found if isinstance(row, dict)] if isinstance(found, list) else []


def moment(stamp: object) -> bool:
    """Returns:
        Whether stamp is a time in milliseconds the hub can keep: the
        homeserver passes on what the other side wrote.
    """
    return isinstance(stamp, int) and 0 < stamp < LATEST


def left_out(row: dict, status: int) -> None:
    print(LEFT_OUT.format(row["event"], status), file=sys.stderr)


def read_marks(data: dict) -> Iterator[tuple[str, str, int]]:
    """Args:
        data: what one room holds in the answer of /sync.

    Yields:
        (event, user, milliseconds) per public read receipt.
    """
    for event in rows(fields(data, "ephemeral"), "events"):
        if event.get("type") == RECEIPT:
            for read, kinds in fields(event, "content").items():
                marks = fields(kinds, "m.read")
                yield from ((read, user, fields(marks, user)["ts"]) for user in marks if moment(fields(marks, user).get("ts")))


def receipts(sync: dict, people: set[str], direct: dict[str, list[str]]) -> list[dict]:
    """Returns:
        {user, room, event, ts} per read receipt of a person in their direct
        room, ts in epoch seconds, at most RECEIPTS_LIMIT. A private receipt
        stays private.
    """
    found = []
    for room, data in fields(fields(sync, "rooms"), "join").items():
        mine = {user for user in people if room in direct.get(user, [])}
        found += [{"user": user, "room": room, "event": event, "ts": ts / 1000} for event, user, ts in read_marks(data) if user in mine]
    return found[:RECEIPTS_LIMIT]


def members(joined: dict) -> list[dict]:
    """Args:
        joined: what the homeserver says of a room's members, by their id.

    Returns:
        {member, name} of each, sorted by their id.
    """
    return [{"member": user, "name": str(fields(joined, user).get("display_name") or user)[:NAME_LIMIT]} for user in sorted(joined)[:MEMBERS_LIMIT] if matrix_jobs.matrix_user(user)]


def known(state: Path) -> set[str]:
    try:
        found = json.loads(state.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return {mark for mark in found["rooms"] if isinstance(mark, str)} if isinstance(found, dict) and isinstance(found.get("rooms"), list) else set()


def granted(row: dict, before: set[str], trust: verifier.Trust, now: float) -> tuple[str, str]:
    """Args:
        row: {"item", "proof"} of one mapping as the hub holds it.
        before: the mappings checked in an earlier run; a signature counts
            once, and within signing.LIFETIME.

    Returns:
        (the hash of the mapping, its room).

    Raises:
        signing.Refused: the item maps no circle to a Matrix room, or no
            pinned key signed it.
    """
    item = row.get("item")
    problem = channelitems.problem(item)
    if problem or item["kind"] != channelitems.SOURCE_KIND or item["source"] != channelitems.MATRIX:
        raise signing.Refused(problem or NO_ROOM)
    mark = signing.item_hash(item)
    if mark not in before:
        verifier.check(row.get("proof"), item, "", trust, now)
    return mark, item["target"]


def mirrored(listed: dict, state: Path, trust: verifier.Trust, now: float) -> dict[str, str]:
    """Args:
        listed: what the hub offers, with the mappings it holds under rooms.
        state: the mappings this client found signed, out of the hub's reach.

    Returns:
        {room: ""} of each whose members go to the hub, only those of a
        mapping the operator signed, and {room: why} of each other one. A
        mapping the hub no longer holds is forgotten.
    """
    before, found, refused = known(state), {}, {}
    for row in rows(listed, "rooms"):
        try:
            mark, room = granted(row, before, trust, now)
        except (signing.Refused, OSError) as error:
            refused[str(fields(row, "item").get("target"))] = UNSIGNED.format(error)
            continue
        found[mark] = room
    if set(found) != before:
        verifier.write_private(state, {"rooms": sorted(found)})
    return {**refused, **dict.fromkeys(sorted(found.values()), "")}
