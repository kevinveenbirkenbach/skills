"""The signed items of channels, which the hub and its clients check the same way here (373, 374)."""

from __future__ import annotations

import re

import matrix_jobs
import notes
import signing

CHANNEL_KIND, SOURCE_KIND, MAIL_KIND = "channel", "circle-source", "mail"
SET, DROP = "set", "drop"
RADIO, MATRIX, MAIL = "radio", "matrix", "mail"
TRANSPORTS = (RADIO, MATRIX, MAIL)
OPENPROJECT = "openproject"
SOURCES = (MATRIX, OPENPROJECT)
CHANNEL_KEYS = ("kind", "action", "channel", "name", "circles", "transports")
SOURCE_KEYS = ("kind", "circle", "source", "target")
MAIL_KEYS = ("kind", "person", "address", "subject", "text", "thread", "place")
ROOM = re.compile(r"![^\x00-\x20\x7f]{1,254}")
GROUP = re.compile(r"[1-9][0-9]{0,8}")
NOTHING = re.compile("")
ADDRESS = re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?")
REFERENCE = re.compile(r"[a-z2-7]{26}")
CARRIER = re.compile(rf"<({matrix_jobs.THREAD.pattern})-({REFERENCE.pattern})@[A-Za-z0-9.-]{{1,253}}>")
CIRCLES_LIMIT = 50
SUBJECT_LIMIT = 200
PLACES = 1000


def channel_item(action: str, channel: str, name: str, circles: list[str], transports: list[str]) -> dict:
    """Args:
        action: SET writes the channel as it is given, DROP ends it.
        channel: its id, in the shape of a circle's.
        name: what people read.
        circles: the circles it reaches.
        transports: the TRANSPORTS its messages go out on, in that order.

    Returns:
        The item the operator's passkey signs.
    """
    return {"kind": CHANNEL_KIND, "action": action, "channel": channel, "name": name, "circles": circles, "transports": transports}


def source_item(circle: str, source: str, target: str) -> dict:
    """Args:
        source: one of SOURCES, "" to end the mapping.
        target: the room or space of Matrix, or the number of the group of
            OpenProject, whose members the circle mirrors.
    """
    return {"kind": SOURCE_KIND, "circle": circle, "source": source, "target": target}


def mail_item(person: str, address: str, subject: str, text: str, carrier: tuple[str, int]) -> dict:
    """Args:
        person: the record id of who gets it.
        address: their address.
        carrier: the thread's id and the place of this recipient in it.
    """
    return {"kind": MAIL_KIND, "person": person, "address": address, "subject": subject, "text": text, "thread": carrier[0], "place": carrier[1]}


def listed_once(value: object, limit: int) -> bool:
    return isinstance(value, list) and all(isinstance(entry, str) for entry in value) and len(set(value)) == len(value) <= limit


def an_id(value: object) -> bool:
    return isinstance(value, str) and notes.CIRCLE_ID.fullmatch(value) is not None


def a_subject(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value) <= SUBJECT_LIMIT and value.isprintable()


def a_reference(value: object) -> bool:
    return isinstance(value, str) and REFERENCE.fullmatch(value) is not None


def a_place(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value < PLACES


def a_target(source: object, target: object) -> bool:
    shapes = {"": NOTHING, MATRIX: ROOM, OPENPROJECT: GROUP}
    return isinstance(source, str) and source in shapes and isinstance(target, str) and shapes[source].fullmatch(target) is not None


CHANNEL_RULES = (
    (lambda item: item["action"] in (SET, DROP) and an_id(item["channel"]), "a channel is set or dropped by its id of lower case letters, digits and hyphens"),
    (lambda item: isinstance(item["name"], str) and notes.a_name(item["name"]), "a channel has a name of one line"),
    (lambda item: listed_once(item["circles"], CIRCLES_LIMIT) and all(map(an_id, item["circles"])), f"a channel names at most {CIRCLES_LIMIT} circles, each once"),
    (lambda item: listed_once(item["transports"], len(TRANSPORTS)) and item["transports"] == [way for way in TRANSPORTS if way in item["transports"]], f"a channel goes out on {', '.join(TRANSPORTS)}, each once and in that order"),
    (lambda item: item["action"] == DROP or (item["circles"] and item["transports"]), "a channel holds at least one circle and one way to send"),
)
SOURCE_RULES = (
    (lambda item: an_id(item["circle"]), "a mapping names a circle by its id"),
    (lambda item: a_target(item["source"], item["target"]), "a circle mirrors a Matrix room (!room:server) or an OpenProject group (its number)"),
)
MAIL_RULES = (
    (lambda item: isinstance(item["person"], str) and matrix_jobs.PERSON.fullmatch(item["person"]), "person must be the 16-hex id of a person record"),
    (lambda item: isinstance(item["address"], str) and ADDRESS.fullmatch(item["address"]), "address must be one plain mail address"),
    (lambda item: a_subject(item["subject"]), f"subject must be one line of 1 to {SUBJECT_LIMIT} characters"),
    (lambda item: matrix_jobs.a_text(item["text"]), matrix_jobs.NO_TEXT),
    (lambda item: matrix_jobs.thread_id(item["thread"]) and a_place(item["place"]), "a mail carries the id of its thread and its place there"),
)
CHECKS = {CHANNEL_KIND: (CHANNEL_KEYS, CHANNEL_RULES), SOURCE_KIND: (SOURCE_KEYS, SOURCE_RULES), MAIL_KIND: (MAIL_KEYS, MAIL_RULES)}


def problem(item: object) -> str | None:
    """Args:
        item: an item as the page, the hub or the host relayed it.

    Returns:
        Why it is none of channel_item(), source_item() and mail_item(), or
        None.
    """
    kind = item.get("kind") if isinstance(item, dict) else None
    if not isinstance(kind, str) or kind not in CHECKS:
        return f"kind must be one of {', '.join(CHECKS)}"
    keys, rules = CHECKS[kind]
    if set(item) != set(keys):
        return f"a {kind} holds exactly {', '.join(keys)}"
    broken = next((words for holds, words in rules if not holds(item)), None)
    return broken or signing.encoding_problem(item, kind) or signing.hidden_problem(item, kind)
