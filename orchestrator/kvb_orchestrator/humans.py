from __future__ import annotations

import re
import time

from .clientfacts import AVATAR_KEY, HUMANS_WANTED, LOGIN, OPERATOR_KEY, RECORD_ID
from .errors import Conflict, Missing, ToolError
from .fields import decode, expect
from .github import GITHUB, GITHUB_FILE, served
from .instances import users as openproject_people
from .matrixmessages import MATRIX_CLIENT, MatrixMessages
from .participants import (
    OPENPROJECT,
    github_authors,
    held,
    openproject_users,
    participants,
    sample,
    suggestions,
)
from .people import folded
from .peopleitems import (
    NODE,
    PERSON_FIELDS,
    PERSON_IDS,
    PERSON_KIND,
    PersonFields,
    gravatar_item,
    gravatar_problem,
    identity_item,
    identity_item_problem,
    identity_problem,
    person_item,
    person_problem,
    principal_item,
    principal_problem,
    shapes,
)
from .records import read_json

__all__ = [
    "AVATAR_ROUTE", "BELT_ROUTE", "BELT_SIGN", "GRAVATAR_KEY", "HUMANS_ROUTE", "HUMANS_WANTED", "HUMAN_ACTIONS", "IDENTITIES_ROUTE",
    "IDENTITIES_SIGN", "LOGIN", "MATRIX_CLIENT", "MATRIX_JOBS", "NODE", "RECORD_ID", "Humans", "github_authors", "identity_item",
    "identity_item_problem", "identity_problem", "openproject_users", "participants", "person_item", "person_problem", "principal_item",
    "principal_problem", "sample", "shapes", "suggestions",
]

OPENPROJECT_FILE = "openproject.json"
MATRIX_SHOWN = 20
HUMANS_ROUTE = "/api/humans"
HUMANS_SIGN = "/api/humans/sign"
AVATAR_ROUTE = re.compile(rf"/api/humans/({AVATAR_KEY})/avatar")
GRAVATAR_KEY = "gravatar_email"
GRAVATAR_SIGN = "/api/humans/operator/sign"
GRAVATAR_ROUTE = "/api/humans/operator"
IDENTITIES_ROUTE = "/api/humans/identities"
IDENTITIES_SIGN = "/api/humans/identities/sign"
PRINCIPAL_ROUTE = "/api/humans/principal"
PRINCIPAL_SIGN = "/api/humans/principal/sign"
MATRIX_ROUTE = "/api/matrix"
MATRIX_SIGN = "/api/matrix/sign"
MATRIX_JOBS = "/api/matrix/jobs"
BELT_SIGN = "/api/humans/belt/sign"
BELT_ROUTE = "/api/humans/belt"
HUMAN_ACTIONS = {
    HUMANS_SIGN: "sign_person", HUMANS_ROUTE: "confirm_person", IDENTITIES_SIGN: "sign_identity", IDENTITIES_ROUTE: "confirm_identity",
    GRAVATAR_SIGN: "sign_gravatar", GRAVATAR_ROUTE: "confirm_gravatar", MATRIX_SIGN: "sign_matrix", MATRIX_ROUTE: "send_matrix",
    PRINCIPAL_SIGN: "sign_principal", PRINCIPAL_ROUTE: "confirm_principal", BELT_SIGN: "sign_belt", BELT_ROUTE: "confirm_belt",
}
PRINCIPAL_FIELDS = ("id", "scope", "roles")
IDENTITY_FIELDS = ("action", "identity", "value", "person")


def node_of(record: dict, avatar: bool, rows: list[dict], belt: dict) -> dict:
    """Args:
        record: a person record.
        avatar: whether a picture of the person is kept.
        rows: its Matrix messages, oldest first.
        belt: {key, after, signed}: beltsigning.belt_key(), the audit slot its next signed belt names and the belt the operator
            signed for it, "" for none.

    Returns:
        The person as a principal of the Agents graph, the shape of a
        session's node (scope and roles included) plus person (its ids,
        every identity it holds, whether an avatar is kept and belt) and
        matrix (its last MATRIX_SHOWN messages, oldest first).
    """
    names = list(dict.fromkeys(name for name in (record["name"], record["github"], record["matrix"]) if name))
    person = {**{key: record[key] for key in ("id", *PERSON_IDS)}, "identities": record.get("identities", [])}
    return {
        "id": f"{NODE}{record['id']}", "kind": PERSON_KIND, "parent": None, "label": record["name"], "names": names,
        "timeline": [{"name": record["name"], "since": record["created_ts"]}], "tasks": [], "claims": [], "scope": record["scope"], "roles": record["roles"],
        "person": {**person, "avatar": avatar, "belt": belt}, "matrix": rows[-MATRIX_SHOWN:],
    }


