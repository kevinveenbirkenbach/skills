from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import os
import re
import stat
import time
from pathlib import Path

from .errors import Conflict, Missing, ToolError
from .fields import decode, expect
from .github import GITHUB, served
from .records import READ_FLAGS, epoch, read_json, write_atomic
from .signed import client_module, signing
from .transcripts import STREAM_CUT

shapes = client_module("matrix_jobs", {"signing": signing})

PERSON_KIND = "person"
PERSON_KEYS = ("kind", "action", "id", "name", "github", "openproject", "matrix")
PERSON_FIELDS = ("name", "github", "openproject", "matrix")
PERSON_IDS = ("github", "openproject", "matrix")
PERSON_ACTIONS = ("add", "remove")
RECORD_ID = re.compile(r"[0-9a-f]{16}")
LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?")
OP_USER = re.compile(r"[1-9][0-9]{0,11}")
NAME = re.compile(r"(?=[^\x00-\x1f\x7f]*\S)[^\x00-\x1f\x7f]{1,120}")
BOTS = frozenset({"dependabot", "renovate", "github-actions", "copilot", "ghost"})
NODE = "person:"
PEOPLE = "people"
AVATAR_LIMIT = 256 << 10
MAGIC = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF87a", "image/gif"), (b"GIF89a", "image/gif"))
OPENPROJECT = "openproject"
OPENPROJECT_FILE = "openproject.json"
SUGGESTIONS_LIMIT = 200
STATUS_FILE = "matrix-status.json"
NOT_SET_UP = "Matrix is not set up: the host client kvb-orchestrator-matrix has not reported a keyring token yet"
REASON_LIMIT = 300
MATRIX_SHOWN = 20
OUT, IN = "out", "in"
OPEN = ("queued", "running")
REPORTED = ("sent", "failed", "refused")
REPLIES_LIMIT = 200
ROOM = re.compile(r"![^\x00-\x20\x7f]{1,254}")
EVENT = re.compile(r"\$[^\x00-\x20\x7f]{1,254}")
HUMANS_ROUTE = "/api/humans"
HUMANS_SIGN = "/api/humans/sign"
HUMANS_WANTED = "/api/humans/wanted"
AVATAR_ROUTE = re.compile(r"/api/humans/([0-9a-f]{16})/avatar")
MATRIX_ROUTE = "/api/matrix"
MATRIX_SIGN = "/api/matrix/sign"
MATRIX_JOBS = "/api/matrix/jobs"
MATRIX_CLIENT = re.compile(r"/api/matrix/(?:(?P<job>[0-9a-f]{16})/(?P<verb>claim|report)|(?P<name>replies|status))")
HUMAN_ACTIONS = {HUMANS_SIGN: "sign_person", HUMANS_ROUTE: "confirm_person", MATRIX_SIGN: "sign_matrix", MATRIX_ROUTE: "send_matrix"}
CLIENT_READS = (HUMANS_WANTED, MATRIX_JOBS)


def person_item(action: str, record_id: str, name: str, github: str, openproject: str, matrix: str) -> dict:
    """Args:
        action: add for a new record, remove for a stored one.
        record_id: "" for add, the stored record's id for remove.
        name: the person's shown name.
        github: the GitHub login, "" for none.
        openproject: the OpenProject user id as digits, "" for none.
        matrix: the Matrix user id, "" for none.

    Returns:
        The item the operator's passkey signs; the hub stores or drops a
        person record only after a pinned key signed it.
    """
    return {"kind": PERSON_KIND, "action": action, "id": record_id, "name": name, "github": github, "openproject": openproject, "matrix": matrix}


