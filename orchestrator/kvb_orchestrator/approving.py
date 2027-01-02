from __future__ import annotations

import secrets
import time

from .agentsettings import lines_request
from .asking import ask_state
from .choosing import (
    PICKED,
    answer_signed,
    answered,
    decision_status,
    hub_answers,
    picks,
    row_answer_signed,
)
from .cleanup import cleanup_request
from .cloudordering import cloud_request
from .denying import (
    DENIABLE,
    DENY_KEYS,
    LAPSING,
    NOTED,
    denial_note,
    request_status,
    request_words,
)
from .errors import Conflict, Missing, ToolError
from .fields import decode, expect, field, visible
from .firewall import settings_request
from .gating import gate_request
from .githubacting import github_request
from .handing import rehanded, settle_rank, withheld
from .handover import signed_of
from .mastercleanup import master_request
from .notes import notes_request
from .offices import office_request
from .passkeyswitch import UNSIGNED
from .prunes import prune_request
from .queueing import queue_request
from .records import digest, linked_status, shown, stamp
from .register import REGISTER, adder, operator_rows, read_register, runnable
from .rules import covering_rules, enable_request, rule_matches, subject_of
from .scheduling import schedule_request
from .scriptpicks import picked_entry, repicked
from .seen import VERDICTS
from .signed import (
    ask_signed,
    operator_signed,
    passkey,
    request_signed,
    review_signed,
    signing,
    verifier,
)
from .sourceediting import source_request
from .tasking import task_request
from .triage import DISMISS_VERB, dismiss_entry, dismiss_request

BATCH_LIMIT = 100
INBOX_KINDS = ("review", "ask", "decision", "operator", "rule")
VERBS = ("approve", "reject")
ITEM_KEYS = ("kind", "id", "verb", "label", "sha256")


def inbox_item(raw: dict, label: str, title: str, gate: str, subject: dict | None, requester: str) -> dict:
    """Args:
        raw: the page's entry, already checked for its keys and types.
        label: the chosen option of a decision, else empty.
        title: what the stream logs for the item.
        gate: the review gate, else empty.
        subject: what an approval signs; for a decision the answer post to
            the asking agent.
        requester: the requesting agent's name for a denial, else empty.

    Returns:
        The batch item. A denial of a deniable kind signs its own item and
        carries the note that tells the requesting agent.
    """
    note = denial_note(raw, requester) if raw["verb"] == "reject" and "channel" in raw else None
    signed = subject if raw["verb"] == "approve" else None if note is None else signing.denial_item(subject, note["channel"], note["reason"], note["to"])
    sha256 = raw["sha256"] if raw["kind"] == "operator" else ""
    return {"kind": raw["kind"], "id": raw["id"], "verb": raw["verb"], "label": label, "sha256": sha256, "title": shown(title)[:200], "gate": gate, "signed": signed, "note": note}


def shown_subject(raw: dict, subject: dict) -> dict:
    """Args:
        raw: an inbox entry of a review, ask, decision or rule request; its
            sha256 is the item_hash() of the subject the page computed from
            what it showed (239), empty from a caller that shows none.
        subject: the hub's subject of that entry from its state now.

    Returns:
        subject; ToolError (400) when the page's hash names another one, so
        a request changed after the page drew it is never signed or settled.
    """
    if raw["sha256"] and raw["sha256"] != signing.item_hash(subject):
        raise ToolError(f"{raw['kind']} {raw['id']!s:.40} changed since the page showed it: reload the page")
    return subject


def distinct(keys: list[tuple[str, str]], words: str) -> list[tuple[str, str]]:
    if twice := {key[1] for key in keys if keys.count(key) > 1}:
        raise ToolError(f"{words}: {', '.join(sorted(twice))}")
    return keys


