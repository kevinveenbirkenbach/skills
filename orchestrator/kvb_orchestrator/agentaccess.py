from __future__ import annotations

import re

from . import agentkeys
from .council import CLASSES, agent
from .fields import NAME_LIMIT

ACCESS_KIND = "principal-access"
EXTERNAL_KIND = "external-agent"
TOKEN_KIND = "principal-token"
ASSIGN_KIND = "task-assign"
AREAS = ("memory", "rasci", "queue", "repos", "secrets")
LEVELS = ("none", "read", "write")
LABELS = ("private", "team", "shared")
LEAVING = "shared"
ASSIGN = "assign"
ACCESS_KEYS = ("kind", "principal", "name", "key", "read", "post", "scopes", "assignable", "after")
TOKEN_KEYS = ("kind", "principal", "token", "after")
PRINCIPAL = re.compile(r"[0-9a-f]{16}")
NO_PRINCIPAL = "principal must name a confirmed principal"
RADIO_NAME = re.compile(r"[A-Za-z0-9._-]+(?: [A-Za-z0-9._-]+)*")
SCALAR = "scalar"
SCHEMA = "schema"
PROPERTY = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
SCHEMA_WORDS = {
    "type": SCALAR, "description": SCALAR, "enum": [SCALAR], "required": [SCALAR], "additionalProperties": SCALAR, "items": SCHEMA,
    "minimum": SCALAR, "maximum": SCALAR, "minItems": SCALAR, "maxItems": SCALAR, "minLength": SCALAR, "maxLength": SCALAR,
}


def access_item(principal: str, external: bool, fields: dict, after: int) -> dict:
    """Args:
        external: whether the principal's scope is external; its item is
            of EXTERNAL_KIND.
        fields: name, key, read, post, scopes and assignable as the page
            sent them; name is the principal's radio name.
        after: the audit seq of the newest access row of the principal
            before this change, 0 for none.
    """
    return {"kind": EXTERNAL_KIND if external else ACCESS_KIND, "principal": principal, **{name: fields.get(name) for name in ACCESS_KEYS[2:-1]}, "after": after}


def channels_wrong(value: object) -> bool:
    return not isinstance(value, list) or value != [name for name in CLASSES if name in value]


def name_problem(name: object) -> str | None:
    """Returns:
        Why name cannot be a principal's radio name, or None: printable
        ASCII words of letters, digits, dot, underscore and hyphen, single
        spaces between them, at most NAME_LIMIT characters, as
        council.agent() leaves it.
    """
    if not isinstance(name, str) or len(name) > NAME_LIMIT or not RADIO_NAME.fullmatch(name) or agent(name) != name:
        return f"name must be 1 to {NAME_LIMIT} ASCII letters, digits, dots, underscores and hyphens in single-spaced words, without a session suffix"
    return None


def access_problem(item: object) -> str | None:
    """Returns:
        Why item is no access_item() the hub keeps, or None: the radio name
        passes name_problem(); every principal holds an Ed25519 key, so
        each of its requests is signed and taken once; channels are CLASSES
        in their order, each once; every area holds one of LEVELS.
    """
    if not isinstance(item, dict) or tuple(item) != ACCESS_KEYS or item["kind"] not in (ACCESS_KIND, EXTERNAL_KIND):
        return f"an access item holds exactly {', '.join(ACCESS_KEYS)}"
    if not isinstance(item["principal"], str) or not PRINCIPAL.fullmatch(item["principal"]):
        return NO_PRINCIPAL
    problem = name_problem(item["name"])
    if problem:
        return problem
    if agentkeys.raw_key(item["key"]) is None:
        return "every principal signs each request: key must be an Ed25519 public key as 43 base64url characters, of no small order"
    if channels_wrong(item["read"]) or channels_wrong(item["post"]):
        return f"read and post list channels of {', '.join(CLASSES)}, each once, in that order"
    if not isinstance(item["scopes"], dict) or set(item["scopes"]) != set(AREAS) or any(item["scopes"][area] not in LEVELS for area in AREAS):
        return f"scopes name each of {', '.join(AREAS)} with one of {', '.join(LEVELS)}"
    if not isinstance(item["assignable"], bool):
        return "assignable must be true or false"
    return after_problem(item["after"])