def person_problem(item: object) -> str | None:
    """Returns:
        Why item is no valid person_item(), or None: each id is optional,
        but a record names at least one.
    """
    if not isinstance(item, dict) or set(item) != set(PERSON_KEYS) or item.get("kind") != PERSON_KIND or not all(isinstance(item[key], str) for key in PERSON_KEYS):
        return f"a person holds exactly {', '.join(PERSON_KEYS)} as text with kind {PERSON_KIND}"
    if item["action"] not in PERSON_ACTIONS:
        return f"action must be one of {', '.join(PERSON_ACTIONS)}"
    if (item["action"] == "add") != (item["id"] == "") or (item["id"] and not RECORD_ID.fullmatch(item["id"])):
        return "add names no id, remove the 16-hex id of the stored record"
    if not NAME.fullmatch(item["name"]):
        return "name must be one line of 1 to 120 characters"
    if item["github"] and not LOGIN.fullmatch(item["github"]):
        return "github must be a GitHub login"
    if item["openproject"] and not OP_USER.fullmatch(item["openproject"]):
        return "openproject must be the numeric id of an OpenProject user"
    if item["matrix"] and not shapes.matrix_user(item["matrix"]):
        return "matrix must be a Matrix user id @localpart:server"
    if not any(item[key] for key in PERSON_IDS):
        return "a person names at least one of a GitHub login, an OpenProject user and a Matrix id"
    return signing.encoding_problem(item, PERSON_KIND) or signing.hidden_problem(item, PERSON_KIND)


def bot(login: str) -> bool:
    return login.lower() in BOTS


def github_authors(view: dict) -> dict[str, int]:
    """Args:
        view: github.served() of the host sample.

    Returns:
        Per GitHub login the number of sampled PRs and issues it opened,
        without bots and without the operator's own login (the viewer).
    """
    viewer = view.get("viewer", "").lower()
    counts: dict[str, int] = {}
    for row in [*view.get("prs", []), *view.get("issues", [])]:
        login = row.get("author")
        if isinstance(login, str) and LOGIN.fullmatch(login) and not bot(login) and login.lower() != viewer:
            counts[login] = counts.get(login, 0) + 1
    return counts


def openproject_users(raw: object) -> list[dict]:
    """Args:
        raw: the OpenProject host sample, {"users": [{id, name, login?}]},
            as client/openproject.py writes it (requirement 145).

    Returns:
        Its users as {id (digits), name, login ("" for none)}; malformed
        rows are dropped.
    """
    rows = raw.get("users") if isinstance(raw, dict) else None
    users = []
    for row in rows if isinstance(rows, list) else []:
        user_id = row.get("id") if isinstance(row, dict) else None
        user_id = str(user_id) if isinstance(user_id, int) and not isinstance(user_id, bool) else user_id
        name = row.get("name") if isinstance(row, dict) else None
        if isinstance(user_id, str) and OP_USER.fullmatch(user_id) and isinstance(name, str) and NAME.fullmatch(name):
            login = row.get("login")
            users.append({"id": user_id, "name": name, "login": login if isinstance(login, str) and LOGIN.fullmatch(login) else ""})
    return users


def suggestions(authors: dict[str, int], users: list[dict], records: list[dict]) -> list[dict]:
    """Args:
        authors: github_authors().
        users: openproject_users().
        records: the stored person records.

    Returns:
        One suggestion per GitHub author and OpenProject user no record
        names yet, an OpenProject user whose login equals a GitHub login
        merged into that author's suggestion; most items first.
    """
    taken_logins = {record["github"].lower() for record in records if record["github"]}
    taken_users = {record["openproject"] for record in records if record["openproject"]}
    found: dict[str, dict] = {}
    for login, count in authors.items():
        if login.lower() not in taken_logins:
            found[f"gh:{login.lower()}"] = {"name": login, "github": login, "openproject": "", "matrix": "", "sources": ["github"], "items": count}
    for user in users:
        if user["id"] in taken_users:
            continue
        twin = found.get(f"gh:{user['login'].lower()}") if user["login"] else None
        if twin is not None:
            twin.update({"name": user["name"], "openproject": user["id"], "sources": ["github", OPENPROJECT]})
        elif not user["login"] or user["login"].lower() not in taken_logins:
            found[f"op:{user['id']}"] = {"name": user["name"], "github": "", "openproject": user["id"], "matrix": "", "sources": [OPENPROJECT], "items": 0}
    return sorted(found.values(), key=lambda row: (-row["items"], row["name"].lower()))[:SUGGESTIONS_LIMIT]


