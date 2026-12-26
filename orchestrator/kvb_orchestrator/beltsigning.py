"""Args:
    The passkey-signed belt field of requirement 311 in the principal sheet,
    and of an agent's ring 3 in the agent dialog (359): the hub verifies it
    before it has any effect, keeps it with its proof beside belts.json and
    lays it over the daily cache.

Returns:
    belt_key() and the BeltSigning mixin of the hub.
"""

from __future__ import annotations

import json
from collections.abc import Iterable

from . import belts
from .errors import ToolError, Unsigned
from .fields import decode, expect
from .humans import RECORD_ID
from .records import read_json, write_atomic

BELT_FIELDS = ("principal", "belt")


def belt_key(record: dict) -> str:
    """Returns:
        belts.human_key() of the person's GitHub login, the one key its belt is cached, signed and shown under; "" for
        a person without a login, who has no belt.
    """
    return belts.human_key(record["github"], False) if record["github"] else ""


class BeltSigning:
    def belt_view(self, record: dict, signed: dict[str, dict]) -> dict:
        """Returns:
            {key, after, signed} of the person: belt_key(), the audit slot
            its next signed belt names and the belt the operator signed for
            that key, "" for none.
        """
        key = belt_key(record)
        held = signed.get(record["id"])
        return {"key": key, "after": self.belt_slot(record["id"]) if key else 0, "signed": held["belt"] if held and held["key"] == key else ""}

    def agent_belt_views(self, names: Iterable[str]) -> dict[str, dict]:
        """Args:
            names: the agent names the page opens the agent dialog by.

        Returns:
            {name: {principal, key, after, signed}} for every name whose
            agent_key() an agent's signed belt may name (359): the principal
            and the belt key its ring 3 menu signs, the audit slot the next
            signed belt names and the belt the operator signed, "" for none.
        """
        signed = self.signed_belts()
        views = {}
        for name in names:
            key = belts.agent_key(name)
            if belts.agent_problem(key) is None:
                principal = belts.agent_principal(key)
                held = signed.get(principal)
                views[name] = {"principal": principal, "key": key, "after": self.belt_slot(principal), "signed": held["belt"] if held else ""}
        return views

    def belt_choices(self) -> dict:
        """Returns:
            {names, kind}: the belts the principal sheet offers and the kind
            of the item the passkey signs for one.
        """
        return {"names": list(belts.BELTS), "kind": belts.BELT_KIND}

    def belt_slot(self, principal: str) -> int:
        """Returns:
            The audit seq of the principal's newest belt row, 0 for none: the
            after its next signed belt names; read from the audit once per
            principal, then kept by keep_belt().
        """
        book = self.belt_book
        with book.lock:
            if principal not in book.slots:
                rows = self.audit.item_rows(belts.audit_item(principal))
                book.slots[principal] = rows[0]["seq"] if rows else 0
            return book.slots[principal]

    def verified_belt(self, principal: str, stored: object) -> dict | None:
        """Returns:
            The stored belt item of the principal once a pinned key signed it
            and it is the newest one: the newest belt row of the principal in
            the audit holds exactly it and its after names the row before, so
            a file written back from before a later change sets nothing; None
            otherwise.
        """
        item = stored.get("item") if isinstance(stored, dict) else None
        if belts.belt_problem(item) or item["principal"] != principal or not isinstance(stored.get("proof"), dict):
            return None
        rows = self.audit.item_rows(belts.audit_item(principal))
        if not rows or json.loads(rows[0]["payload"]) != item or item["after"] != (rows[1]["seq"] if len(rows) > 1 else 0):
            return None
        try:
            self.still_signed(stored["proof"], item)
        except (ToolError, KeyError, TypeError, ValueError, AttributeError):
            return None
        return item

    def signed_belts(self) -> dict[str, dict]:
        """Returns:
            By principal its verified signed belt item; the file is read and
            verified once, then every signed belt updates the cache.
        """
        book = self.belt_book
        with book.lock:
            if book.verified is None:
                raw = read_json(book.signed_file)
                entries = raw.get("principals") if isinstance(raw, dict) else None
                stored = entries.items() if isinstance(entries, dict) else ()
                book.verified = {principal: item for principal, held in stored if (item := self.verified_belt(principal, held)) is not None}
            return dict(book.verified)

    def belt_overrides(self, records: list[dict]) -> dict[str, str]:
        """Returns:
            {belt key: belt} of every verified signed belt whose person still
            holds the key it was signed for, and of every agent's (359); a
            removed person, a changed login and a cleared belt set nothing.
        """
        keys = {record["id"]: belt_key(record) for record in records}
        return {item["key"]: item["belt"] for principal, item in self.signed_belts().items() if item["belt"] and (keys.get(principal) == item["key"] or principal == belts.agent_principal(item["key"]))}

    def belts_shown(self, names: Iterable[str]) -> dict[str, dict]:
        """Returns:
            The state's belts: BeltBook.shown() of names with the signed belt
            fields laid over the daily cache.
        """
        return self.belt_book.shown(names, self.belt_overrides(self.person_records()))

    def belt_change(self, payload: dict) -> tuple[dict, str]:
        """Returns:
            (belts.belt_item(), name) for the payload: the belt key of the
            person or of the agent (359) it names, the belt and the audit slot
            it is signed into, and whose belt it is; ToolError for no
            confirmed person, a person without a GitHub login, an agent
            principal whose key agent_problem() refuses, or no belt.
        """
        principal = payload["principal"]
        if isinstance(principal, str) and principal.startswith(belts.AGENT_PRINCIPAL):
            key = name = principal.removeprefix(belts.AGENT_PRINCIPAL)
            problem = belts.agent_problem(key)
            if problem:
                raise ToolError(f"principal: {problem}")
        else:
            record = self.humans.get(principal) if isinstance(principal, str) and RECORD_ID.fullmatch(principal) else None
            if record is None:
                raise ToolError("principal must name a confirmed person record or an agent by its belt key")
            key, name = belt_key(record), record["name"]
            if not key:
                raise ToolError(f"{name} has no GitHub login, so no belt")
        item = belts.belt_item(principal, key, payload["belt"], self.belt_slot(principal))
        problem = belts.belt_problem(item)
        if problem:
            raise ToolError(f"belt: {problem}")
        return item, name

    def sign_belt(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, BELT_FIELDS)
        return self.challenge_for([self.belt_change(payload)[0]])

    def keep_belt(self, item: dict, proof: dict) -> None:
        book = self.belt_book
        with book.lock:
            current = self.signed_belts()
            raw = read_json(book.signed_file)
            entries = raw["principals"] if isinstance(raw, dict) and isinstance(raw.get("principals"), dict) else {}
            entries[item["principal"]] = {"item": item, "proof": proof}
            write_atomic(book.signed_file, json.dumps({"principals": entries}).encode("utf-8"))
            row = self.audit.append(belts.BELT_AUDIT, "operator", belts.audit_item(item["principal"]), item)
            book.verified = {**current, item["principal"]: item}
            book.slots[item["principal"]] = row["seq"]

    def confirm_belt(self, body: bytes) -> dict:
        """Args:
            body: {principal, belt, proof}: the person record or the agent
                principal (359), the belt the operator picked in the principal
                sheet or the agent's ring 3 menu ("" lets the score decide
                again) and the proof over belts.belt_item(); a missing proof
                counts as none.

        Returns:
            {principal, key, belt} once a pinned key signed exactly this item,
            used here for the first time; Unsigned (403) for no proof or one
            no pinned key signed, which keeps nothing.
        """
        payload = {"proof": None, **decode(body)}
        expect(payload, (*BELT_FIELDS, "proof"))
        with self.belt_book.lock:
            item, name = self.belt_change(payload)
            try:
                proof = self.operator_proven(payload["proof"], item)
            except ToolError as error:
                raise Unsigned(str(error)) from None
            self.keep_belt(item, proof)
        ref = {"agent": item["key"]} if item["principal"] == belts.agent_principal(item["key"]) else {"person": item["principal"]}
        self.log.add({"kind": "approval", "title": f"Belt of {name}: {item['belt'] or 'the score'}", "text": item["key"], "ref": ref})
        return {"principal": item["principal"], "key": item["key"], "belt": item["belt"]}
