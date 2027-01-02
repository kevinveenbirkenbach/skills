"""What client/matrix.py tells of a channel's messages (374) and of who is in a mirrored room (373)."""

from __future__ import annotations

import re
import time

from .channelbook import MATRIX
from .channels import checked_members
from .errors import ToolError
from .fields import REASON_LIMIT, expect
from .records import epoch
from .signed import channelitems, matrix_shapes
from .threads import DELIVERED, READ, SENT, Answer

ANSWERS = "answers"
ANSWERS_LIMIT = 8
RECEIPTS_LIMIT = 500
RECEIPT_KEYS = {"user", "room", "event", "ts"}
EVENT = re.compile(r"\$[^\x00-\x20\x7f]{1,254}")


def an_event(raw: object) -> bool:
    return isinstance(raw, str) and EVENT.fullmatch(raw) is not None


def checked_receipt(raw: object) -> dict | None:
    """Args:
        raw: one read receipt as the host client posts it: {user, room,
            event, ts}.

    Returns:
        It, or None for a malformed one.
    """
    if not isinstance(raw, dict) or set(raw) != RECEIPT_KEYS or not matrix_shapes.matrix_user(raw["user"]) or not an_event(raw["event"]) or epoch(raw["ts"]) is None:
        return None
    return raw


def read_before(records: list[dict], event: str) -> list[dict]:
    """Args:
        records: the Matrix messages from and to one person.
        event: the event their receipt names.

    Returns:
        The messages to them that were there when that event was: itself and
        those sent before it. None for an event the hub never saw: it cannot
        tell whether a message came before or after it.
    """
    at = next((record["finished"] if "finished" in record else record["created_ts"] for record in records if record.get("event") == event), None)
    return [] if at is None else [record for record in records if record["direction"] == "out" and record.get("event") and record["finished"] <= at]


class MatrixThreads:
    def mirrored_rooms(self) -> list[str]:
        return sorted({row["target"] for row in self.channel_book.sources().values() if row["source"] == channelitems.MATRIX})

    def matrix_told(self, record: dict) -> None:
        """Args:
            record: the message as the host client reported it. A homeserver
                that took it answers with the event, which is what Matrix
                knows as delivered. Only such a one gets a mark; one that may
                have gone out says so.
        """
        sent = record["status"] == "sent"
        if self.threads.told(record["id"], MATRIX, record["event"], "" if sent else record["output"] or record["status"]) is None:
            return
        if sent:
            self.threads.marked(record["id"], MATRIX, SENT, record["started"])
            self.threads.marked(record["id"], MATRIX, DELIVERED, record["finished"])

    def matrix_receipts(self, payload: dict) -> dict:
        """Args:
            payload: {"receipts"}: the read receipts the host client's /sync
                found in the direct rooms of people.

        Returns:
            {"read"}: how many messages of a thread a receipt covers. One of
            a user a message did not go to marks nothing.
        """
        expect(payload, ("receipts",))
        raw = payload["receipts"]
        if not isinstance(raw, list) or len(raw) > RECEIPTS_LIMIT:
            raise ToolError(f"receipts must be a list of at most {RECEIPTS_LIMIT}")
        read, now = 0, time.time()
        for receipt in filter(None, map(checked_receipt, raw)):
            for record in read_before(self.matrix_sent(receipt["user"]), receipt["event"]):
                read += self.threads.marked(record["id"], MATRIX, READ, now)
        return {"read": read}

    def matrix_sent(self, user: str) -> list[dict]:
        return self.matrix.copied(lambda record: record["user"] == user)

    def matrix_members(self, payload: dict) -> dict:
        """Args:
            payload: {"room", "members"}: who is in a room a circle mirrors,
                or {"room", "problem"}: why the host client cannot read it;
                the members of the last look stay.
        """
        unread = "problem" in payload
        expect(payload, ("room", "problem" if unread else "members"))
        if payload["room"] not in self.mirrored_rooms():
            raise ToolError("room must be one a circle mirrors")
        if unread:
            if not isinstance(payload["problem"], str) or not payload["problem"]:
                raise ToolError("problem must say why the room cannot be read")
            self.channel_book.unread(channelitems.MATRIX, payload["room"], payload["problem"][:REASON_LIMIT])
            return {"members": 0}
        members = checked_members(payload["members"])
        if members is None:
            raise ToolError("members must be a list of {member, name}")
        self.channel_book.mirror(channelitems.MATRIX, payload["room"], members)
        return {"members": len(members)}

    def matrix_answer(self, reply_id: str, reply: dict, person: dict) -> None:
        """Args:
            reply_id: the id the hub keeps the reply under.
            reply: matrixmessages.checked_reply().
            person: the record of who wrote it.
        """
        self.threads.answered(Answer(reply_id, MATRIX, person["id"], person["name"], reply["user"], reply["text"], reply["ts"], False), self.matrix_root(reply), time.time())

    def matrix_root(self, reply: dict) -> str:
        """Returns:
            The thread of the message a reply answers, "" for none the hub
            sent to its writer.
        """
        for event in reply.get(ANSWERS, []):
            row = self.threads.of_event(event)
            if row is not None and row["endpoint"] == reply["user"]:
                return row["thread"]
        return ""
