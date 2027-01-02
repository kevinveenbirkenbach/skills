"""The sign-off of one agent: who takes each line, who confirmed, and what still stops it."""

from __future__ import annotations

import contextlib
import datetime
import json
import re
import shlex
from collections.abc import Iterator
from pathlib import Path

import holdings

FOLDER = "signoff"
UNSAFE = re.compile(r"[^a-z0-9]+")
MODE = 0o600
LOCK_SECONDS = 120
CLOSED, NOTHING, PRIVATE = "closed", "none", "private"
VEILED = "there are some; where they lie is not written here"
QUESTIONS = {
    "loops": "Which loops, helpers and background waits of this session still run, each with its exact prompt?",
    "promises": "What did you promise somebody and not deliver yet?",
    "orders": "Which orders stand only in the chat with the operator?",
    PRIVATE: "Which files or folders hold something private or the notes of a security matter? Paths only.",
}
WHOLE_PATH = re.compile(r"(?<![^\s(\[{<\"'`|,;:=])(?:~[\w.-]*)?/[^\s/]")
MESSAGE = re.compile(r"\[kvb-orchestrator msg ([0-9A-Za-z_-]{1,64})\]")
OPERATOR = "Operator"


class Refused(Exception):
    """The step stops here; the message names what is open and what comes next."""


def now() -> str:
    return datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")


def slug(name: str) -> str:
    found = UNSAFE.sub("-", name.casefold()).strip("-")
    if not found:
        raise Refused(f"the name {name!r} has no letter or digit for a file: pass --agent with its name in the register")
    return found


def path_of(name: str, suffix: str) -> Path:
    return holdings.council.ROOT / FOLDER / f"{slug(name)}{suffix}"


def write(path: Path, text: str) -> None:
    holdings.council.nofollow.replace(holdings.council.ROOT, path, text, MODE)


@contextlib.contextmanager
def held(name: str) -> Iterator[None]:
    """Returns:
        A context in which this step alone reads and writes the record.

    Raises:
        Refused: another step held the record for LOCK_SECONDS.
    """
    with contextlib.ExitStack() as stack:
        try:
            stack.enter_context(holdings.council.nofollow.locked(holdings.council.ROOT, path_of(name, ".lock"), MODE, LOCK_SECONDS))
        except TimeoutError as error:
            raise Refused(f"another step of the sign-off of {name} is still running after {LOCK_SECONDS} s: wait for it, then run the same step again, and leave its lock file alone") from error
        yield


def veiled(places: str) -> str:
    """Args:
        places: the answer about what is private.

    Returns:
        What everybody may read of it: whether there is something.
    """
    return NOTHING if places.casefold() == NOTHING else VEILED


def read(name: str) -> dict:
    """Returns:
        The record of the sign-off, {} before its start.
    """
    found = holdings.stored(path_of(name, ".json"), {})
    if found and found["agent"].casefold() != name.casefold():
        raise Refused(f"{path_of(name, '.json')} holds the sign-off of {holdings.plain(found['agent'])}: move it away first")
    return found


def over(found: dict, session: str) -> bool:
    """Args:
        found: read() of the agent, with a sign-off in it.
        session: the one that wants to begin anew.

    Returns:
        Whether it is none this session goes on with: its last message went
        out, or another session began it.
    """
    return "told" in found or found["session"] != session


def started(name: str) -> dict:
    found = read(name)
    if not found:
        raise Refused(f"no sign-off of {name} has begun: it takes the operator's signed order; run signoff.py propose first")
    return found


def keep(found: dict) -> None:
    write(path_of(found["agent"], ".json"), json.dumps(found, indent=1, sort_keys=True) + "\n")


def spoken() -> Iterator[dict]:
    """Returns:
        Every row of the radio, the oldest first: it moves what is older than
        its window into the archive.
    """
    root = holdings.council.ROOT
    for path in (*sorted((root / "archive").glob("news-*.jsonl")), root / "news.jsonl"):
        try:
            rows = holdings.council.nofollow.read_text(root, path).splitlines()
        except FileNotFoundError:
            continue
        yield from map(json.loads, filter(None, rows))


def standing_orders(agent: holdings.Agent) -> list[dict]:
    """Returns:
        {id, at, text} of each message of the operator to the agent as the
        radio has it, the oldest first, one per id and text; whether it is
        signed says only deciding.signed().
    """
    found = {}
    for row in spoken():
        named = MESSAGE.search(str(row.get("text")))
        to = row.get("to")
        if named and row.get("from") == OPERATOR and isinstance(to, list) and any(agent.called(name) for name in to):
            text = " ".join(MESSAGE.sub("", row["text"]).split())
            found[named.group(1), text] = {"id": named.group(1), "at": row.get("ts"), "text": text}
    return list(found.values())


def unanswered(found: dict, _: list[dict]) -> list[str]:
    return [name for name in QUESTIONS if not found["answers"].get(name, "").strip()]


