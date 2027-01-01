"""The answers of the lines to their cloud agents (requirement 464)."""

from __future__ import annotations

import re
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

import cloud_agents
import cloudlines
import cloudpart_store
import cloudreach
import cloudset
import cloudshelf
import cloudunpack

if TYPE_CHECKING:
    from cloudparts import Turn

FILE = "cloud-answers.json"
ANSWER = Path("kvb-org-parallel") / "scripts" / "package_answer.py"
RADIO = "news.jsonl"
FINDING = "a private finding"
SETTINGS = "routing.json"
OPERATOR, HUB = "Operator", "Hub"
RUN = 8
TAIL = 2_000_000
DAY = 86400
STOPPED = "the operator stopped the answers"
CUT_OFF = "this computer stopped while it went out, so nobody knows whether it arrived"
UNPROVEN = "it does not prove that it comes from you: it is no zip of the norm, package.json or package.mac is missing, package.mac is not made with the number of your order, or a file is not the one package.json names"
FOREIGN = " unproven"
BROKEN = "Your package {name} was not taken: {reason}. package_norm.py check names what is wrong. Repair it, raise the version, seal it again and hand it in."


class Words(NamedTuple):
    """Args:
        key, text, public: as cloudreach.said() takes them.
    """

    key: str
    text: str
    public: bool


class Kept(Exception):
    """Why an answer stays on this host."""


def runs_of(text: str) -> set[tuple[str, ...]]:
    """Returns:
        Every RUN words in a row of the text, without signs and case.
    """
    found = re.findall(r"\w+", text.casefold())
    return {tuple(found[at:at + RUN]) for at in range(len(found) - RUN + 1)}


def private_texts(turn: Turn, packages: dict[str, dict]) -> Iterator[tuple[str, str]]:
    """Returns:
        (what it is, its text) of everything no answer may quote: the private
        part of every package here, the settings of the hub and the radio.

    Raises:
        Kept: a package does not read any more, or its private part is too
            large, so nobody can compare.
    """
    for package in packages.values():
        if not Path(package["file"]).is_file():
            continue
        try:
            with zipfile.ZipFile(package["file"]) as held:
                text, cut = cloudshelf.text_of(held, cloudpart_store.PRIVATE, cloudshelf.READ)
        except (*cloudunpack.UNREADABLE, OSError) as error:
            raise Kept(f"{Path(package['file']).name} does not read any more, so nobody can tell whether the answer quotes its private part") from error
        if cut:
            raise Kept(f"the private part of {Path(package['file']).name} is larger than anybody compares")
        yield FINDING, text
    for what, file in (("the settings", turn.council / SETTINGS), ("the radio", turn.council / RADIO)):
        if file.is_file():
            yield what, file.read_bytes()[-TAIL:].decode("utf-8", "replace").replace("\\n", " ")


def quoted(turn: Turn, answer: dict, packages: dict[str, dict]) -> list[str]:
    """Returns:
        What the answer quotes of private_texts(). The title of its question
        counts for a private finding, whoever answers.
    """
    said = set() if answer["decision"] and answer["by"] == OPERATOR else runs_of(answer["text"])
    asked = said | runs_of(answer["question"])
    if not asked:
        return []
    return [what for what, text in private_texts(turn, packages) if (asked if what == FINDING else said) & runs_of(text)]


def harmless(turn: Turn, answer: dict, packages: dict[str, dict]) -> None:
    """Raises:
        Kept: its words look like a secret or quote what stays here, or the
            title of its question quotes a private finding: both can go out
            in public. Only words the operator wrote himself may quote.
    """
    words = cloudshelf.script(turn.scripts.parents[1], cloudshelf.WORDS)
    found = words.leaks(f"{answer['question']}\n{answer['text']}") if words else [cloudshelf.NO_SCANNER]
    if found:
        raise Kept(f"it would give away a secret: {'; '.join(found)}")
    if named := quoted(turn, answer, packages):
        raise Kept(f"it quotes {named[0]}, {RUN} words in a row")


def checked(turn: Turn, answer: dict, packages: dict[str, dict], sent: list[dict]) -> dict:
    """Args:
        sent: what went out to the agent of this order already.

    Returns:
        The package the answer is for.

    Raises:
        Kept: it is no answer of the line that owns the topic, the operator
            did not click for a later one, or its words are not harmless().
    """
    package = packages.get(answer["topic"])
    if package is None or package["order"] != answer["order"]:
        raise Kept("a later order took the place of the one it answers")
    clicked = bool(answer["decision"])
    if not (clicked and answer["by"] == OPERATOR) and answer["by"].casefold() != package["owner"].casefold():
        raise Kept(f"the topic belongs to {package['owner']}")
    free = cloudset.of(turn, package["repository"], answer["topic"])["answers"]
    if not clicked and sum(not row["clicked"] for row in sent) >= free:
        raise Kept(f"{free} answers went out without a click already")
    harmless(turn, answer, packages)
    return package


def order_named(turn: Turn, topic: str, digest: str) -> dict | None:
    """Returns:
        The order of the topic with this digest, None once it is gone.
    """
    return next((order for order in cloudpart_store.orders_of(turn, topic) if cloudpart_store.digest_of(order) == digest), None)


def told(turn: Turn, order: dict | None, about: dict, words: Words) -> tuple[str, str]:
    """Args:
        about: the fields of the frame.

    Returns:
        cloudreach.said() of the framed text.
    """
    frame = cloudshelf.script(turn.scripts.parents[1], ANSWER)
    if order is None or frame is None:
        return cloudreach.FAILED, "nobody can write the frame the agent checks: its order or package_answer.py is gone"
    return cloudreach.said(turn, about["topic"], words.key, frame.framed(about, words.text, order["number"]), words.public)