def image_type(data: bytes) -> str | None:
    found = next((kind for magic, kind in MAGIC if data.startswith(magic)), None)
    return "image/webp" if found is None and data[:4] == b"RIFF" and data[8:12] == b"WEBP" else found


def avatar_name(login: str) -> str:
    return f"github-{login.lower()}"


def read_bytes(path: Path) -> bytes:
    """Returns:
        The regular file's bytes, at most AVATAR_LIMIT; a link, FIFO or
        larger file raises OSError.
    """
    fd = os.open(path, READ_FLAGS)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(errno.EINVAL, "not a regular file", str(path))
        with open(fd, "rb", closefd=False) as handle:
            data = handle.read(AVATAR_LIMIT + 1)
    finally:
        os.close(fd)
    if len(data) > AVATAR_LIMIT:
        raise OSError(errno.EFBIG, f"larger than {AVATAR_LIMIT} bytes", str(path))
    return data


def node_of(record: dict, avatar: bool, rows: list[dict]) -> dict:
    """Returns:
        The person as a node of the Agents graph, the shape of an artificial
        agent's node plus human, person (its ids and whether an avatar is
        kept) and matrix (its last MATRIX_SHOWN messages, oldest first).
    """
    names = list(dict.fromkeys(name for name in (record["name"], record["github"], record["matrix"]) if name))
    person = {key: record[key] for key in ("id", *PERSON_IDS)}
    return {
        "id": f"{NODE}{record['id']}", "kind": PERSON_KIND, "parent": None, "label": record["name"], "names": names,
        "timeline": [{"name": record["name"], "since": record["created_ts"]}], "tasks": [], "claims": [], "human": True,
        "person": {**person, "avatar": avatar}, "matrix": rows[-MATRIX_SHOWN:],
    }


def matrix_row(record: dict) -> dict:
    return {key: record.get(key) for key in ("id", "direction", "text", "status", "output", "created_ts")}


def checked_reply(raw: object, people: dict[str, dict]) -> dict | None:
    """Args:
        raw: one reply as the host client posts it: {user, room, event,
            text, ts}.
        people: the person records by Matrix id.

    Returns:
        The reply with its person, or None for a malformed one or one from a
        Matrix id no record names.
    """
    if not isinstance(raw, dict) or set(raw) != {"user", "room", "event", "text", "ts"}:
        return None
    user, room, event, text = raw["user"], raw["room"], raw["event"], raw["text"]
    shaped = isinstance(room, str) and ROOM.fullmatch(room) and isinstance(event, str) and EVENT.fullmatch(event) and isinstance(text, str) and text.strip() and len(text) <= shapes.TEXT_LIMIT
    if not shaped or user not in people or epoch(raw["ts"]) is None or signing.encoding_problem(text, "text"):
        return None
    return {"person": people[user]["id"], "user": user, "room": room, "event": event, "text": text, "ts": epoch(raw["ts"])}


