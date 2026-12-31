"""Decides what of the register is written into OpenProject (requirement 453)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import NamedTuple

import workfields
import workwrite
from workboards import ALLOW, CHANGE, CREATE, NEVER, Boards

GONE = "the register no longer holds this task; its work package stays as it is"
FORBIDDEN = "the rules forbid it in project {}"


class Desk(NamedTuple):
    """Args:
        tasks: the register rows by task, with those of the archive that have
            a work package.
        agent: the agent the worker of a row stands for, "" for none.
        guard: says what may not leave the laptop.
        boards: which project an agent writes to, and with which right.
        instance: OpenProject as the agents' user sees it.
        made: what that user ever made, by project; empty until somebody
            asks for it, and then read once a run.
    """

    tasks: dict[str, dict]
    agent: Callable[[dict], str]
    guard: workfields.Guard
    boards: Boards
    instance: workwrite.Instance
    made: dict[int, list[dict]]


class Writing(NamedTuple):
    """Args:
        want: workfields.wanted() with after, the numbers of the packages it
            follows, and watchers as OpenProject users.
        keys: what of it differs from what stands there, sorted.
    """

    act: str
    task: str
    project: int
    agent: str
    want: dict
    keys: list[str]

    def mark(self) -> str:
        return hashlib.sha256(json.dumps([self.act, self.task, self.project, [[key, self.want[key]] for key in self.keys]], sort_keys=True).encode()).hexdigest()[:16]


def standing(row: dict) -> bool:
    return "id" in row


def known_of(book: dict, task: str) -> dict:
    if task in book:
        return book[task]
    return {}


def want_of(desk: Desk, book: dict, task: str) -> dict:
    """Args:
        book: what is known of each task, by its name.
    """
    row, found = desk.tasks[task], workfields.wanted(task, desk.tasks[task], desk.guard)
    after = [other for other in row["after"] if isinstance(other, str)] if isinstance(row.get("after"), list) else []
    return {**found, "watchers": desk.instance.watching(found), "after": sorted(book[other]["id"] for other in after if other in book and standing(book[other]))}


def considered(desk: Desk, book: dict, task: str) -> Writing | str | None:
    """Returns:
        What to write for a task, why nothing is written, or None when it
        does not belong in OpenProject or stands there as it should.
    """
    row, known = desk.tasks[task], known_of(book, task)
    if not standing(known) and (row["status"] in workfields.ENDED or not workfields.large(task, row, desk.boards.setting["size"])):
        return None
    why = workfields.refused(task, row, desk.guard)
    agent = desk.agent(row)
    if why or not agent:
        return why if why else "nobody works on it yet"
    project, missing = (known["project"], "") if standing(known) else desk.boards.place(agent)
    if project is None:
        return missing
    return needed(known, Writing(CREATE, task, project, agent, want_of(desk, book, task), []), workfields.own(task, row))


def needed(known: dict, new: Writing, own: dict[str, str]) -> Writing | None:
    """Args:
        new: the writing of a task without a work package.
        own: workfields.own(). A text a person wrote over stays theirs until
            the agent itself changes the same one in the register.
    """
    if not standing(known):
        return new._replace(keys=sorted(new.want))
    theirs = {name for name, was in known["theirs"].items() if own[name] == was}
    keys = sorted(key for key in new.want if new.want[key] != known["sent"][key] and key not in theirs)
    return new._replace(act=CHANGE, keys=keys) if keys else None


def sorted_out(desk: Desk, book: dict) -> tuple[list[Writing], list[Writing]]:
    """Returns:
        (what the rules allow, what waits for a card). Each task that is not
        written keeps the reason in book, one that needs none leaves it.
    """
    now, cards = [], []
    for task in sorted(desk.tasks):
        found = considered(desk, book, task)
        if found is None:
            settled(book, task)
            continue
        right = desk.boards.right(found.agent, found.project, found.act) if isinstance(found, Writing) else NEVER
        if right == NEVER:
            noted(book, task, FORBIDDEN.format(found.project) if isinstance(found, Writing) else found)
            continue
        (now if right == ALLOW else cards).append(found)
    for task in {*book} - {*desk.tasks}:
        noted(book, task, GONE)
    return now, cards


def settled(book: dict, task: str) -> None:
    if task in book and not standing(book[task]) and "trying" not in book[task]:
        del book[task]
    elif task in book:
        book[task]["reason"] = ""


def noted(book: dict, task: str, reason: str) -> None:
    book[task] = {**known_of(book, task), "reason": reason}
