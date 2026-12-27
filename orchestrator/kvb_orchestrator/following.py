from __future__ import annotations

from .errors import Conflict, Missing, ToolError
from .fields import TEXT_LIMIT, decode, expect, field
from .messaging import DIRECT
from .register import REGISTER, read_register
from .signed import signing
from .skill_scripts import RASCI

FOLLOW_SIGN_ROUTE = "/api/followups/sign"
FOLLOW_ROUTE = "/api/followups"
FOLLOW_ACTIONS = {FOLLOW_SIGN_ROUTE: "sign_followups", FOLLOW_ROUTE: "send_followups"}
FOLLOW_KEYS = ("kind", "id", "to", "followups")
FOLLOW_LIMIT = 20
NOTE_LIMIT = 2000
GRANTED = {"review": "approved", "ask": "allowed"}
CALL = "call"


def follow_task(item_id: str, index: int) -> str:
    """Args:
        item_id: the granted review or ask.
        index: the follow-up's place among the card's follow-ups, from 1.

    Returns:
        Its register task, follow/<card>-<n>.
    """
    return f"follow/{item_id}-{index}"


def follow_text(kind: str, item_id: str, notes: list[str]) -> str:
    """Returns:
        The call the agent gets, the text the operator's passkey signs: one
        head line, then per follow-up its task and its "path:line: comment";
        templates/linekinds.js followText() writes the same.
    """
    head = f"Follow-ups of the granted {kind} {item_id}: the work of your next iteration, one kvb-org-rasci task each."
    return "\n".join([head, *(f"{follow_task(item_id, index)} {note}" for index, note in enumerate(notes, 1))])


def follow_args(task: str, note: str, agent: str, link: str) -> list[str]:
    return ["set", task, f"--title={note}", f"--worker={agent}", "--status=queued", f"--ref={link}"]


def follow_notes(raw: object) -> list[str]:
    """Returns:
        raw as the follow-ups of one card: 1 to FOLLOW_LIMIT texts, each one
        stripped line of at most NOTE_LIMIT characters.
    """
    if not isinstance(raw, list) or not 1 <= len(raw) <= FOLLOW_LIMIT:
        raise ToolError(f"followups must be a list of 1 to {FOLLOW_LIMIT} texts")
    for note in raw:
        if not isinstance(note, str) or not note or note != note.strip() or len(note) > NOTE_LIMIT or any(mark in note for mark in "\n\r"):
            raise ToolError(f"every follow-up must be one stripped line of 1 to {NOTE_LIMIT} characters")
    return raw


class Following:
    def follow_granted(self, kind: str, item_id: str, record: dict) -> bool:
        """Returns:
            Whether the operator granted the request: its record says so, or
            an approval of it waits in its undo window; a denial never counts.
        """
        if record.get("status") == GRANTED[kind]:
            return True
        return any(item["kind"] == kind and item["id"] == item_id and item["verb"] == "approve" for batch in self.batches.listed() for item in batch["items"])

    def followed(self, payload: dict) -> tuple[dict, list[tuple[str, str]], str, str]:
        """Args:
            payload: kind (review or ask), id, to (the agent the page showed)
                and followups, each "path:line: comment".

        Returns:
            The call item the passkey signs, the (task, note) pairs, the
            agent and the link every task carries, kind:id.

        Raises:
            Conflict for a request not granted, a changed recipient or a
            follow-up task that exists already.
        """
        kind = payload["kind"]
        if kind not in GRANTED:
            raise ToolError(f"kind must be one of {', '.join(GRANTED)}")
        item_id = field(payload, "id")
        notes = follow_notes(payload["followups"])
        record = {"review": self.reviews, "ask": self.asks}[kind].get(item_id)
        if record is None:
            raise Missing(item_id)
        if not self.follow_granted(kind, item_id, record):
            raise Conflict({"id": item_id, "status": record.get("status", "")})
        agent = self.addressee(record.get("agent", "") if kind == "review" else record.get("session", ""))[0]
        if not agent:
            raise ToolError("the request names no agent to follow up")
        if payload["to"] != agent:
            raise Conflict({"id": item_id, "status": "recipient changed", "to": agent})
        tasks = [(follow_task(item_id, index), note) for index, note in enumerate(notes, 1)]
        known = read_register(self.council / REGISTER)
        taken = [task for task, _ in tasks if task in known]
        if taken:
            raise Conflict({"id": item_id, "status": "followed", "tasks": taken})
        text = follow_text(kind, item_id, notes)
        if len(text) > TEXT_LIMIT:
            raise ToolError(f"the follow-ups of one card must fit one call of at most {TEXT_LIMIT} characters")
        return signing.message_item(agent, CALL, text, "", "", ""), tasks, agent, f"{kind}:{item_id}"

    def sign_followups(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, FOLLOW_KEYS)
        return self.challenge_for([self.followed(payload)[0]])

    def send_followups(self, body: bytes) -> dict:
        """Args:
            body: the sign_followups() fields and the proof over its call.

        Returns:
            {id, tasks, ok, runs}: the stored call, the register tasks, one
            per follow-up of the card's agent linked to the granted request,
            and whether every rasci.py run and the one call went through; the
            call goes out only once every task exists.
        """
        payload = decode(body)
        expect(payload, (*FOLLOW_KEYS, "proof"))
        item, tasks, agent, link = self.followed(payload)
        record = self.stored_message(item, self.operator_proven(payload["proof"], item), None)
        runs = [self.scripts.run(RASCI, follow_args(task, note, agent, link)) for task, note in tasks]
        made = [task for (task, _), run in zip(tasks, runs, strict=True) if run["code"] == 0]
        if len(made) == len(tasks):
            runs.append(self.radioed(record, DIRECT[CALL]))
        self.log.add({"kind": "register", "title": f"Follow-ups of {link}: {len(made)} of {len(tasks)} tasks for {agent}"[:200], "text": item["text"], "ref": {"tasks": made, "message": record["id"], "link": link}})
        return {"id": record["id"], "tasks": made, "ok": all(run["code"] == 0 for run in runs) and len(runs) > len(tasks), "runs": runs}
