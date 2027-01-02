from __future__ import annotations

import contextlib
import hashlib
import re
import time
from pathlib import Path

from .channelbook import MATRIX
from .clientfacts import RECORD_ID
from .clientstatus import end_cut_off, kept_status, status_of
from .errors import Conflict, Missing, ToolError
from .fields import REASON_LIMIT, decode, expect
from .matrixthreads import ANSWERS, ANSWERS_LIMIT, MatrixThreads, an_event
from .peopleitems import NODE, shapes
from .records import epoch
from .signed import signing
from .transcripts import STREAM_CUT

STATUS_FILE = "matrix-status.json"
NOT_SET_UP = "Matrix is not set up: the host client kvb-orchestrator-matrix has not reported a keyring token yet"
OUT, IN = "out", "in"
REPORTED = ("sent", "failed", "refused")
REPLIES_LIMIT = 200
ROOM = re.compile(r"![^\x00-\x20\x7f]{1,254}")
MATRIX_CLIENT = re.compile(r"/api/matrix/(?:(?P<job>[0-9a-f]{16})/(?P<verb>claim|report)|(?P<name>replies|status|receipts|members))")


def reply_shaped(room: object, event: object, text: object) -> bool:
    """Returns:
        Whether a reply names a Matrix room and event and holds text within
        TEXT_LIMIT.
    """
    return (isinstance(room, str) and ROOM.fullmatch(room) is not None and an_event(event)
            and isinstance(text, str) and bool(text.strip()) and len(text) <= shapes.TEXT_LIMIT)


def checked_reply(raw: object, people: dict[str, dict]) -> dict | None:
    """Args:
        raw: one reply as the host client posts it: {user, room, event,
            text, ts} and, for an answer to other events, answers: their ids.
        people: the person records by Matrix id.

    Returns:
        The reply with its person, without the answered events that are no
        event ids: the writer's own client names them. None for a malformed
        one or one from a Matrix id no record names.
    """
    if not isinstance(raw, dict) or set(raw) - {ANSWERS} != {"user", "room", "event", "text", "ts"} or not isinstance(raw.get(ANSWERS, []), list):
        return None
    user, text, answers = raw["user"], raw["text"], list(filter(an_event, raw.get(ANSWERS, [])))[:ANSWERS_LIMIT]
    if not reply_shaped(raw["room"], raw["event"], text) or user not in people or epoch(raw["ts"]) is None or signing.encoding_problem(text, "text"):
        return None
    return {"person": people[user]["id"], "user": user, "room": raw["room"], "event": raw["event"], "text": text, "ts": epoch(raw["ts"]), ANSWERS: answers}


