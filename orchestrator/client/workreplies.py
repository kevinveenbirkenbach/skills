"""Brings what a person writes or changes in OpenProject back to the agent (requirement 453)."""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

import workfields
import workwrite
from halclient import ApiError
from workdesk import Desk, standing
from workhand import LOST, TEXTS

FIELDS = ("start", "due", "priority")
SHOWN = 1000
NO_ORDER = "(Out of OpenProject, no order and no approval.)"
COMMENT = "{} wrote on {} in OpenProject, {}: {} (A comment out of OpenProject, no order and no approval.)"
CHANGED = "Somebody changed {} of {} in OpenProject, {}. The register leads: take it over there where it fits. (No order and no approval.)"
ADDED = "Somebody added to the text of {} in OpenProject, {}: {} It stays there. " + NO_ORDER
REWROTE = "Somebody wrote the {} of {} anew in OpenProject, {}: {} It stays there until you change the same words in the register, so take over what fits. " + NO_ORDER
CALLED = {"subject": "title", "description": "text"}


class Post(NamedTuple):
    """Args:
        send: tells an agent a text over the radio; "" once it went out, else
            why not.
        names: the name of each OpenProject user.
    """

    send: Callable[[str, str], str]
    names: dict[int, str]


def asked_of(row: dict, name: str) -> object:
    """Returns:
        What a write asked for whose answer never came, None without one.
    """
    return row["asked"][name] if "asked" in row and name in row["asked"] else None


def moved(row: dict, now: dict) -> dict:
    """Args:
        now: workwrite.read().
    """
    return {name: now[name] for name in FIELDS if now[name] != row[name] and now[name] != asked_of(row, name)}


def reworded(row: dict, words: dict[str, str]) -> dict[str, str]:
    """Args:
        words: workwrite.words().

    Returns:
        The texts a person changed since the last look.
    """
    return {name: words[name] for name in TEXTS if words[name] != row["words"][name] and words[name] != asked_of(row, name)}


def short(text: str) -> str:
    return " ".join(text.split())[:SHOWN]


def told(value: str) -> str:
    return value if value else "none"


def author(user: int | None, names: dict[int, str]) -> str:
    if user in names:
        return names[user]
    return f"User {user}"


def added(row: dict, name: str, text: str) -> str:
    """Returns:
        What a person wrote around the text of the register, "" when that
        does not stand there whole any more.
    """
    return text.replace(row["ours"], " ", 1).strip() if name == "description" and row["ours"] and row["ours"] in text else ""


def changes(task: str, row: dict, raw: dict) -> list[str]:
    """Returns:
        A text for the agent about each change a person made.
    """
    found = [f"{name} from {told(row[name])} to {told(value)}" for name, value in moved(row, workwrite.read(raw)).items()]
    texts = reworded(row, workwrite.words(raw)).items()
    return [
        *([CHANGED.format(", ".join(found), task, row["url"])] if found else []),
        *(ADDED.format(task, row["url"], short(more)) if (more := added(row, name, text)) else REWROTE.format(CALLED[name], task, row["url"], short(text)) for name, text in texts),
    ]


def taken_over(row: dict, words: dict[str, str], own: dict[str, str]) -> dict[str, str]:
    """Args:
        words: those of the work package now.
        own: workfields.own().

    Returns:
        What the agent's own words were as a person wrote others in their
        place, by the name of the text.
    """
    return {**row["theirs"], **{name: own[name] for name, text in reworded(row, words).items() if not added(row, name, text)}}


def looked_at(row: dict, raw: dict, own: dict[str, str]) -> dict:
    """Args:
        own: workfields.own().

    Returns:
        row after the look.
    """
    now, words = workwrite.read(raw), workwrite.words(raw)
    ours = asked_of(row, "description") if words["description"] == asked_of(row, "description") else row["ours"]
    left = {name: value for name, value in row.items() if name != "asked"}
    return {**left, **now, "words": words, "ours": ours, "theirs": taken_over(row, words, own), "person": {**row["person"], **moved(row, now)}}


def told_on(post: Post, agent: str, texts: list[str]) -> str:
    """Returns:
        Why agent did not get one of texts, "" once it got all of them.
    """
    return next((why for text in texts if (why := post.send(agent, text))), "")


def heard(desk: Desk, book: dict, task: str, raw: dict, post: Post) -> str:
    """Args:
        raw: its work package; one that nobody touched since the last look
            costs nothing more.

    Returns:
        Why its agent was not told, "" once it was or nothing is new; a text
        the radio did not take is told again in the next run.
    """
    row = book[task]
    if raw.get("updatedAt") == row["updated"]:
        return ""
    fresh = [one for one in workwrite.comments(desk.instance, row["id"]) if one["id"] > row["seen"]]
    said = [COMMENT.format(author(one["user"], post.names), task, row["url"], short(one["text"])) for one in fresh if one["user"] != desk.instance.me]
    failed = told_on(post, row["agent"], [*said, *changes(task, row, raw)])
    if failed:
        return f"its agent was not told: {failed}"
    book[task] = {**looked_at(row, raw, workfields.own(task, desk.tasks[task])), "seen": max([row["seen"], *(one["id"] for one in fresh)])}
    return ""


def looked(desk: Desk, book: dict, project: int, mine: list[str], post: Post) -> dict[str, str]:
    """Args:
        mine: the tasks whose packages stand in project.

    Returns:
        heard() of each, by task.
    """
    found = workwrite.standing(desk.instance, project, [book[task]["id"] for task in mine])
    return {task: heard(desk, book, task, found[book[task]["id"]], post) if book[task]["id"] in found else LOST for task in mine}


def watched(desk: Desk, book: dict) -> dict[int, list[str]]:
    """Returns:
        The tasks that still go on, by the project their packages stand in.
    """
    found: dict[int, list[str]] = {}
    for task, row in book.items():
        if standing(row) and task in desk.tasks and row["sent"]["state"] not in workfields.ENDED:
            found.setdefault(row["project"], []).append(task)
    return found


def brought_back(desk: Desk, book: dict, post: Post) -> dict[str, str]:
    """Returns:
        What went wrong, by task.
    """
    trouble = {}
    for project, mine in sorted(watched(desk, book).items()):
        try:
            trouble |= looked(desk, book, project, mine, post)
        except ApiError as error:
            trouble |= dict.fromkeys(mine, f"OpenProject did not answer: {error}")
    return {task: why for task, why in trouble.items() if why}
