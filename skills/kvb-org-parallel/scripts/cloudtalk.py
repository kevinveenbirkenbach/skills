"""What cloud agents and the laptop tell each other in comments (requirements 435, 437 and 438)."""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Callable
from datetime import datetime
from typing import NoReturn

COMMENT_CHARS = 20000
WORD_CHARS = 120
NOTE_CHARS = 300
QUESTION_CHARS = 1000
STEPS_MOST = 10_000
SHARE_MOST = 1000
BYTES_MOST = 10**12
OPENING = "<!-- cloud-agent:"
CLOSING = "-->"
TYPED = "Operator (typed)"
SHARED = "shared account"
STAMP = "%Y-%m-%dT%H:%M:%SZ"
STATES = ("working", "waiting", "stopped", "handed-over", "done", "failed", "wrong-user")
RISKS = ("money", "access", "delete", "public-name", "risk")
LAPTOP, OPERATOR = "laptop", "operator"
TAKEOVER = "takeover"
# Exception: with a scheme of any length 10000 letters take a second. Of a longer one the last 31 characters go, and the rest is no link.
MARKUP = re.compile(r"\]\(\S*|(?:[a-z][a-z0-9+.-]{0,30}://|www\.)\S*|[`*<>\[\]|]", re.IGNORECASE)
UNSEEN = re.compile("[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u3164\ufe00-\ufe0f\uffa0\U000e0100-\U000e01ef]")
TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
SHA = re.compile(r"[0-9a-f]{40}")
SHA256 = re.compile(r"[0-9a-f]{64}")
SENT_ID = re.compile(r"m-[0-9a-f]{12}")
READ_ID = re.compile(r"m-[0-9a-f]{12}|c[0-9]{1,20}")
QUESTION_ID = re.compile(r"[A-Za-z0-9-]{1,32}")
NAMED = re.compile(rf"{QUESTION_ID.pattern}|{SHA.pattern}")
SKILL = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+){0,11}")
SESSION = re.compile(r"https://claude\.ai/code/(?:session|cse)_[A-Za-z0-9]{8,64}")
ACCOUNT = re.compile(r"account-[1-9][0-9]{0,5}")
PACKAGE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,120}-[0-9]{8}T[0-9]{6}Z\.zip")

Form = Callable[[object, str], object]


class Broken(ValueError):
    """A comment of a program breaks the form; the text names the place, never what stands there."""


def plain(text: str, limit: int) -> str:
    """Returns:
        Foreign text as one line of at most limit characters, without markup,
        control and direction characters, characters nobody sees, for which
        the hub would refuse the line, and links, also those that only stand
        there once the markup inside them is gone.
    """
    shown = UNSEEN.sub("", "".join(" " if unicodedata.category(char)[0] in "CZ" else char for char in text[:limit * 10]))
    while MARKUP.search(shown):
        shown = MARKUP.sub("", shown)
    line = " ".join(shown.split())
    return line if len(line) <= limit else f"{line[:limit - 1]}…"


def need(fits: bool, where: str) -> None:
    if not fits:
        raise Broken(where)


def words(limit: int) -> Form:
    def form(value: object, where: str) -> str:
        need(isinstance(value, str), where)
        return plain(value, limit)
    return form


def one_of(known: tuple[str, ...]) -> Form:
    def form(value: object, where: str) -> str:
        need(isinstance(value, str) and value in known, where)
        return value
    return form


def like(pattern: re.Pattern) -> Form:
    def form(value: object, where: str) -> str:
        need(isinstance(value, str) and pattern.fullmatch(value) is not None, where)
        return value
    return form


def known(pattern: re.Pattern) -> Form:
    """Returns:
        The form of a text that reads "" unless pattern fits it: an address
        nobody may click, or an account named by its mail address.
    """
    def form(value: object, where: str) -> str:
        need(isinstance(value, str), where)
        return value if pattern.fullmatch(value) else ""
    return form


def number(kinds: tuple[type, ...], most: float) -> Form:
    def form(value: object, where: str) -> float:
        need(isinstance(value, kinds) and not isinstance(value, bool) and 0 <= value <= most, where)
        return value
    return form