class MatrixMessages(MatrixThreads):
    def status_file(self) -> Path:
        return self.humans.file.with_name(STATUS_FILE)

    def matrix_status(self) -> dict:
        return status_of(self.status_file(), NOT_SET_UP)

    def matrix_target(self, payload: dict) -> dict:
        record = self.humans.get(payload["person"]) if isinstance(payload["person"], str) and RECORD_ID.fullmatch(payload["person"]) else None
        if record is None:
            raise ToolError("person must name a confirmed person record")
        if not record["matrix"]:
            raise ToolError(f"{record['name']} has no Matrix id")
        if payload["user"] != record["matrix"]:
            raise ToolError(f"{record['name']}'s Matrix id changed since the page showed it: reload the page")
        status = self.matrix_status()
        if not status["ready"]:
            raise ToolError(status["reason"] or NOT_SET_UP)
        item = shapes.matrix_item(record["id"], record["matrix"], payload["text"].strip() if isinstance(payload["text"], str) else payload["text"])
        problem = shapes.matrix_problem(item)
        if problem:
            raise ToolError(f"Matrix message: {problem}")
        return item

    def sign_matrix(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("person", "user", "text"))
        return self.challenge_for([self.matrix_target(payload)])

    def send_matrix(self, body: bytes) -> dict:
        """Args:
            body: {"person", "user", "text", "proof"}: user the Matrix id
                the page showed for the person, which must still be its
                record's.

        Returns:
            {"id", "status": "queued"}: the job the host client picks up; the
            hub never talks to the homeserver, the host verifies the
            signature again before it sends.
        """
        payload = decode(body)
        expect(payload, ("person", "user", "text", "proof"))
        item = self.matrix_target(payload)
        proof = self.proven(payload["proof"], [item])
        record = self.humans.get(item["person"])
        job = self.matrix.add({"direction": OUT, "person": item["person"], "user": item["user"], "text": item["text"], "item": item, "proof": proof, "status": "queued", "output": "", "created_ts": time.time()})
        self.log.add({"kind": "matrix", "agent": record["name"], "now": record["name"], "session": f"{NODE}{record['id']}", "title": f"Matrix to {record['name']} signed", "text": item["text"][:STREAM_CUT], "ref": {"person": record["id"], "id": job["id"], "direction": OUT, "status": "queued"}})
        return {"id": job["id"], "status": "queued"}

    def matrix_jobs(self) -> dict:
        """Returns:
            {jobs, people, rooms}: the queued outgoing messages with item
            and proof, every person's Matrix id, whose direct room the host
            client reads replies from, and the mappings of a circle to a
            room with item and proof, whose members it reads.
        """
        jobs = [{"id": record["id"], "item": record["item"], "proof": record["proof"]} for record in self.matrix.listed() if record["direction"] == OUT and record["status"] == "queued"]
        people = [{"person": record["id"], "user": record["matrix"]} for record in self.person_records() if record["matrix"]]
        return {"jobs": jobs, "people": people, "rooms": self.channel_book.mapped(MATRIX)}

    def matrix_client(self, path: str, body: bytes) -> dict:
        found = MATRIX_CLIENT.fullmatch(path)
        payload = decode(body)
        if found["verb"] == "claim":
            record, moved = self.matrix.transition(found["job"], "queued", {"status": "running", "started": time.time()})
            if record is None or record["direction"] != OUT:
                raise Missing(found["job"])
            if not moved:
                raise Conflict({"status": record["status"]})
            return {"id": record["id"], "item": record["item"], "proof": record["proof"]}
        if found["verb"] == "report":
            return self.matrix_report(found["job"], payload)
        if found["name"] == "status":
            return self.matrix_reported(payload)
        if found["name"] == "receipts":
            return self.matrix_receipts(payload)
        if found["name"] == "members":
            return self.matrix_members(payload)
        return self.matrix_replies(payload)

    def matrix_report(self, job_id: str, payload: dict) -> dict:
        expect(payload, ("status", "output", *(("event",) if "event" in payload else ())))
        if payload["status"] not in REPORTED or not isinstance(payload["output"], str):
            raise ToolError(f"status must be one of {', '.join(REPORTED)} and output text")
        if "event" in payload and not an_event(payload["event"]):
            raise ToolError("event must be the id of a Matrix event")
        record, moved = self.matrix.transition(job_id, "running", {"status": payload["status"], "output": payload["output"][:REASON_LIMIT], "finished": time.time(), "event": payload.get("event", "")})
        if record is None:
            raise Missing(job_id)
        if not moved:
            raise Conflict({"status": record["status"]})
        self.matrix_told(record)
        self.log.add({"kind": "matrix", "title": f"Matrix message {payload['status']}", "text": payload["output"][:REASON_LIMIT], "ref": {"person": record["person"], "id": job_id, "direction": OUT, "status": payload["status"]}})
        return {"id": job_id, "status": payload["status"]}

    def matrix_reported(self, payload: dict) -> dict:
        """Args:
            payload: what the host client says of itself at the start of a
                run. A message an earlier run took and never reported is over
                by then.
        """
        status = kept_status(self.status_file(), payload)
        end_cut_off(self.matrix, self.matrix_report)
        return status

    def matrix_replies(self, payload: dict) -> dict:
        """Args:
            payload: {"replies"}: the messages the host client's /sync found
                from a person in that person's direct room.

        Returns:
            {"stored"}: how many were new; each new one is kept once, by its
            event id, in its thread first, and shown in the Stream.
        """
        expect(payload, ("replies",))
        raw = payload["replies"]
        if not isinstance(raw, list) or len(raw) > REPLIES_LIMIT:
            raise ToolError(f"replies must be a list of at most {REPLIES_LIMIT}")
        people = {record["matrix"]: record for record in self.person_records() if record["matrix"]}
        stored = 0
        for reply in filter(None, (checked_reply(entry, people) for entry in raw)):
            reply_id = hashlib.sha256(reply["event"].encode("utf-8")).hexdigest()[:16]
            if self.matrix.get(reply_id) is not None:
                continue
            record = people[reply["user"]]
            self.matrix_answer(reply_id, reply, record)
            self.matrix.insert(reply_id, {**reply, "direction": IN, "status": "received", "output": "", "created_ts": reply["ts"]})
            with contextlib.suppress(OSError):
                self.log.add({"kind": "matrix", "agent": record["name"], "now": record["name"], "session": f"{NODE}{record['id']}", "title": f"Matrix reply from {record['name']}", "text": reply["text"][:STREAM_CUT], "ref": {"person": record["id"], "id": reply_id, "direction": IN}})
            stored += 1
        return {"stored": stored}
