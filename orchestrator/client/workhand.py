"""Writes the tasks of the register into OpenProject (requirement 453)."""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

import workfields
import workwrite
from halclient import ApiError
from workboards import CHANGE, NEVER
from workdesk import Desk, Writing, known_of, noted, standing

AT_ONCE = 25
OTHERS = ("after", "watchers")
TEXTS = ("subject", "description")
UNKNOWN = {"state": "", "R": [], "A": []}
LOST = "OpenProject shows this work package no more in its project; somebody deleted it there or moved it"


class Gone(Exception):
    """Args:
        The work package does not stand in its project any more.
    """


def made_before(desk: Desk, book: dict, writing: Writing) -> dict | None:
    """Returns:
        The work package this program made for the task already, also when
        what it knew of it is lost; never one book holds for another task.
    """
    others = {row["id"] for task, row in book.items() if task != writing.task and standing(row)}
    if writing.project not in desk.made:
        desk.made[writing.project] = workwrite.of_agents(desk.instance, writing.project)
    marked = workfields.marked(writing.task)
    return next((raw for raw in desk.made[writing.project] if marked in workwrite.words(raw)["description"].splitlines() and raw["id"] not in others), None)


def taken_up(raw: dict, known: dict, writing: Writing, own: dict[str, str]) -> dict:
    """Args:
        raw: made_before().

    Returns:
        What is known of it from now on. Its texts and dates stand as they
        are, since nobody knows any more whether a person changed them.
    """
    sent = {**writing.want, **UNKNOWN}
    if "trying" in known:
        sent = known["trying"]
    stands = workwrite.words(raw)["description"]
    ours = next((text for text in (workwrite.whole_text(sent, set()), sent["description"]) if text in stands), "")
    return {**begun(raw, sent), "ours": ours, "theirs": {} if ours else {"description": own["description"]}}


def begun(raw: dict, sent: dict) -> dict:
    """Returns:
        What is known of a work package at first.
    """
    words = workwrite.words(raw)
    return {**workwrite.read(raw), "words": words, "ours": words["description"], "theirs": {}, "sent": {**sent, "watchers": [], "after": []}, "person": {}, "seen": 0}


def opened(desk: Desk, book: dict, writing: Writing, save: Callable[[], None]) -> None:
    """Returns:
        Nothing; the task has a work package afterwards, and book knows it.
    """
    task, known = writing.task, known_of(book, writing.task)
    found = made_before(desk, book, writing)
    if found is None:
        book[task] = {"agent": writing.agent, "project": writing.project, "reason": "", "trying": writing.want}
        save()
        row = begun(workwrite.created(desk.instance, writing.project, writing.want), writing.want)
    else:
        row = taken_up(found, known, writing, workfields.own(task, desk.tasks[task]))
    book[task] = {**row, "agent": writing.agent, "project": writing.project, "reason": "", "url": f"{desk.instance.api.base}/work_packages/{row['id']}"}
    save()


class Change(NamedTuple):
    """Args:
        keys: what of the wish to write.
        texts: the subject and the description as they go out.
        whole: the text of the register within that description.
    """

    keys: set[str]
    texts: dict[str, str]
    whole: str


def new_texts(known: dict, now: dict[str, str], want: dict, keys: set[str], whole: str) -> dict[str, str]:
    """Args:
        now: the words of the work package at this moment.

    Returns:
        The texts to write. What a person wrote before or behind the text of
        the register stays where it is.
    """
    found = {"subject": want["subject"]} if "subject" in keys else {}
    if keys & {"description", "points"} and known["ours"] and known["ours"] in now["description"]:
        return {**found, "description": now["description"].replace(known["ours"], whole, 1)}
    return {**found, "description": whole} if "description" in keys else found


def change_of(desk: Desk, writing: Writing, known: dict, now: dict[str, str]) -> tuple[Change, dict]:
    """Args:
        now: the words of the work package at this moment. A text somebody
            changed since the last look waits, so that the agent hears of it
            first.

    Returns:
        (what is written, the fields as the API takes them).
    """
    waiting = {name for name in TEXTS if now[name] != known["words"][name]}
    keys = {*writing.keys} - {*OTHERS} - waiting - ({"points"} if "description" in waiting else set())
    fields = workwrite.fields_of(desk.instance.api, f"/work_packages/{known['id']}/form") if keys & {"points", "description"} else set()
    whole = workwrite.whole_text(writing.want, fields)
    texts = new_texts(known, now, writing.want, keys, whole)
    return Change(keys, texts, whole), workwrite.body(desk.instance, writing.want, keys, fields, texts)