def taken(found: dict, entry: dict) -> bool:
    """Returns:
        Whether its new owner confirmed to have the line. What it took with
        nothing to save is open again once there is something; what it took
        with open work is its own from then on.
    """
    owner = found["owners"].get(holdings.key(entry), {})
    return "confirmed" in owner and (bool(owner["marks"]) or not entry["marks"])


def left(found: dict, lines: list[dict]) -> list[dict]:
    """Args:
        found: read() of the agent, {} without a sign-off.

    Returns:
        The lines nobody confirmed to have: what the agent still holds. A
        line called closed counts until its source no longer gives it.
    """
    return [entry for entry in lines if not found or not taken(found, entry)]


def running(_: dict, lines: list[dict]) -> list[str]:
    return [holdings.key(entry) for entry in lines if entry["running"]]


def unread(found: dict, lines: list[dict]) -> list[str]:
    return [holdings.key(entry) for entry in lines if entry["unknown"] and "to" not in found["owners"].get(holdings.key(entry), {})]


def unowned(found: dict, lines: list[dict]) -> list[str]:
    return [holdings.key(entry) for entry in lines if not entry["unknown"] and holdings.key(entry) not in found["owners"]]


def still_there(found: dict, lines: list[dict]) -> list[str]:
    """Returns:
        The lines called closed that their source still gives.
    """
    return [holdings.key(entry) for entry in lines if CLOSED in found["owners"].get(holdings.key(entry), {})]


def waited_for(found: dict, lines: list[dict]) -> dict[str, list[str]]:
    """Returns:
        Per new owner the lines it has not confirmed.
    """
    waiting = {}
    for entry in lines:
        owner = found["owners"].get(holdings.key(entry), {})
        if "to" in owner and not taken(found, entry):
            waiting.setdefault(owner["to"], []).append(holdings.key(entry))
    return waiting


STOPS = (
    (running, "a clicked row still runs: {0}; wait for its outcome"),
    (unread, "nobody can say what is there: {0}; make it readable, or look by hand and run signoff.py hand <line> --to <agent>, who then answers for it"),
    (unowned, "no new owner and not closed: {0}; run signoff.py hand <line> --to <agent>, or --closed \"<why>\""),
    (still_there, "called closed, yet still there: {0}; end it at its source"),
    (unanswered, "not answered: {0}; run signoff.py answer <question> \"<text>\", \"none\" for nothing"),
)


def stops(found: dict, lines: list[dict]) -> list[str]:
    """Returns:
        One sentence for each reason the sign-off cannot go on: what is open
        and the next step.
    """
    return [
        *(words.format(", ".join(names)) for read, words in STOPS if (names := read(found, lines))),
        *(f"{holdings.plain(owner)} has not confirmed: {', '.join(names)}; {holdings.plain(owner)} runs signoff.py confirm --agent {shlex.quote(found['agent'])} in its own session" for owner, names in waited_for(found, lines).items()),
    ]


def went(found: dict, lines: list[dict]) -> list[str]:
    """Returns:
        Each line with its new owner or why it is closed, and its words where
        the last look still gave it.
    """
    words = {holdings.key(entry): f" {entry['text']}" for entry in lines}
    rows = sorted(found["owners"].items())
    return [
        *(f"{holdings.plain(owner['to'])}: `{name}`{words.get(name, '')}" for name, owner in rows if "to" in owner),
        *(f"{CLOSED}: `{name}` ({holdings.untrusted.escaped(owner[CLOSED])})" for name, owner in rows if CLOSED in owner),
    ]


def section(title: str, rows: list[str], empty: str) -> list[str]:
    return [f"## {title}", "", *(f"- {row}" for row in (rows if rows else [empty])), ""]


def standing(found: dict, signed: bool) -> list[str]:
    return [f"`{order['id']}` {holdings.untrusted.escaped(order['text'])}" for order in found["standing"] if order["signed"] is signed]


def page(found: dict, lines: list[dict]) -> str:
    """Args:
        lines: every line of the last look, for the words beside its key.

    Returns:
        The page the successors keep: each line with its new owner, each
        standing order with the id of its message, apart from it what only
        the radio says, and the answers; of the private places only that
        there are some, as everybody reads it.
    """
    answers = {**found["answers"], PRIVATE: veiled(found["answers"][PRIVATE])}
    return "\n".join([
        f"# {holdings.plain(found['agent'])} signed off", "", f"Successor: {holdings.plain(found['successor'])}. Order of the operator: message `{found['order']}`, {found['started']}.", "",
        *section("What went to whom", went(found, lines), "nothing was open"),
        *section("Standing orders the hub confirms as signed", standing(found, True), "none"),
        *section("No orders: copied from the radio, not confirmed by the hub", standing(found, False), "none"),
        *section("What no program can read", [f"{name}: {holdings.untrusted.escaped(answers[name])}" for name in QUESTIONS], "nothing"),
    ])