def after_problem(after: object) -> str | None:
    return None if type(after) is int and after >= 0 else "after must be the audit seq the sheet showed"


def token_item(principal: str, digest: str, after: int) -> dict:
    """Args:
        digest: agentkeys.token_digest() of the token the page drew, "" to
            revoke; the hub never sees the token itself.
    """
    return {"kind": TOKEN_KIND, "principal": principal, "token": digest, "after": after}


def token_problem(item: object) -> str | None:
    if not isinstance(item, dict) or tuple(item) != TOKEN_KEYS or item["kind"] != TOKEN_KIND:
        return f"a token item holds exactly {', '.join(TOKEN_KEYS)}"
    if not isinstance(item["principal"], str) or not PRINCIPAL.fullmatch(item["principal"]):
        return NO_PRINCIPAL
    if item["token"] != "" and not (isinstance(item["token"], str) and agentkeys.DIGEST.fullmatch(item["token"])):
        return "token must be the sha256 hex digest of the token the page drew, or empty to revoke it"
    return after_problem(item["after"])


def assign_item(task: str, principal: str) -> dict:
    return {"kind": ASSIGN_KIND, "task": task, "principal": principal}


def allows(scopes: object, area: str, wanted: str) -> bool:
    """Returns:
        Whether scopes grant at least wanted in area; an area that is not
        set, or set to anything but one of LEVELS, holds LEVELS[0].
    """
    held = scopes.get(area) if isinstance(scopes, dict) else None
    return LEVELS.index(held if held in LEVELS else LEVELS[0]) >= LEVELS.index(wanted)


def learning_rows(raw: object) -> list[dict]:
    """Returns:
        {id, text, label} of each learning of {"learnings": [...]}; a label
        that is missing or unknown reads as private.
    """
    rows = raw.get("learnings") if isinstance(raw, dict) else None
    found = [row for row in rows if isinstance(row, dict) and isinstance(row.get("id"), str) and isinstance(row.get("text"), str)] if isinstance(rows, list) else []
    return [{"id": row["id"], "text": row["text"], "label": row["label"] if row.get("label") in LABELS else LABELS[0]} for row in found]


def leaving(rows: list[dict]) -> list[dict]:
    return [row for row in rows if row["label"] == LEAVING]


def offers(item: dict | None) -> list[str]:
    """Returns:
        The actions the sheet offers for the principal: assign only when
        its signed access holds assignable.
    """
    return [ASSIGN] if item and item["assignable"] is True else []


def allowed(value: object, shape: object) -> object:
    """Args:
        shape: SCALAR for a string, number, boolean or null; SCHEMA for a
            JSON schema of SCHEMA_WORDS, its properties named by PROPERTY,
            each a SCHEMA again; a dict of the keys kept, each with its
            shape; a list of one shape, that of every entry.

    Returns:
        value with nothing shape does not name, at any depth: a key it does
        not list is dropped, a value of another shape reads as None.
    """
    if shape == SCHEMA:
        kept = allowed(value, SCHEMA_WORDS)
        properties = value.get("properties") if isinstance(value, dict) else None
        if kept is not None and isinstance(properties, dict):
            kept["properties"] = {name: allowed(inner, SCHEMA) for name, inner in properties.items() if isinstance(name, str) and PROPERTY.fullmatch(name)}
        return kept
    if shape == SCALAR:
        return value if value is None or isinstance(value, str | int | float | bool) else None
    if isinstance(shape, dict):
        return {key: allowed(value[key], inner) for key, inner in shape.items() if key in value} if isinstance(value, dict) else None
    return [allowed(entry, shape[0]) for entry in value] if isinstance(value, list) else None