def changed(desk: Desk, book: dict, writing: Writing, save: Callable[[], None]) -> None:
    """Returns:
        Nothing; writes the keys of writing into the work package as it
        stands at this moment.

    Raises:
        ApiError: OpenProject did not take it.
        Gone: it shows the package no more.
    """
    task, known = writing.task, book[writing.task]
    now = workwrite.standing(desk.instance, known["project"], [known["id"]])
    if known["id"] not in now:
        raise Gone
    raw = now[known["id"]]
    change, asked = change_of(desk, writing, known, workwrite.words(raw))
    book[task] = {**known, "agent": writing.agent, "asked": {**change.texts, **{key: writing.want[key] for key in workwrite.DATES if key in change.keys}}}
    save()
    book[task] = after(book[task], writing.want, change, workwrite.changed(desk.instance, raw, asked) if asked else raw)
    if "state" in change.keys:
        book[task].pop("owed", None)
        if writing.want["state"] == "stopped":
            book[task]["owed"] = workfields.ending(desk.tasks[task], desk.guard)
    save()


def own_part(whole: str, description: str) -> str:
    """Returns:
        The part of a description that is of the register: whole as it was
        sent, or all of it once OpenProject wrote it in its own way.
    """
    return whole if whole in description else description


def after(known: dict, want: dict, change: Change, raw: dict) -> dict:
    """Args:
        raw: the answer to the change.

    Returns:
        known after it. What a person changed at the same time is left for
        the next look, so only what was written counts as known here.
    """
    read, words = workwrite.read(raw), workwrite.words(raw)
    row = {name: value for name, value in known.items() if name != "asked"}
    row |= {"lock": read["lock"], "reason": "", **{key: read[key] for key in workwrite.DATES if key in change.keys}}
    row["words"] = {**known["words"], **{name: words[name] for name in change.texts}}
    row["theirs"] = {name: was for name, was in known["theirs"].items() if name not in change.texts}
    row["sent"] = {**known["sent"], **{key: want[key] for key in change.keys}}
    return {**row, "ours": own_part(change.whole, words["description"])} if "description" in change.texts else row


def paid(desk: Desk, book: dict, task: str, save: Callable[[], None]) -> None:
    """Returns:
        Nothing; the reason of a stopped task stands below its work package
        once, also when an earlier run could not write it.
    """
    row = book[task]
    if "owed" not in row:
        return
    if row["owed"] not in [one["text"] for one in workwrite.comments(desk.instance, row["id"]) if one["user"] == desk.instance.me]:
        workwrite.said(desk.instance, row["id"], row["owed"])
    del row["owed"]
    save()


def write(desk: Desk, book: dict, writing: Writing, save: Callable[[], None]) -> bool:
    """Args:
        save: keeps book; called before each request that makes or changes
            something and after it, so that a run that ends in the middle
            makes nothing twice.

    Returns:
        Whether OpenProject took it; the book says why it did not.
    """
    task = writing.task
    try:
        if standing(known_of(book, task)):
            changed(desk, book, writing, save)
        else:
            opened(desk, book, writing, save)
        for sent in workwrite.joined(desk.instance, book[task]["id"], book[task]["sent"], writing.want):
            book[task]["sent"] |= sent
            save()
        paid(desk, book, task, save)
        why = ""
    except Gone:
        why = LOST
    except ApiError as error:
        why = f"OpenProject did not take it: {error}"
    if why:
        noted(book, task, why)
    save()
    return not why


def speaks(desk: Desk, task: str, row: dict) -> bool:
    """Returns:
        Whether a comment may still go below the work package of the task.
    """
    if task not in desk.tasks or workfields.refused(task, desk.tasks[task], desk.guard):
        return False
    return desk.boards.right(row["agent"], row["project"], CHANGE) != NEVER


def written(desk: Desk, book: dict, writings: list[Writing], save: Callable[[], None]) -> int:
    """Returns:
        How many of writings this run took; the next one takes the others.
    """
    for writing in writings[:AT_ONCE]:
        write(desk, book, writing, save)
    for task in [task for task, row in book.items() if "owed" in row and speaks(desk, task, row)]:
        try:
            paid(desk, book, task, save)
        except ApiError as error:
            noted(book, task, f"its reason does not stand there yet: {error}")
    return len(writings[:AT_ONCE])