def moment(value: object, where: str) -> str:
    need(isinstance(value, str) and TIME.fullmatch(value) is not None, where)
    try:
        datetime.strptime(value, STAMP)
    except ValueError:
        raise Broken(where) from None
    return value


def maybe(form: Form) -> Form:
    return lambda value, where: None if value is None else form(value, where)


def several(form: Form) -> Form:
    def every(value: object, where: str) -> list:
        need(isinstance(value, list), where)
        return [form(one, where) for one in value]
    return every


def record(forms: dict[str, Form]) -> Form:
    """Returns:
        The form of an object that keeps the keys of forms and no other.
    """
    def form(value: object, where: str) -> dict:
        need(isinstance(value, dict), where if where else "its JSON")
        return {name: inner(value.get(name), f"{where}.{name}" if where else name) for name, inner in forms.items()}
    return form


STEP = record({"done": number((int,), STEPS_MOST), "all": number((int,), STEPS_MOST), "text": words(WORD_CHARS)})
QUESTION = record({
    "id": like(QUESTION_ID), "to": one_of((LAPTOP, OPERATOR)), "kind": maybe(one_of(RISKS)), "text": words(QUESTION_CHARS),
    "way": words(QUESTION_CHARS), "asked": moment, "answered": maybe(words(WORD_CHARS)),
})


def step(value: object, where: str) -> dict:
    found = STEP(value, where)
    need(found["done"] <= found["all"], where)
    return found


def question(value: object, where: str) -> dict:
    found = QUESTION(value, where)
    need((found["kind"] is None) == (found["to"] == LAPTOP), f"{where}.kind")
    return found


STATUS = record({
    "topic": words(WORD_CHARS), "state": one_of(STATES), "step": step, "session": known(SESSION), "account": known(ACCOUNT),
    "use": maybe(record({"week": number((int, float), SHARE_MOST), "resets": moment, "measured": moment})),
    "setup": maybe(like(SHA)), "commit": like(SHA), "beat": moment, "questions": several(question),
    "read": several(like(READ_ID)), "answered": several(like(READ_ID)),
    "skills": several(record({"name": like(SKILL), "commit": like(SHA), "result": one_of(("clean", "open", "not-needed")), "note": words(NOTE_CHARS)})),
    "handover": maybe(record({"name": known(PACKAGE), "bytes": number((int,), BYTES_MOST), "sha256": like(SHA256), "commit": like(SHA), "at": moment})),
    "taken": maybe(record({"by": words(WORD_CHARS), "commit": like(SHA), "since": moment})),
})
MESSAGE = record({"id": like(SENT_ID), "kind": one_of(("say", "answer", "handover", TAKEOVER, "stop", "go")), "from": words(WORD_CHARS), "answers": maybe(like(NAMED))})
ANSWER = record({"to": like(READ_ID)})


def no_number(_word: str) -> NoReturn:
    raise ValueError


def parsed(body: str, kind: str) -> dict | None:
    """Args:
        kind: status, message or answer.

    Returns:
        The JSON object a program wrote into a comment of kind, None for a
        comment of another kind or of a person.

    Raises:
        Broken: it opens like one and does not hold it.
    """
    lines = [line.removesuffix("\r") for line in body.split("\n", 3)]
    if lines[0] != f"{OPENING}{kind}":
        return None
    need(len(body) <= COMMENT_CHARS, f"its length, more than {COMMENT_CHARS} characters")
    need(lines[2:3] == [CLOSING], "its first three lines")
    try:
        # Exception: Python reads NaN and Infinity, which are no JSON.
        found = json.loads(lines[1], parse_constant=no_number)
    except (ValueError, RecursionError):
        raise Broken("its JSON") from None
    need(isinstance(found, dict), "its JSON")
    need(type(found.get("v")) is int and found["v"] == 1, "v")
    return found


def made(comment: dict) -> tuple[str, int]:
    """Returns:
        What sorts comments by age, also those the merge gate asks for, which
        name no number.
    """
    number = comment.get("databaseId")
    return comment.get("createdAt") or "", 0 if number is None else number