def answer_out(turn: Turn, answer: dict, packages: dict[str, dict], state: dict) -> dict:
    """Args:
        state: what the part keeps; the answer stands in it as cut off while
            it goes out, so a run that dies sends nothing twice.

    Returns:
        The row of the answer: {topic, order, clicked, state, reason, at}.
    """
    row = {"topic": answer["topic"], "order": answer["order"], "clicked": bool(answer["decision"]), "at": turn.now}
    sent = [held for held in state["answers"].values() if (held["topic"], held["order"], held["state"]) == (answer["topic"], answer["order"], cloudreach.SENT)]
    try:
        package = checked(turn, answer, packages, sent)
    except (Kept, ValueError) as error:
        return {**row, "state": cloudreach.FAILED, "reason": str(error)}
    state["answers"][answer["id"]] = {**row, "state": cloudreach.FAILED, "reason": CUT_OFF}
    turn.save(state)
    about = {"topic": answer["topic"], "version": package["version"], "answer": len(sent) + 1, "by": answer["by"], "question": answer["question"]}
    result, reason = told(turn, order_named(turn, answer["topic"], answer["order"]), about, Words(answer["id"], answer["text"], bool(answer["decision"])))
    return {**row, "state": result, "reason": reason}


def loud(told_of: dict[str, float], topic: str, key: str, now: float) -> bool:
    """Args:
        told_of: when each broken package was told, by its key.

    Returns:
        Whether the agent of topic heard of cloud_agents.POSTS_A_DAY broken
        packages within a day already, or of one that anybody may have laid
        there.
    """
    today = [other for other, at in told_of.items() if now - at < DAY and cloudpart_store.NAME.fullmatch(other.split()[0]).group(1) == topic]
    foreign = [other for other in today if other.endswith(FOREIGN)]
    return len(today) >= cloud_agents.POSTS_A_DAY or key.endswith(FOREIGN) and bool(foreign)


def broken(turn: Turn, store: dict, before: dict[str, float]) -> list[tuple[str, str, str]]:
    """Args:
        store: what the store part found.
        before: when each broken package was told, by its key.

    Returns:
        (key, topic, name) of each package of the last DAY that broke, was
        not told yet and is newer than the good one of its topic.
    """
    found = []
    for name, row in store["names"].items():
        topic = cloudpart_store.NAME.fullmatch(name).group(1)
        good = store["packages"][topic]["at"] if topic in store["packages"] else 0
        key = f"{name} {row['at']:.0f}{'' if row.get('proven') is True else FOREIGN}"
        if row["trouble"] and not row["tries"] and not row["old"] and turn.now - row["at"] < DAY and row["at"] > good and key not in before:
            found.append((key, topic, name))
    return found


def broken_told(turn: Turn, topic: str, key: str, trouble: str) -> bool:
    """Args:
        trouble: why the store part refused it. Only the words about a
            package its own agent sealed are handed on; any other may quote
            a stranger.

    Returns:
        Whether nobody has to tell the agent of the topic again; one without
        an order on this host is nobody's agent, and the operator may leave
        this call out.
    """
    orders = cloudpart_store.orders_of(turn, topic)
    if not orders or "broken" not in cloudset.of(turn, orders[-1].get("repository"), topic)["calls"]:
        return True
    about = {"topic": topic, "version": 0, "answer": 0, "by": HUB, "question": ""}
    text = BROKEN.format(name=key.split()[0], reason=UNPROVEN if key.endswith(FOREIGN) else trouble)
    return told(turn, orders[-1], about, Words(key, text, True))[0] != cloudreach.WAITS


def answers_out(turn: Turn, book: dict, packages: dict[str, dict], state: dict) -> None:
    """Args:
        book: cloudlines.told(); whether the operator stopped the answers is
            read again before each, as one can take a minute and a half.
        state: what the part keeps, saved after every answer.
    """
    for answer in book["answers"]:
        if answer["id"] in state["answers"] and state["answers"][answer["id"]]["state"] != cloudreach.WAITS:
            continue
        stopped = {"topic": answer["topic"], "order": answer["order"], "clicked": bool(answer["decision"]), "state": cloudreach.WAITS, "reason": STOPPED, "at": turn.now}
        state["answers"][answer["id"]] = stopped if cloudlines.told()["stopped"] else answer_out(turn, answer, packages, state)
        turn.save(state)
    known = {answer["id"] for answer in book["answers"]}
    state["answers"] = {key: row for key, row in state["answers"].items() if key in known}


def run(turn: Turn) -> None:
    """Returns:
        Nothing; a stop keeps every answer here until the operator lets them
        go on, and what does not arrive now for want of GitHub goes out with
        a later run.
    """
    state = {"answers": {}, "broken": {}, **turn.held(), "error": ""}
    store = turn.read(turn.out / cloudpart_store.STORE)
    if not isinstance(store, dict) or "names" not in store:
        return
    answers_out(turn, cloudlines.told(), store["packages"], state)
    for key, topic, name in broken(turn, store, state["broken"]):
        if not loud(state["broken"], topic, key, turn.now) and broken_told(turn, topic, key, store["names"][name]["trouble"]):
            state["broken"][key] = turn.now
            turn.save(state)
    state["broken"] = {key: at for key, at in state["broken"].items() if turn.now - at < 2 * DAY}
    turn.save(state)