def green_or_bulk(items: list[dict]) -> None:
    approved = [item for item in items if item["kind"] == "review" and item["verb"] == "approve"]
    if len(items) > 1 and len(approved) < len(items) and any(item["gate"] != "pass" for item in approved):
        raise ToolError("a review whose gate is not green is approved only on its own or in a bulk accept of commit cards")


def approved_payload(proof: object, signed: list[dict], now: float) -> dict:
    """Args:
        proof: {"payload", "assertion"} from the page, or None.
        signed: the executor items the approval must list, at least one.
        now: the current time in epoch seconds.

    Returns:
        The checked approval payload of proof (signing.checked_approval());
        ToolError unless proof carries the assertion and lists every item of
        signed, and only that item for a raw ask (signing.raw_ask()).
    """
    if not isinstance(proof, dict):
        raise ToolError("not signed: an approval of an ask, review, choice or operator command needs the passkey signature")
    expect(proof, ("payload", "assertion"))
    try:
        payload = signing.checked_approval(proof["payload"], now, signing.lifetime(signed))
    except signing.Refused as error:
        raise ToolError(f"proof: {error}") from None
    if not isinstance(proof["assertion"], dict) or not all(verifier.listed(proof, item) for item in signed):
        raise ToolError("proof must carry the assertion and list every approved item")
    if any(signing.raw_ask(item) for item in signed) and len(payload["items"]) != 1:
        raise ToolError("a raw ask is granted only under a passkey signature that covers it alone")
    return payload


