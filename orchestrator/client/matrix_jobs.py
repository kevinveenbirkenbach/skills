from __future__ import annotations

import re

import signing

MATRIX_KIND = "matrix"
MATRIX_KEYS = ("kind", "person", "user", "text")
PERSON = re.compile(r"[0-9a-f]{16}")
USER = re.compile(r"@[a-z0-9._=/+-]{1,200}:[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?(?::[0-9]{1,5})?")
USER_LIMIT = 255
TEXT_LIMIT = 20000
NO_TEXT = f"text must be 1 to {TEXT_LIMIT} characters"
THREAD = re.compile(r"thr-[a-z2-7]{26}")
THREAD_KEY = "thread"


def plain(text: str) -> str:
    """Returns:
        text with a mark in place of each character no file can hold.
    """
    return text.encode("utf-8", "replace").decode("utf-8")


def a_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value) <= TEXT_LIMIT


def thread_id(value: object) -> bool:
    return isinstance(value, str) and THREAD.fullmatch(value) is not None


def matrix_user(value: object) -> bool:
    """Returns:
        Whether value is a Matrix user id, @localpart:server with an optional
        port, of at most USER_LIMIT characters.
    """
    return isinstance(value, str) and len(value) <= USER_LIMIT and USER.fullmatch(value) is not None


def matrix_item(person: str, user: str, text: str, thread: str = "") -> dict:
    """Args:
        person: the hub's person record id the message goes to.
        user: that person's Matrix user id, whose direct room receives it.
        text: the message, sent as one m.text event.
        thread: the id of the thread a channel's message belongs to
            (requirement 374), "" for a message of its own.

    Returns:
        The item the operator's passkey signs for one Matrix message; the
        host client sends nothing another item describes.
    """
    return {"kind": MATRIX_KIND, "person": person, "user": user, "text": text, **({THREAD_KEY: thread} if thread else {})}


def matrix_problem(item: object) -> str | None:
    """Args:
        item: a matrix_item() as the page, the hub or the host relayed it.

    Returns:
        Why the item is malformed, or None; the hub and the host client
        check it the same way before either acts on it.
    """
    if not isinstance(item, dict) or set(item) - {THREAD_KEY} != set(MATRIX_KEYS) or item.get("kind") != MATRIX_KIND:
        return f"a Matrix message holds exactly {', '.join(MATRIX_KEYS)} with kind {MATRIX_KIND}"
    if not isinstance(item["person"], str) or not PERSON.fullmatch(item["person"]):
        return "person must be the 16-hex id of a person record"
    if not matrix_user(item["user"]):
        return f"user must be a Matrix user id @localpart:server of at most {USER_LIMIT} characters"
    if THREAD_KEY in item and not thread_id(item[THREAD_KEY]):
        return "thread must be the id of a thread"
    if not a_text(item["text"]):
        return NO_TEXT
    return signing.encoding_problem(item, MATRIX_KIND) or signing.hidden_problem(item, MATRIX_KIND)
