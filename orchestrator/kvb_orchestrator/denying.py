from __future__ import annotations

import time

from .asking import ASK_LIFETIME, ask_state
from .choosing import decision_status
from .council import read_claims
from .errors import ToolError
from .messaging import DIRECT, EVERYONE, TO_ALL
from .register import OPERATOR, REGISTER, operator_rows, read_register
from .seen import REJECTED
from .signed import operator_signed, signing
from .skill_scripts import OPERATOR_SCRIPT, RASCI

DENIABLE = ("ask", "operator", "rule")
NOTED = ("review",)
LAPSING = ("ask", "decision")
LAPSED = "expired before the operator decided"
DENY_KEYS = ("channel", "reason", "to")
DENY_CHANNELS = {**DIRECT, **{name: words for name, words in TO_ALL.items() if name != "mayday"}}
NOTE = "note"
REASON_LIMIT = 2000
REASONS_SHOWN = 5
WHAT = 200


def recent_reasons(messages: list[dict]) -> list[dict]:
    """Args:
        messages: the stored messages; a denial's signed item holds its
            reason.

    Returns:
        {text, t} of the last REASONS_SHOWN distinct non-empty denial
        reasons by created_ts, newest first, t the created_ts of its latest
        denial.
    """
    recent: list[dict] = []
    for message in sorted(messages, key=lambda message: message["created_ts"], reverse=True):
        reason = message["denial"]["reason"] if message.get("denial") else ""
        if reason and all(row["text"] != reason for row in recent):
            recent.append({"text": reason, "t": message["created_ts"]})
            if len(recent) == REASONS_SHOWN:
                break
    return recent


def denial_note(raw: dict, requester: str) -> dict:
    """Args:
        raw: the page's denial entry with channel and reason.
        requester: the requesting agent's name as the operator saw it when
            signing; the signature binds it as the addressee.
    """
    channel, reason = raw["channel"], raw["reason"]
    if not isinstance(channel, str) or (channel not in DENY_CHANNELS and channel != NOTE):
        raise ToolError(f"channel must be one of {', '.join(DENY_CHANNELS)} or {NOTE}")
    if not isinstance(reason, str) or len(reason) > REASON_LIMIT:
        raise ToolError(f"reason must be text of at most {REASON_LIMIT} characters")
    return {"channel": channel, "reason": " ".join(reason.split()), "to": requester if channel in DIRECT or channel == NOTE else EVERYONE}


def requester_of(claims: list[dict], who: str) -> tuple[str, str]:
    """Args:
        claims: the council's claims.
        who: an agent name or session; empty when unknown.

    Returns:
        The agent name and radio address of the claims whose agent or
        session is who, else who for both. Empty for an empty who and when
        those claims name more than one agent, so a planted claim makes a
        denial reach nobody rather than the planter.
    """
    found = [claim for claim in claims if claim["address"] and who in (claim["agent"], claim["session"])] if who else []
    if len({claim["agent"] for claim in found}) > 1:
        return ("", "")
    return (found[0]["agent"], found[0]["address"]) if found else (who, who)


def denial_text(what: str, requester: str, reason: str) -> str:
    words = f"Denied by the operator: {what} (from {requester or 'an agent'})."
    return f"{words} Reason: {reason}" if reason else words


def request_words(record: dict) -> str:
    return " ".join(part for part in (record["kind"], record["tool"], record["pattern"]) if part) + f" in {record['scope']}"


def request_status(record: dict, now: float) -> str:
    lapsed = record["created_ts"] + ASK_LIFETIME <= now or record["expires"] <= now
    return "expired" if record["status"] == "pending" and lapsed else record["status"]


def denied_what(kind: str, record: dict, late: str) -> str:
    """Args:
        kind: the denied item's kind.
        record: its ledger record; for kind operator its register row.
        late: f", {LAPSED}" for a lapsed ask or decision, else empty.

    Returns:
        What was denied, in the words denial_text() tells the agent, each
        command, title, question, pattern and scope cut to WHAT.
    """
    if kind == "operator":
        command = record["command"][:WHAT]
        return f"decision {record['task']}: {command}" if record["check"] == "decision" else f"operator command {command} in {record['directory']}"
    if kind == "review":
        return f"commit {record['title'][:WHAT]} on {record['branch']}"
    if kind == "ask":
        return f"ask {record['tool']}: {record['command'][:WHAT]}{late}"
    if kind == "decision":
        return f"decision {' '.join(record['question'].split())[:WHAT]}{late}"
    return f"rule request {request_words({**record, 'pattern': record['pattern'][:WHAT], 'scope': record['scope'][:WHAT]})}"