class Approving:
    def keys(self) -> list[dict]:
        try:
            entries = signing.load_pinned(self.approvers)
        except signing.Refused:
            return []
        return [{"id": entry["id"], "alg": signing.ALGORITHMS[entry["alg"]]} for entry in entries]

    def challenge_for(self, items: list[dict]) -> dict:
        """Returns:
            The approval payload over the items, its WebAuthn challenge and the
            pinned credential ids; payload and challenge are None for no item.

        Raises:
            ToolError from visible() for an item holding a text no prompt
            shows as signed, whatever source missed it.
        """
        visible(items)
        credentials = [key["id"] for key in self.keys()]
        if not items or not any(self.passkey_required(item) for item in items):
            return {"payload": None, "challenge": None, "credentials": credentials}
        request = signing.approval_payload([signing.item_hash(item) for item in items], secrets.token_hex(16), int(time.time()) + signing.lifetime(items))
        return {"payload": request, "challenge": signing.challenge(request), "credentials": credentials}

    def operator_proven(self, proof: object, item: dict) -> dict:
        """Args:
            proof: {"payload", "assertion"} the page sends for an act the hub
                runs itself as the operator.
            item: the hub's own item for that act.

        Returns:
            The proof, once a pinned key signed an unexpired approval listing
            the item, used here for the first time; UNSIGNED for no proof
            while passkey_required() lets the item pass without one.
        """
        if proof is None and not self.passkey_required(item):
            return dict(UNSIGNED)
        trust =verifier.Trust(approvers=self.approvers, replay=self.replay, origin=signing.origin_of(self.public_port))
        try:
            verifier.check(proof, item, "", trust, time.time())
        except signing.Refused as error:
            raise ToolError(f"not signed: {error}") from None
        return proof

    def still_signed(self, proof: dict, item: dict) -> None:
        """Raises:
            ToolError unless a pinned key signed the stored proof and it lists
            the item; expiry and replay held when the hub stored it.
        """
        try:
            if not verifier.listed(proof, item):
                raise signing.Refused("the signature does not list this item")
            passkey.verify_assertion(proof["assertion"], proof["payload"], verifier.pinned(self.approvers), signing.origin_of(self.public_port))
        except signing.Refused as error:
            raise ToolError(f"not signed: {error}") from None

    def covered(self, proof: object, signed: list[dict], now: float) -> dict | None:
        """Args:
            proof: {"payload", "assertion"} from the page, or None.
            signed: the executor items the approval must list.
            now: the current time in epoch seconds.

        Returns:
            The proof to relay, None when nothing needs a signature. The hub
            verifies the signature of a denial itself, since it acts on it;
            of an approval it checks the shape, and the executors verify,
            the hub itself for a choice answer when it sends it. An approval
            of a raw ask (signing.raw_ask()) must list that item alone.
        """
        if not signed:
            if proof is not None:
                raise ToolError("proof must be null when no item needs a signature")
            return None
        payload = approved_payload(proof, signed, now)
        for item in signed:
            if item["kind"] == "deny":
                self.operator_proven(proof, item)
        return {"payload": payload, "assertion": proof["assertion"]}

    def automate(self, kind_name: str, record: dict) -> None:
        """Args:
            kind_name: ask, review or decision; a commit or raw ask
                (signing.commit_ask()) is never granted by a rule and stays
                for the operator's own signature, nor is a decision with an
                option that binds a row (383).
            record: the request a stored rule may grant.
        """
        if withheld(kind_name, record):
            return
        now = time.time()
        subject = subject_of(kind_name, record, self.deciders(kind_name, record))
        stored = self.rules.listed()
        rule = next((rule for rule in stored if rule_matches(rule, kind_name, subject, now)), None)
        chosen = [rule] if rule is not None else covering_rules(stored, subject, now) if kind_name == "ask" else []
        if not chosen:
            return
        title = {"review": record.get("title"), "ask": f"{record.get('tool')} {record.get('command')}", "decision": record.get("question")}[kind_name]
        signed = None if kind_name == "decision" else subject["item"]
        item = {"kind": kind_name, "id": record["id"], "verb": "approve", "label": record.get("recommended", ""), "sha256": "", "title": shown(title)[:200], "gate": record.get("gate", ""), "signed": signed, "note": None}
        proof = chosen[0].get("proof") if len(chosen) == 1 else {verifier.RULES_KEY: [each["proof"] for each in chosen]}
        batch = self.batches.add([item], f"rule:{'+'.join(each['id'] for each in chosen)}", proof, self.apply)
        words = " · ".join(f"{each['kind']} {each['tool']} {each['pattern']}".replace("  ", " ") for each in chosen)
        self.log.add({"kind": "rule", "title": f"Rule grants: {item['title']}", "text": words, "ref": {"rule": chosen[0]["id"], "rules": [each["id"] for each in chosen], "batch": batch["id"], "item": item["id"]}})

    def apply(self, batch: dict) -> None:
        """Args:
            batch: its dismissals of a Match release first, through
                apply_dismissals(), then the rest settled item by item in
                settle_rank() order.
        """
        dismissed = [item for item in batch["items"] if item["verb"] == DISMISS_VERB]
        if dismissed:
            self.apply_dismissals({**batch, "items": dismissed})
        for item in sorted((item for item in batch["items"] if item["verb"] != DISMISS_VERB), key=settle_rank):
            try:
                outcome = self.settle_item(item, batch["proof"] if item["signed"] is not None else None)
            except (OSError, ToolError) as error:
                outcome = f"failed: {error}"
            verb = "Grant" if item["verb"] == "approve" else "Denial"
            label = f" → {item['label']}" if item["label"] else ""
            ref = {"kind": item["kind"], "id": item["id"], "verb": item["verb"], "source": batch["source"], "outcome": outcome}
            self.log.add({"kind": "approval", "title": f"{verb} {item['kind']}: {item['title']}{label}", "text": f"{outcome} ({batch['source']})", "ref": ref})

    def settle_review(self, item: dict, proof: dict | None) -> tuple[dict | None, bool]:
        """Returns:
            (record, changed) of the review item settles; an approval that
            changed it is told to the requesting agent (tell_approved()).
        """
        approve = item["verb"] == "approve"
        record = self.reviews.get(item["id"])
        if approve and record is not None and linked_status(record, time.time()) == "expired":
            record, changed = self.reviews.transition(item["id"], "approved", {"proof": proof, "decided": stamp()})
        else:
            record, changed = self.reviews.decide(item["id"], {"status": "approved" if approve else "rejected", "proof": proof})
        if changed and record["status"] == "approved":
            self.tell_approved(record, proof)
        return record, changed

    def settle_item(self, item: dict, proof: dict | None) -> str:
        approve = item["verb"] == "approve"
        if item["note"] is not None:
            return self.deny(item, proof)
        if item["kind"] == "operator":
            if item.get("handover"):
                return self.hand_over(item, proof)
            if item["label"]:
                return self.answer_row(item, proof)
            if (evidence := self.signed_evidence(item)) is None:
                return "refused: a payload file changed since the release"
            return repicked(item, self.council, self.scripts) or self.queue_job({**item, **evidence}, proof)
        if item["kind"] == "ask":
            if (record := self.asks.get(item["id"])) is None or ask_state(record, time.time())["status"] == "expired":
                return "expired"
            record, changed = self.asks.decide(item["id"], {"status": "allowed" if approve else "denied", "proof": proof})
        elif item["kind"] == "review":
            record, changed = self.settle_review(item, proof)
        elif item["signed"] is not None:
            return self.answer_choice(item, proof)
        else:
            record, changed = self.decisions.decide(item["id"], {"status": "decided", "choice": item["label"]})
        if record is None:
            return "unknown"
        if changed and record["status"] in VERDICTS:
            self.remember_hunks(item["kind"], item["id"], item["title"], VERDICTS[record["status"]])
        return record["status"] if changed else f"already {record['status']}"

    def requester(self, raw: dict, who: str) -> str:
        """Returns:
            The agent a denial addresses: the requester the inbox showed, or
            for a direct channel the claimed agent the operator picked
            instead; empty for every other item.

        Raises:
            Conflict when raw["to"] is neither, the requester sent back as
            raw["to"].
        """
        if raw["verb"] != "reject" or "channel" not in raw:
            return ""
        name = self.addressee(who)[0]
        if raw["to"] != name and not self.pickable(raw["channel"], raw["to"]):
            raise Conflict({"id": raw["id"], "status": "recipient changed", "to": name})
        return raw["to"]

    def operator_entry(self, raw: dict, tasks: dict[str, dict]) -> dict:
        """Args:
            raw: a checked inbox entry of kind operator.
            tasks: the register.

        Returns:
            The signed item of the operator row raw names, once its task,
            command and directory pass visible(); Conflict for an approval
            that does not name the disk need the row states now (476).
        """
        row = next((row for row in operator_rows(tasks) if row["task"] == raw["id"]), None)
        if row is None:
            raise Missing(str(raw["id"]))
        visible({name: row[name] for name in ("task", "command", "directory")})
        if row["check"] == "decision" and raw["verb"] == "approve":
            return self.row_answer_entry(raw, row, tasks)
        if raw["verb"] == "approve" and not runnable(row):
            raise ToolError("an operator row is approved only when it holds a directory and a command")
        if digest(row["command"]) != raw["sha256"] or (raw["verb"] == "approve" and raw.get("need_gb") != row["need_gb"]):
            raise Conflict({"id": row["task"], "status": "changed"})
        if row["task"] in self.open_jobs() and not (raw["verb"] == "reject" and self.declinable(row)):
            raise Conflict({"id": row["task"], "status": "queued"})
        bound = self.bound_of(row, raw)
        who = adder(tasks[row["task"]])
        item = self.relayable(inbox_item(raw, "", row["command"], "", operator_signed(row), self.requester(raw, who)), who, row, False)
        return picked_entry(raw, row, {**item, "bound": bound})

    def row_answer_entry(self, raw: dict, row: dict, tasks: dict[str, dict]) -> dict:
        """Returns:
            The signed item of a decision row answered with one of its option
            labels or one line of other text: the post row_answer_signed()
            builds to the row's agent.
        """
        if not picks(row, raw["label"]) or "payload" in raw or "params" in raw:
            raise ToolError("a decision row is approved with one of its option labels or one line of other text, and no payload")
        visible({"label": raw["label"]})
        if digest(row["command"]) != raw["sha256"]:
            raise Conflict({"id": row["task"], "status": "changed"})
        if answered(self.answers.get(row["task"]), row):
            raise Conflict({"id": row["task"], "status": "answered"})
        return self.relayable(inbox_item(raw, raw["label"], row["command"], "", row_answer_signed(row, adder(tasks[row["task"]]), raw["label"]), ""), "", row, False)

    def item_of(self, raw: object, tasks: dict[str, dict]) -> dict:
        if not isinstance(raw, dict):
            raise ToolError("every item must be an object with kind, id, verb, label and sha256, and a denial also channel, reason and to")
        kind_name, verb = raw.get("kind"), raw.get("verb")
        noted = verb == "reject" and (kind_name in DENIABLE or kind_name in (*NOTED, *LAPSING) and "channel" in raw)
        extra = tuple(key for key in ("payload", "params", "need_gb") if kind_name == "operator" and verb == "approve" and key in raw)
        expect(raw, (*ITEM_KEYS, *DENY_KEYS) if noted else (*ITEM_KEYS, *extra))
        if kind_name not in INBOX_KINDS or verb not in VERBS or not isinstance(raw["label"], str) or not isinstance(raw["sha256"], str):
            raise ToolError(f"kind must be one of {', '.join(INBOX_KINDS)}, verb approve or reject, label and sha256 text")
        if kind_name == "operator":
            return self.operator_entry(raw, tasks)
        if kind_name == "rule" and verb == "approve":
            raise ToolError("a rule request is accepted in its row, with the passkey signature over the rule itself")
        item_id = field(raw, "id")
        record = {"review": self.reviews, "ask": self.asks, "decision": self.decisions, "rule": self.rule_requests}[kind_name].get(item_id)
        if record is None:
            raise Missing(item_id)
        status = ask_state(record, time.time())["status"] if kind_name == "ask" else request_status(record, time.time()) if kind_name == "rule" else decision_status(record, time.time()) if kind_name == "decision" else linked_status(record, time.time())
        lapsed = status == "expired" and noted and kind_name in LAPSING
        renewed = kind_name == "review" and status == "expired" and verb == "approve"
        if status != "pending" and not lapsed and not renewed:
            raise Conflict({"id": item_id, "status": status})
        if verb == "approve" and kind_name in ("review", "ask"):
            self.drawn(kind_name, record)
        label = ""
        if kind_name == "decision" and not lapsed:
            if verb != "approve" or not picks(record, raw["label"]):
                raise ToolError("a decision is approved with one of its option labels, a multi decision with one or more of them in option order, or with one line of other text")
            visible([{"label": part} for part in raw["label"].split(PICKED)])
            label = raw["label"]
        if kind_name == "rule":
            return self.relayable(inbox_item(raw, "", f"Rule {request_words(record)}", "", shown_subject(raw, request_signed(record)), self.requester(raw, record["agent"])), record["agent"], record, False)
        title = {"review": record.get("title"), "ask": f"{record.get('tool')} {record.get('command')}", "decision": record.get("question")}[kind_name]
        subject = {"review": review_signed, "ask": ask_signed}[kind_name](record) if kind_name != "decision" else answer_signed(record, label)
        who = record["session"] if kind_name == "ask" else record.get("agent", "")
        return self.relayable(inbox_item(raw, label, title, record.get("gate", ""), shown_subject(raw, subject), self.requester(raw, who)), who, record, lapsed)

    def checked(self, raw: object) -> list[dict]:
        if not isinstance(raw, list) or not 1 <= len(raw) <= BATCH_LIMIT:
            raise ToolError(f"items must be a list of 1 to {BATCH_LIMIT} objects")
        tasks = read_register(self.council / REGISTER)
        items = [self.item_of(entry, tasks) for entry in raw]
        keys = distinct([(item["kind"], item["id"]) for item in items], "items must be distinct")
        green_or_bulk(items)
        handed = self.handed_items(items)
        items = [item for item in items if not rehanded(item, handed)]
        keys = distinct([(item["kind"], item["id"]) for item in items + handed], "two cards of this release start the same row, keep one of them")
        if any(self.batches.holds(kind_name, item_id) for kind_name, item_id in keys):
            raise Conflict({"status": "held"})
        return items + handed

    def released(self, raw: object) -> list[dict]:
        """Args:
            raw: the page's entries: inbox entries (checked()) and the dismiss
                entries (dismissable()) of a Match release, which one
                signature covers together.

        Returns:
            The batch items of the inbox entries, then of the dismissals.

        Raises:
            ToolError as checked() for no inbox entry and no dismissal, and
            for two items of one request.
        """
        dropped = [entry for entry in raw if dismiss_entry(entry)] if isinstance(raw, list) else []
        if not dropped:
            return self.checked(raw)
        kept = [entry for entry in raw if not dismiss_entry(entry)]
        items = (self.checked(kept) if kept else []) + self.dismissable(dropped)
        if len({(item["kind"], item["id"]) for item in items}) != len(items):
            raise ToolError("items must be distinct")
        return items

    def sign(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("items",))
        raw = payload["items"]
        if cleanup_request(raw):
            signed = self.deletable(raw)
        elif master_request(raw):
            signed = self.master_signables(raw)
        elif office_request(raw):
            signed = self.appointable(raw)
        elif task_request(raw):
            signed = self.task_changes(raw)
        elif gate_request(raw):
            signed = self.gate_changes(raw)
        elif queue_request(raw):
            signed = self.queue_changes(raw)
        elif github_request(raw):
            signed = self.github_changes(raw)
        elif cloud_request(raw):
            signed = self.cloud_changes(raw)
        elif source_request(raw):
            signed = self.source_changes(raw)
        elif schedule_request(raw):
            signed = self.schedule_changes(raw)
        elif notes_request(raw):
            signed = self.notes_changes(raw)
        elif lines_request(raw):
            signed = self.lines_changes(raw)
        elif prune_request(raw):
            signed = self.prune_changes(raw)
        elif settings_request(raw):
            signed = self.settings_changes(raw)
        elif dismiss_request(raw):
            signed = [item["signed"] for item in self.dismissable(raw)]
        elif enable_request(raw):
            signed = self.enable_items(raw)
            return {**self.challenge_for(signed), "enables": signed[0]["rule"]}
        else:
            signed = signed_of(self.released(raw))
        return self.challenge_for(signed)

    def approve(self, body: bytes) -> dict:
        """Args:
            body: {"items", "proof"}: the entries released() takes and the
                one passkey assertion over their signed items; the hub
                verifies the signature of every item it acts on itself (a
                dismissal, a choice answer, a row answer) here, on receipt,
                so a batch the hub settles late keeps a signature that was
                valid when the operator sent it.
        """
        payload = decode(body)
        expect(payload, ("items", "proof"))
        items = self.released(payload["items"])
        proof = self.covered(payload["proof"], signed_of(items), time.time())
        for item in items:
            if item["verb"] == DISMISS_VERB or hub_answers(item):
                self.operator_proven(proof, item["signed"])
        return self.batched(items, proof)

    def undo(self, batch_id: str) -> dict:
        batch = self.batches.undo(batch_id)
        self.log.add({"kind": "approval", "title": f"Undone: {", ".join(item["title"][:80] for item in batch["items"])}", "text": batch["source"], "ref": {"batch": batch_id}})
        return {"id": batch_id, "status": "undone"}