def by(comment: dict, author: str) -> bool:
    return bool(author) and (comment.get("author") or {}).get("login") == author


def untouched(comment: dict, author: str) -> bool:
    """Returns:
        Whether nobody but author edited it, as far as GitHub told.
    """
    return not comment.get("editor") or comment["editor"].get("login") == author


def written(comments: list[dict], author: str, kind: str) -> list[dict]:
    """Returns:
        The comments of kind that author wrote, oldest first.
    """
    return sorted((comment for comment in comments if by(comment, author) and comment["body"].partition("\n")[0].removesuffix("\r") == f"{OPENING}{kind}"), key=made)


def status_of(comments: list[dict], author: str) -> dict | None:
    """Args:
        comments: the comments of one pull request, in any order, as nodes of
            GitHub's GraphQL: databaseId, author {login, databaseId}, editor
            {login} or null, createdAt, updatedAt and body.
        author: the login of its author, whose newest status counts: anybody
            may copy the form of a program below a public pull request.

    Returns:
        The fields of the contract, each checked, its texts plain(); {"broken":
        the place} alone for a status that breaks the form or that somebody
        else edited; None without one.
    """
    own = written(comments, author, "status")
    if not own:
        return None
    if not untouched(own[-1], author):
        return {"broken": "the hand of somebody else, who edited it"}
    try:
        return STATUS(parsed(own[-1]["body"], "status"), "")
    except Broken as error:
        return {"broken": str(error)}


def answered_in(comments: list[dict], author: str) -> set[str]:
    """Returns:
        The ids of the messages the agent answered with a comment.
    """
    found = set()
    for comment in written(comments, author, "answer"):
        try:
            found.add(ANSWER(parsed(comment["body"], "answer"), "")["to"])
        except Broken:
            continue
    return found


def message_in(comment: dict, author: str) -> dict | None:
    """Args:
        comment: one of the operator's account.
        author: the login of the pull request's author. An agent that works
            under the operator's name writes its own comments with it too, so
            nothing there is the operator's word: a message is from SHARED
            and answers no question, and what is typed is none.

    Returns:
        {id, kind, from, answers} of a message, None for anything else: what
        a program broke, a status or an answer, and nothing but quotes.
    """
    body, shared = comment["body"], by(comment, author)
    if body.startswith(OPENING):
        try:
            found = parsed(body, "message")
            message = None if found is None else MESSAGE(found, "")
        except Broken:
            return None
        return {**message, "from": SHARED, "answers": None} if message and shared else message
    own = any(line.strip() and not line.lstrip().startswith(">") for line in body.splitlines())
    return {"id": f"c{comment['databaseId']}", "kind": "say", "from": TYPED, "answers": None} if own and not shared else None


def messages_of(comments: list[dict], operator_id: int, author: str) -> list[dict]:
    """Args:
        comments, author: as status_of() takes them.
        operator_id: the number of the operator's account; a login can be
            given to somebody else, a number never is.

    Returns:
        What the laptop sent the agent, oldest first: {id, kind, from, at,
        answers, read, answered}, each id once. An edited one is none.
    """
    status = status_of(comments, author) or {}
    answered = {*status.get("answered", []), *answered_in(comments, author)}
    read = {*status.get("read", []), *answered}
    found: dict[str, dict] = {}
    for comment in sorted(comments, key=made):
        if (comment.get("author") or {}).get("databaseId") != operator_id or comment["updatedAt"] != comment["createdAt"]:
            continue
        message = message_in(comment, author)
        if message is not None and message["id"] not in found:
            found[message["id"]] = {**message, "at": comment["createdAt"], "read": message["id"] in read, "answered": message["id"] in answered}
    return list(found.values())


def spoke_at(comments: list[dict], author: str) -> str | None:
    """Returns:
        When the agent last wrote its status or an answer, by GitHub's clock;
        an edit by somebody else is no sign of its life.
    """
    status = [comment["updatedAt" if untouched(comment, author) else "createdAt"] for comment in written(comments, author, "status")[-1:]]
    return max([*status, *(comment["createdAt"] for comment in written(comments, author, "answer"))], default=None)