class Denying:
    def deny(self, item: dict, proof: dict | None) -> str:
        """Args:
            item: a checked inbox item with verb reject and its note; an
                expired ask or decision is denied too, its agent told it
                expired before the operator decided.
            proof: the relayed signature over the denial item.

        Returns:
            The outcome words for the stream: what changed and whom the
            radio told.
        """
        note = item["note"]
        if item["kind"] == "operator":
            tasks = read_register(self.council / REGISTER)
            row = next((row for row in operator_rows(tasks) if row["task"] == item["id"]), None)
            if row is None or signing.denial_item(operator_signed(row), note["channel"], note["reason"], note["to"]) != item["signed"]:
                return "refused: the row changed since the denial"
            if item["id"] in self.open_jobs():
                return "already running"
            if note["channel"] == NOTE:
                run = self.scripts.run(OPERATOR_SCRIPT, ["noted", item["id"].removeprefix(OPERATOR), "--reason", note["reason"], "--command", row["command"], "--dir", row["directory"]])
                return "stopped · the note stays on the row" if run["code"] == 0 else f"failed: {run['command']} → {run['code']}"
            run = self.scripts.run(RASCI, ["set", item["id"], "--status", "stopped"])
            if run["code"] != 0:
                return f"failed: {run['command']} → {run['code']}"
            return f"stopped · {self.tell(item, proof)}"
        if note["channel"] == NOTE:
            return "refused: only a command card keeps a note"
        if item["kind"] == "review":
            record, changed = self.reviews.decide(item["id"], {"status": "rejected", "proof": proof, **note})
            if record is None:
                return "unknown"
            if not changed:
                return f"already {record['status']}"
            self.remember_hunks("review", item["id"], record["title"], REJECTED)
            return f"rejected · {self.tell(item, proof)}"
        ledger = {"ask": self.asks, "decision": self.decisions}.get(item["kind"], self.rule_requests)
        record = ledger.get(item["id"])
        if record is None:
            return "unknown"
        now = time.time()
        status = ask_state(record, now)["status"] if item["kind"] == "ask" else decision_status(record, now) if item["kind"] == "decision" else request_status(record, now)
        if status == "expired" and item["kind"] not in LAPSING:
            return "expired"
        if status == "pending" and item["kind"] == "decision":
            return "refused: only an expired decision is denied"
        record, changed = ledger.decide(item["id"], {"status": "denied", "proof": proof, **note})
        if not changed:
            return f"already {record['status']}"
        if item["kind"] == "ask":
            self.remember_hunks("ask", item["id"], item["title"], REJECTED)
        return f"denied · {self.tell(item, proof)}"

    def addressee(self, who: str) -> tuple[str, str]:
        """Args:
            who: an agent name or a session.

        Returns:
            The name and radio address who answers under: the bound name of
            a session bound_sessions() lists, else requester_of().
        """
        name = self.bound_sessions(time.time()).get(who)
        return (name, name) if name else requester_of(read_claims(self.council), who)

    def pickable(self, channel: str, name: object) -> bool:
        """Returns:
            Whether the operator may address a denial over channel to name:
            a direct channel and the agent of a claim with a radio address
            that no other agent's claim shares.
        """
        claims = read_claims(self.council)
        return channel in DIRECT and isinstance(name, str) and any(claim["agent"] == name and claim["address"] for claim in claims) and requester_of(claims, name)[0] == name

    def tell(self, item: dict, proof: dict | None) -> str:
        """Args:
            item: the denied inbox item: its note holds the chosen channel,
                the reason and the signed addressee, its signed the denial
                item the proof lists, its told the text relayable() sized.
            proof: the operator's signature over the denial, kept with the
                message operator_message proves.

        Returns:
            The class and addressee for the outcome line.
        """
        note = item["note"]
        channel = note["channel"]
        direct = channel in DIRECT
        address = self.addressee(note["to"])[1] if direct else EVERYONE
        if direct and not address:
            return f"no recipient for {channel}"
        where = f"{channel} to {address}" if direct else f"{channel} to all"
        fields = {"to": note["to"], "address": address, "text": item["told"], "upload": None, "voice": None, "voice_sha256": "", "class": channel}
        record = self.messages.add({**fields, "denial": item["signed"], "proof": proof, "created_ts": time.time()})
        run = self.radioed(record, DENY_CHANNELS[channel])
        return where if run["code"] == 0 else f"{where} failed ({run['code']})"

    def relayable(self, item: dict, who: str, record: dict, lapsed: bool) -> dict:
        """Args:
            item: a batch item inbox_item() built.
            who: the requester item's denial names.
            record: the item's ledger record; for kind operator its register
                row.
            lapsed: whether item denies an ask or a decision that expired
                before the operator decided.

        Returns:
            item, its denial's denial_text() under told for tell(), once the
            radio takes that text and the answer post of a decision the
            permission hook does not hold.

        Raises:
            ToolError through fits(), before any signature, otherwise.
        """
        note, signed = item["note"], item["signed"]
        if note is not None and note["channel"] != NOTE:
            item = {**item, "told": denial_text(denied_what(item["kind"], record, f", {LAPSED}" if lapsed else ""), self.addressee(who)[0], note["reason"])}
            self.fits(note["channel"], item["told"], None, None)
        if item["verb"] == "approve" and signed["kind"] == "message" and not record.get("hooked"):
            self.fits(signed["class"], signed["text"], None, None)
        return item
