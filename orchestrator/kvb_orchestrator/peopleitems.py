from __future__ import annotations

import re
from dataclasses import dataclass

from .accounts import EMAIL
from .clientfacts import LOGIN, OP_IDENTITY, OP_USER, RECORD_ID
from .oidc import sso_identity
from .people import IDENTITY_KINDS, roles_problem
from .signed import channelitems, notes, signing
from .signed import matrix_shapes as shapes

PERSON_KIND = "person"
PERSON_KEYS = ("kind", "action", "id", "name", "github", "openproject", "matrix")
PERSON_FIELDS = ("name", "github", "openproject", "matrix")
PERSON_IDS = ("github", "openproject", "matrix")
PERSON_ACTIONS = ("add", "remove")
NODE = "person:"
NAME = re.compile(r"(?=[^\x00-\x1f\x7f]*\S)[^\x00-\x1f\x7f]{1,120}")
GRAVATAR_KIND = "gravatar"
GRAVATAR_KEYS = ("kind", "email")
PRINCIPAL_KIND = "principal"
ROLES_JOIN = ","
IDENTITY_KIND = "identity"
IDENTITY_KEYS = ("kind", "action", "identity", "value", "person")
IDENTITY_ACTIONS = ("assign", "release")
ID_SHAPES = {
    "github": (LOGIN.fullmatch, "github must be a GitHub login"),
    "openproject": (OP_USER.fullmatch, "openproject must be the numeric id of an OpenProject user"),
    "matrix": (shapes.matrix_user, "matrix must be a Matrix user id @localpart:server"),
}


@dataclass(frozen=True, slots=True)
class PersonFields:
    """Args:
        name: the person's shown name.
        github: the GitHub login, "" for none.
        openproject: the OpenProject user id as digits, "" for none.
        matrix: the Matrix user id, "" for none.
    """

    name: str
    github: str
    openproject: str
    matrix: str


def text_item(item: object, keys: tuple[str, ...], kind: str) -> bool:
    """Returns:
        Whether item is an object of exactly keys, all text, with that kind.
    """
    return isinstance(item, dict) and set(item) == set(keys) and item["kind"] == kind and all(isinstance(item[key], str) for key in keys)


def person_item(action: str, record_id: str, fields: PersonFields) -> dict:
    """Args:
        action: add for a new record, remove for a stored one.
        record_id: "" for add, the stored record's id for remove.
        fields: the person's name and ids.

    Returns:
        The item the operator's passkey signs; the hub stores or drops a
        person record only after a pinned key signed it.
    """
    return {"kind": PERSON_KIND, "action": action, "id": record_id, **{key: getattr(fields, key) for key in PERSON_FIELDS}}


def person_ids_problem(item: dict) -> str | None:
    """Returns:
        Why the ids of a person_item() are refused, or None: the first one
        given in another shape than its service's, or none given at all.
    """
    misshapen = next((wrong for key, (shaped, wrong) in ID_SHAPES.items() if item[key] and not shaped(item[key])), None)
    if misshapen is None and not any(item[key] for key in PERSON_IDS):
        return "a person names at least one of a GitHub login, an OpenProject user and a Matrix id"
    return misshapen


def person_problem(item: object) -> str | None:
    """Returns:
        Why item is no valid person_item(), or None: each id is optional,
        but a record names at least one.
    """
    if not text_item(item, PERSON_KEYS, PERSON_KIND):
        return f"a person holds exactly {', '.join(PERSON_KEYS)} as text with kind {PERSON_KIND}"
    if item["action"] not in PERSON_ACTIONS:
        return f"action must be one of {', '.join(PERSON_ACTIONS)}"
    if (item["action"] == "add") != (item["id"] == "") or (item["id"] and not RECORD_ID.fullmatch(item["id"])):
        return "add names no id, remove the 16-hex id of the stored record"
    if not NAME.fullmatch(item["name"]):
        return "name must be one line of 1 to 120 characters"
    return person_ids_problem(item) or signing.encoding_problem(item, PERSON_KIND) or signing.hidden_problem(item, PERSON_KIND)


def identity_problem(kind: object, value: object) -> str | None:
    """Returns:
        Why value is no identity of kind, or None: a git author e-mail or a
        Claude account's e-mail, a GitHub login, a Matrix user id, the
        digits of an OpenProject user, with @ and the name of a further
        instance (375), or an SSO identity, issuer|subject
        (228).
    """
    if kind not in IDENTITY_KINDS:
        return f"identity must be one of {', '.join(IDENTITY_KINDS)}"
    if not isinstance(value, str):
        return "value must be text"
    shapes_of = {"git_email": EMAIL.fullmatch, "claude": EMAIL.fullmatch, "github": LOGIN.fullmatch, "openproject": OP_IDENTITY.fullmatch, "matrix": shapes.matrix_user, "sso": sso_identity, "email": channelitems.ADDRESS.fullmatch, "radio": notes.a_name}
    shaped = shapes_of[kind](value)
    return None if shaped else f"value is no {kind} identity"


def identity_item(action: str, identity: str, value: str, person: str) -> dict:
    """Args:
        action: assign moves the identity to person, release drops it from
            whichever person holds it.
        identity: one of IDENTITY_KINDS.
        value: the e-mail, login, Matrix id or OpenProject user id.
        person: the 16-hex id of the person for assign, "" for release.

    Returns:
        The item the operator's passkey signs before the hub changes the
        mapping.
    """
    return {"kind": IDENTITY_KIND, "action": action, "identity": identity, "value": value, "person": person}


def identity_item_problem(item: object) -> str | None:
    if not text_item(item, IDENTITY_KEYS, IDENTITY_KIND):
        return f"an identity change holds exactly {', '.join(IDENTITY_KEYS)} as text with kind {IDENTITY_KIND}"
    if item["action"] not in IDENTITY_ACTIONS:
        return f"action must be one of {', '.join(IDENTITY_ACTIONS)}"
    if (item["action"] == "assign") != bool(RECORD_ID.fullmatch(item["person"])) or (item["action"] == "release" and item["person"]):
        return "assign names the 16-hex id of a person, release names none"
    return identity_problem(item["identity"], item["value"]) or signing.encoding_problem(item, IDENTITY_KIND) or signing.hidden_problem(item, IDENTITY_KIND)


def principal_item(record_id: str, scope: str, roles: list[str]) -> dict:
    """Args:
        record_id: the 16-hex id of a person record.
        scope: internal or external.
        roles: the roles it holds, as people.roles_problem() accepts them.

    Returns:
        The item the operator's passkey signs before the hub changes the
        principal's scope or roles; the roles join to one text.
    """
    return {"kind": PRINCIPAL_KIND, "id": record_id, "scope": scope, "roles": ROLES_JOIN.join(roles)}


def principal_problem(record_id: object, scope: object, roles: object) -> str | None:
    if not isinstance(record_id, str) or not RECORD_ID.fullmatch(record_id):
        return "id must be the 16-hex id of a person record"
    return roles_problem(scope, roles)


def gravatar_item(email: str) -> dict:
    """Args:
        email: the operator's Gravatar e-mail, "" to forget it.

    Returns:
        The item the operator's passkey signs before the hub keeps it.
    """
    return {"kind": GRAVATAR_KIND, "email": email}


def gravatar_problem(item: object) -> str | None:
    if not text_item(item, GRAVATAR_KEYS, GRAVATAR_KIND):
        return f"the item holds exactly kind {GRAVATAR_KIND} and email as text"
    if item["email"] and not EMAIL.fullmatch(item["email"]):
        return "email must be an address like name@example.org, or empty"
    return signing.hidden_problem(item, GRAVATAR_KIND)