def matrix_row(record: dict) -> dict:
    return {key: record.get(key) for key in ("id", "direction", "text", "status", "output", "created_ts")}


class Humans(MatrixMessages):
    def person_records(self) -> list[dict]:
        return self.humans.listed()

    def human_view(self) -> dict:
        """Returns:
            {people, participants, operator, matrix, belt}: every confirmed
            person as node_of(), every participant() with the person it maps
            to and, unmapped, the key of its cached picture ("" for none),
            operator {avatar}: whether a picture of the operator is cached,
            the Matrix status the host client reported last, and belt
            {names, kind}: the belts the principal sheet offers and the kind
            of the item the passkey signs for one.
        """
        by_person: dict[str, list[dict]] = {}
        for record in self.matrix.listed():
            by_person.setdefault(record["person"], []).append(matrix_row(record))
        records = self.person_records()
        signed = self.signed_belts()
        people = [node_of(record, self.kept_avatar(record) is not None, sorted(by_person.get(record["id"], []), key=lambda row: row["created_ts"]), self.belt_view(record, signed)) for record in records]
        operator = {"avatar": self.kept_picture(self.operator_avatar(), "") is not None}
        return {"people": people, "participants": self.participant_rows(records), "operator": operator, "matrix": self.matrix_status(), "belt": self.belt_choices()}

    def sampled_participants(self, records: list[dict]) -> list[dict]:
        github = sample(self.kept / GITHUB / GITHUB_FILE)
        accounts = [account["email"] for account in self.accounts.ledger.listed() if isinstance(account.get("email"), str)]
        return participants(records, github_authors(github if isinstance(github, dict) else {}), openproject_people(self.kept / OPENPROJECT), accounts)

    def humans_page(self) -> dict:
        """Returns:
            human_view() plus suggestions() from the GitHub sample and the
            OpenProject sample.
        """
        view = served(self.kept / GITHUB, "")
        users = openproject_users(read_json(self.kept / OPENPROJECT / OPENPROJECT_FILE))
        return {**self.human_view(), "suggestions": suggestions(github_authors(view), users, self.person_records())}

    def gravatar_change(self, payload: dict) -> dict:
        email = payload["email"].strip() if isinstance(payload["email"], str) else payload["email"]
        item = gravatar_item(email)
        problem = gravatar_problem(item)
        if problem:
            raise ToolError(f"gravatar: {problem}")
        return item

    def sign_gravatar(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("email",))
        return self.challenge_for([self.gravatar_change(payload)])

    def confirm_gravatar(self, body: bytes) -> dict:
        """Args:
            body: {"email", "proof"}: the operator's Gravatar e-mail, "" to
                forget it, and the proof over gravatar_item().

        Returns:
            {"email"}: the e-mail kept, once a pinned key signed it.
        """
        payload = decode(body)
        expect(payload, ("email", "proof"))
        item = self.gravatar_change(payload)
        proof = self.operator_proven(payload["proof"], item)
        self.humans.keep_profile(GRAVATAR_KEY, item["email"], proof, time.time())
        self.log.add({"kind": "approval", "title": "Gravatar e-mail set" if item["email"] else "Gravatar e-mail removed", "text": "", "ref": {"person": OPERATOR_KEY}})
        return {"email": item["email"]}

    def person_change(self, payload: dict) -> dict:
        item = person_item(payload.get("action"), payload.get("id"), PersonFields(*(payload.get(key) for key in PERSON_FIELDS)))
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
            clash = next((record for record in records if item[key] and folded(item[key]) in held([record], key)), None)
            if clash is not None:
                raise Conflict({"reason": f"{clash['name']} already holds {key} {item[key]}", "id": clash["id"]})

    def identity_change(self, payload: dict) -> dict:
        item = identity_item(*(payload.get(key) for key in IDENTITY_FIELDS))
        problem = identity_item_problem(item)
        if problem:
            raise ToolError(f"identity: {problem}")
        if item["action"] == "assign" and self.humans.get(item["person"]) is None:
            raise ToolError("person must name a confirmed person record")
        if item["action"] == "release" and self.humans.holder(item["identity"], item["value"]) is None:
            raise ToolError(f"no person holds {item['identity']} {item['value']}")
        return item

    def sign_identity(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, IDENTITY_FIELDS)
        return self.challenge_for([self.identity_change(payload)])

    def confirm_identity(self, body: bytes) -> dict:
        """Args:
            body: the identity_item() fields and the proof over that item.

        Returns:
            {identity, value, person, before}: the mapping after the change
            and the person that held the identity before ("" for none), only
            once a pinned key signed exactly this item, used here for the
            first time.
        """
        payload = decode(body)
        expect(payload, (*IDENTITY_FIELDS, "proof"))
        item = self.identity_change(payload)
        proof = self.operator_proven(payload["proof"], item)
        try:
            before = self.humans.assign(item["identity"], item["value"], item["person"], proof) if item["action"] == "assign" else self.humans.release(item["identity"], item["value"])
        except KeyError:
            raise Missing(item["person"]) from None
        target = self.humans.get(item["person"]) if item["person"] else None
        title = f"Identity mapped to {target['name']}" if target else "Identity released"
        self.log.add({"kind": "approval", "title": title, "text": f"{item['identity']} {item['value']}", "ref": {"person": item["person"] or before or ""}})
        return {"identity": item["identity"], "value": item["value"], "person": item["person"], "before": before or ""}

    def principal_change(self, payload: dict) -> dict:
        problem = principal_problem(payload["id"], payload["scope"], payload["roles"])
        if problem:
            raise ToolError(f"principal: {problem}")
        if self.humans.get(payload["id"]) is None:
            raise ToolError("id must name a confirmed person record")
        return principal_item(payload["id"], payload["scope"], payload["roles"])

    def sign_principal(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, PRINCIPAL_FIELDS)
        return self.challenge_for([self.principal_change(payload)])

    def confirm_principal(self, body: bytes) -> dict:
        """Args:
            body: {"id", "scope", "roles", "proof"}: the person record, its
                new scope and roles (a list in ROLES order) and the proof
                over principal_item().

        Returns:
            {id, scope, roles, before}: the principal after the change and
            its scope and roles before, only once a pinned key signed
            exactly this item, used here for the first time.
        """
        payload = decode(body)
        expect(payload, (*PRINCIPAL_FIELDS, "proof"))
        item = self.principal_change(payload)
        self.operator_proven(payload["proof"], item)
        record = self.humans.get(item["id"])
        if record is None or not self.humans.keep_principal(item["id"], payload["scope"], payload["roles"]):
            raise Missing(item["id"])
        self.sync_radio_acl()
        self.log.add({"kind": "approval", "title": f"Principal changed: {record['name']}", "text": f"{item['scope']} · {item['roles']}", "ref": {"person": item["id"]}})
        return {"id": item["id"], "scope": item["scope"], "roles": payload["roles"], "before": {"scope": record["scope"], "roles": record["roles"]}}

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
            time. A removal forgets the person twice: first, so one that
            broke off can be signed again, and last for what came in
            meanwhile.
        """
        payload = decode(body)
        expect(payload, ("action", "id", *PERSON_FIELDS, "proof"))
        item = self.person_change(payload)
        proof = self.operator_proven(payload["proof"], item)
        if item["action"] == "remove":
            self.forget_person(item["id"])
            self.humans.remove(item["id"])
            self.sync_radio_acl()
            self.log.add({"kind": "approval", "title": f"Person removed: {item['name']}", "text": "", "ref": {"person": item["id"]}})
            self.forget_person(item["id"])
            return {"id": item["id"], "action": "remove"}
        fields = {key: item[key] for key in PERSON_FIELDS}
        record = self.humans.add_checked({**fields, "proof": proof, "created_ts": time.time()}, lambda records: self.unique_person(item, records))
        self.log.add({"kind": "approval", "title": f"Person confirmed: {item['name']}", "text": " · ".join(item[key] for key in PERSON_IDS if item[key]), "ref": {"person": record["id"]}})
        return {"id": record["id"], "action": "add"}
