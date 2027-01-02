"""What client/mail.py fetches and reports: a channel's mails and the answers to them (373, 374)."""

from __future__ import annotations

import hashlib
import re
import time
from pathlib import Path

from .channelbook import IDENTITY, MAIL
from .clientstatus import end_cut_off, kept_status, status_of
from .errors import Conflict, Missing, ToolError
from .fields import REASON_LIMIT, decode, expect
from .records import epoch
from .signed import channelitems, matrix_shapes, signing
from .threads import DELIVERED, SENT, Answer

MAIL_JOBS = "/api/mail/jobs"
MAIL_CLIENT = re.compile(r"/api/mail/(?:(?P<job>[0-9a-f]{16})/(?P<verb>claim|report)|(?P<name>replies|status))")
MAIL_FILE = "mail.json"
STATUS_FILE = "mail-status.json"
NOT_SET_UP = "Mail is not set up: the host client kvb-orchestrator-mail has not reported a mail server yet"
UNPROVEN = "a mail that says it is from {}"
READ_IT = "Read it at its message: Controls, Circles."
REPLIES_LIMIT = 200
REFERENCES_LIMIT = 50
ENDED = ("sent", "failed", "refused")
REPLY_KEYS = {"address", "message", "references", "text", "ts", "automatic"}


def readable(text: object) -> bool:
    return isinstance(text, str) and bool(text.strip()) and signing.encoding_problem(text, "text") is None


def checked_mail(raw: object) -> dict | None:
    """Args:
        raw: one answer as the host client posts it: {address, message,
            references, text, ts, automatic}, references its In-Reply-To and
            References as a list of Message-IDs, automatic whether a program
            wrote it.

    Returns:
        It, or None for a malformed one.
    """
    if not isinstance(raw, dict) or set(raw) != REPLY_KEYS or not isinstance(raw["automatic"], bool) or not isinstance(raw["references"], list) or len(raw["references"]) > REFERENCES_LIMIT:
        return None
    if not all(map(readable, (raw["address"], raw["message"], raw["text"], *raw["references"]))) or not channelitems.ADDRESS.fullmatch(raw["address"]):
        return None
    if len(raw["text"]) > matrix_shapes.TEXT_LIMIT or epoch(raw["ts"]) is None:
        return None
    return raw


def carried(references: list[str]) -> list[tuple[str, str]]:
    """Returns:
        (thread, reference) of each Message-ID the hub made, the newest
        first. A subject or a text names no thread.
    """
    return [(found[1], found[2]) for reference in reversed(references) if (found := channelitems.CARRIER.fullmatch(reference.strip()))]


class MailMessages:
    def mail_status_file(self) -> Path:
        return self.humans.file.with_name(STATUS_FILE)

    def mail_status(self) -> dict:
        return status_of(self.mail_status_file(), NOT_SET_UP)

    def mail_jobs(self) -> dict:
        """Returns:
            {jobs, addresses}: the mails that wait with item and proof, and
            the addresses of people, from which alone the host client reads
            answers.
        """
        jobs = [{"id": record["id"], "item": record["item"], "proof": record["proof"]} for record in self.mails.listed() if record["status"] == "queued"]
        return {"jobs": jobs, "addresses": sorted(self.mail_holders())}

    def mail_holders(self) -> dict[str, dict]:
        """Returns:
            The record of each person by their address in lower case.
        """
        return {row["value"].lower(): person for person in self.humans.listed() for row in person["identities"] if row["kind"] == IDENTITY[MAIL]}

    def mail_client(self, path: str, body: bytes) -> dict:
        found = MAIL_CLIENT.fullmatch(path)
        payload = decode(body)
        if found["verb"] == "claim":
            return self.mail_claimed(found["job"])
        if found["verb"] == "report":
            return self.mail_reported(found["job"], payload)
        return self.mail_replies(payload) if found["name"] == "replies" else self.mail_kept_status(payload)

    def mail_claimed(self, job: str) -> dict:
        """Returns:
            {"id", "item", "proof", "reference"}: the mail to send and what
            its Message-ID carries.
        """
        record, moved = self.mails.transition(job, "queued", {"status": "running", "started": time.time()})
        if record is None:
            raise Missing(job)
        if not moved:
            raise Conflict({"status": record["status"]})
        return {"id": job, "item": record["item"], "proof": record["proof"], "reference": record["reference"]}

    def mail_reported(self, job: str, payload: dict) -> dict:
        """Args:
            payload: {"status", "output"}: how the mail ended. Its address
                and text leave the record with it. Only one the mail server
                took gets a mark; one that may have gone out says so.
        """
        expect(payload, ("status", "output"))
        if payload["status"] not in ENDED or not isinstance(payload["output"], str):
            raise ToolError(f"status must be one of {', '.join(ENDED)} and output text")
        status, output = payload["status"], payload["output"][:REASON_LIMIT]
        record, moved = self.mails.transition(job, "running", {"status": status, "output": output, "finished": time.time(), "item": None, "proof": None})
        if record is None:
            raise Missing(job)
        if not moved:
            raise Conflict({"status": record["status"]})
        if status == ENDED[0]:
            self.threads.marked(job, MAIL, SENT, record["started"])
            self.threads.marked(job, MAIL, DELIVERED, time.time())
        else:
            self.threads.told(job, MAIL, "", output or status)
        self.log.add({"kind": "channel", "title": f"Mail {status}", "text": READ_IT, "ref": {"person": record["person"], "id": job, "status": status}})
        return {"id": job, "status": status}

    def mail_kept_status(self, payload: dict) -> dict:
        """Args:
            payload: what the host client says of itself at the start of a
                run. A mail an earlier run took and never reported is over by
                then.
        """
        status = kept_status(self.mail_status_file(), payload)
        end_cut_off(self.mails, self.mail_reported)
        return status

    def mail_replies(self, payload: dict) -> dict:
        """Args:
            payload: {"replies"}: mails from the addresses of mail_jobs().

        Returns:
            {"stored"}: how many were new. Each lands in the thread one of its
            references names, when that thread went to its sender by mail.
            All others in the name of one person share one thread, named by
            what the mail says of itself: nothing proved that sender.
        """
        expect(payload, ("replies",))
        raw = payload["replies"]
        if not isinstance(raw, list) or len(raw) > REPLIES_LIMIT:
            raise ToolError(f"replies must be a list of at most {REPLIES_LIMIT}")
        holders, stored = self.mail_holders(), 0
        for reply in filter(None, map(checked_mail, raw)):
            person = holders.get(reply["address"].lower())
            answer_id = hashlib.sha256(reply["message"].encode("utf-8")).hexdigest()[:16]
            if person is None or self.threads.of_reply(answer_id):
                continue
            root = self.mail_thread(reply)
            name = person["name"] if root else UNPROVEN.format(reply["address"])
            answer = Answer(answer_id, MAIL, person["id"], name, reply["address"], reply["text"], reply["ts"], reply["automatic"])
            thread = self.threads.answered(answer, root or self.threads.loose(person["id"], MAIL), time.time())
            self.log.add({"kind": "channel", "title": "A mail came in", "text": READ_IT, "ref": {"person": person["id"], "id": answer_id, "thread": thread}})
            stored += 1
        return {"stored": stored}

    def mail_thread(self, reply: dict) -> str:
        """Returns:
            The thread whose mail the reply answers, "" for none: its sender
            must be who that mail went to.
        """
        for thread, reference in carried(reply["references"]):
            row = self.threads.of_reference(thread, MAIL, reference)
            if row is not None and row["endpoint"].lower() == reply["address"].lower():
                return thread
        return ""