class Humans:
    def person_records(self) -> list[dict]:
        return self.humans.listed()

    def kept_avatar(self, record: dict) -> bytes | None:
        if not record["github"]:
            return None
        try:
            data = read_bytes(self.kept / PEOPLE / avatar_name(record["github"]))
        except OSError:
            return None
        return data if image_type(data) else None

    def human_view(self) -> dict:
        """Returns:
            {people, matrix}: every confirmed person as node_of(), and the
            Matrix status the host client reported last.
        """
        by_person: dict[str, list[dict]] = {}
        for record in self.matrix.listed():
            by_person.setdefault(record["person"], []).append(matrix_row(record))
        people = [node_of(record, self.kept_avatar(record) is not None, sorted(by_person.get(record["id"], []), key=lambda row: row["created_ts"])) for record in self.person_records()]
        return {"people": people, "matrix": self.matrix_status()}

    def humans_page(self) -> dict:
        """Returns:
            human_view() plus suggestions() from the GitHub sample and the
            OpenProject sample.
        """
        view = served(self.kept / GITHUB, "")
        users = openproject_users(read_json(self.kept / OPENPROJECT / OPENPROJECT_FILE))
        return {**self.human_view(), "suggestions": suggestions(github_authors(view), users, self.person_records())}

    def human_avatar(self, record_id: str) -> tuple[str, bytes]:
        record = self.humans.get(record_id)
        data = None if record is None else self.kept_avatar(record)
        if data is None:
            raise Missing(record_id)
        return image_type(data), data

    def human_wanted(self) -> dict:
        return {"github": sorted({record["github"] for record in self.person_records() if record["github"]})}

    def person_change(self, payload: dict) -> dict:
        item = person_item(*(payload.get(key) for key in ("action", "id", *PERSON_FIELDS)))
        problem = person_problem(item)
        if problem:
            raise ToolError(f"person: {problem}")
        if item["action"] == "remove":
            stored = self.humans.get(item["id"])
            if stored is None or any(stored[key] != item[key] for key in PERSON_FIELDS):
                raise ToolError("remove names a stored person record exactly as it is")
            return item
        self.unique_person(item, self.person_records())
        return item

    def unique_person(self, item: dict, records: list[dict]) -> None:
        for key in PERSON_IDS:
            clash = next((record for record in records if item[key] and record[key].lower() == item[key].lower()), None)
            if clash is not None:
                raise Conflict({"reason": f"{clash['name']} already holds {key} {item[key]}", "id": clash["id"]})

    def sign_person(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("action", "id", *PERSON_FIELDS))
        return self.challenge_for([self.person_change(payload)])

    def confirm_person(self, body: bytes) -> dict:
        """Args:
            body: the person_item() fields and the proof over that item.

        Returns:
            {"id", "action"}: the record added or removed, only once a
            pinned key signed exactly this item, used here for the first
            time.
        """
        payload = decode(body)
        expect(payload, ("action", "id", *PERSON_FIELDS, "proof"))
        item = self.person_change(payload)
        proof = self.operator_proven(payload["proof"], item)
        if item["action"] == "remove":
            self.humans.remove(item["id"])
            self.log.add({"kind": "approval", "title": f"Person removed: {item['name']}", "text": "", "ref": {"person": item["id"]}})
            return {"id": item["id"], "action": "remove"}
        fields = {key: item[key] for key in PERSON_FIELDS}
        record = self.humans.add_checked({**fields, "proof": proof, "created_ts": time.time()}, lambda records: self.unique_person(item, records))
        self.log.add({"kind": "approval", "title": f"Person confirmed: {item['name']}", "text": " · ".join(item[key] for key in PERSON_IDS if item[key]), "ref": {"person": record["id"]}})
        return {"id": record["id"], "action": "add"}

    def status_file(self) -> Path:
        return self.humans.file.with_name(STATUS_FILE)

    def matrix_status(self) -> dict:
        raw = read_json(self.status_file())
        if not isinstance(raw, dict) or not isinstance(raw.get("ready"), bool):
            return {"ready": False, "reason": NOT_SET_UP, "t": None}
        return {"ready": raw["ready"], "reason": str(raw.get("reason", ""))[:REASON_LIMIT], "t": epoch(raw.get("t"))}

    def matrix_target(self, payload: dict) -> dict:
        record = self.humans.get(payload["person"]) if isinstance(payload["person"], str) and RECORD_ID.fullmatch(payload["person"]) else None
        if record is None:
            raise ToolError("person must name a confirmed person record")
        if not record["matrix"]:
            raise ToolError(f"{record['name']} has no Matrix id")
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
        expect(payload, ("person", "text"))
        return self.challenge_for([self.matrix_target(payload)])

    def send_matrix(self, body: bytes) -> dict:
        """Args:
            body: {"person", "text", "proof"}.

        Returns:
            {"id", "status": "queued"}: the job the host client picks up; the
            hub never talks to the homeserver, the host verifies the
            signature again before it sends.
        """
        payload = decode(body)
        expect(payload, ("person", "text", "proof"))
        item = self.matrix_target(payload)
        proof = self.proven(payload["proof"], [item])
        record = self.humans.get(item["person"])
        job = self.matrix.add({"direction": OUT, "person": item["person"], "user": item["user"], "text": item["text"], "item": item, "proof": proof, "status": "queued", "output": "", "created_ts": time.time()})
        self.log.add({"kind": "matrix", "agent": record["name"], "now": record["name"], "session": f"{NODE}{record['id']}", "title": f"Matrix to {record['name']} signed", "text": item["text"][:STREAM_CUT], "ref": {"person": record["id"], "id": job["id"], "direction": OUT, "status": "queued"}})
        return {"id": job["id"], "status": "queued"}

    def matrix_jobs(self) -> dict:
        """Returns:
            {jobs, people}: the queued outgoing messages with item and proof,
            and every person's Matrix id, whose direct room the host client
            reads replies from.
        """
        jobs = [{"id": record["id"], "item": record["item"], "proof": record["proof"]} for record in self.matrix.listed() if record["direction"] == OUT and record["status"] == "queued"]
        people = [{"person": record["id"], "user": record["matrix"]} for record in self.person_records() if record["matrix"]]
        return {"jobs": jobs, "people": people}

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
        return self.matrix_replies(payload)

    def matrix_report(self, job_id: str, payload: dict) -> dict:
        expect(payload, ("status", "output"))
        if payload["status"] not in REPORTED or not isinstance(payload["output"], str):
            raise ToolError(f"status must be one of {', '.join(REPORTED)} and output text")
        record, moved = self.matrix.transition(job_id, "running", {"status": payload["status"], "output": payload["output"][:REASON_LIMIT], "finished": time.time()})
        if record is None:
            raise Missing(job_id)
        if not moved:
            raise Conflict({"status": record["status"]})
        self.log.add({"kind": "matrix", "title": f"Matrix message {payload['status']}", "text": payload["output"][:REASON_LIMIT], "ref": {"person": record["person"], "id": job_id, "direction": OUT, "status": payload["status"]}})
        return {"id": job_id, "status": payload["status"]}

    def matrix_reported(self, payload: dict) -> dict:
        expect(payload, ("ready", "reason"))
        if not isinstance(payload["ready"], bool) or not isinstance(payload["reason"], str):
            raise ToolError("ready must be true or false and reason text")
        status = {"ready": payload["ready"], "reason": payload["reason"][:REASON_LIMIT], "t": time.time()}
        write_atomic(self.status_file(), json.dumps(status).encode("utf-8"))
        return status

    def matrix_replies(self, payload: dict) -> dict:
        """Args:
            payload: {"replies"}: the messages the host client's /sync found
                from a person in that person's direct room.

        Returns:
            {"stored"}: how many were new; each new one is kept once, by its
            event id, and shown in the Stream.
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
            self.matrix.insert(reply_id, {**reply, "direction": IN, "status": "received", "output": "", "created_ts": reply["ts"]})
            record = people[reply["user"]]
            with contextlib.suppress(OSError):
                self.log.add({"kind": "matrix", "agent": record["name"], "now": record["name"], "session": f"{NODE}{record['id']}", "title": f"Matrix reply from {record['name']}", "text": reply["text"][:STREAM_CUT], "ref": {"person": record["id"], "id": reply_id, "direction": IN}})
            stored += 1
        return {"stored": stored}
