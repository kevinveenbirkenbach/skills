"""Writes the work package of a register task over the OpenProject API (requirement 453)."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import NamedTuple

import workfields
from halclient import Client, embedded, embedded_one, links
from packagefields import op_href

DATES = {"start": "startDate", "due": "dueDate"}
PEOPLE = {"R": "assignee", "A": "responsible"}
POINTS = "storyPoints"
NUMBERED = re.compile(r"/[0-9]+$")
REJECTED = re.compile(r"reject|cancel", re.IGNORECASE)
NAMES = {
    "queued": re.compile(r"new|open|to ?do|scheduled|specified|confirmed", re.IGNORECASE), "running": re.compile(r"progress|develop|doing|work|implement|build", re.IGNORECASE),
    "blocked": re.compile(r"hold|wait|block|paused", re.IGNORECASE), "done": re.compile(r"closed|done|resolved|finished", re.IGNORECASE), "stopped": REJECTED,
}
COLUMNS = {"queued": "open", "running": "running", "blocked": "queued", "done": "done", "stopped": "done"}
EVERY = {"status": {"operator": "*", "values": []}}


class Instance(NamedTuple):
    """Args:
        api: speaks with the token of the agents' own user.
        me: the id of that user.
        people: the OpenProject user of each person by the name the register
            uses.
        statuses: {id, name, closed, default, position} of each status.
        columns: the column the operator set for a status id of the board.
    """

    api: Client
    me: int
    people: dict[str, int]
    statuses: list[dict]
    columns: dict[str, str]

    def status(self, state: str) -> int | None:
        """Returns:
            The status a task of the register in this state has here: the
            one the operator set for its column, else the first whose name
            says it, else the default one for a waiting and the first
            closed one for an ended task; None leaves it as it is.
        """
        rows = sorted(self.statuses, key=lambda row: row["position"])
        fits = [row for row in rows if row["closed"] == (state in workfields.ENDED)]
        named = [row for row in fits if NAMES[state].search(row["name"])]
        last = {"queued": [row for row in rows if row["default"]], "running": [], "blocked": [], "done": fits, "stopped": fits}
        return next((row["id"] for row in [*self.chosen(state, fits), *named, *last[state]]), None)

    def chosen(self, state: str, fits: list[dict]) -> list[dict]:
        """Returns:
            Those of fits which the operator put into the column of state.
        """
        of_column = [row for row in fits if self.columns.get(str(row["id"])) == COLUMNS[state]]
        return [row for row in of_column if (state == "stopped") == bool(REJECTED.search(row["name"]))]

    def user(self, parties: list[str]) -> int:
        """Returns:
            The first of parties that is a person here, else the user of the
            agents.
        """
        return next((self.people[party] for party in parties if party in self.people), self.me)

    def watching(self, want: dict) -> list[int]:
        return sorted({self.people[party] for party in want["watchers"] if party in self.people})


def whole_text(want: dict, fields: set[str]) -> str:
    """Args:
        fields: those the project knows.

    Returns:
        The description, with the size as its last line where the project has
        no field for it.
    """
    size = want["points"]
    return want["description"] if size is None or POINTS in fields else f"{want['description']}\n\nComplexity: {size:g}"


def dates_of(want: dict, keys: set[str]) -> dict:
    return {DATES[key]: want[key] if want[key] else None for key in DATES if key in keys}


def links_of(instance: Instance, want: dict, keys: set[str]) -> dict:
    status = instance.status(want["state"]) if "state" in keys else None
    people = {PEOPLE[key]: op_href("users", instance.user(want[key])) for key in PEOPLE if key in keys}
    return people if status is None else {**people, "status": op_href("statuses", status)}


def body(instance: Instance, want: dict, keys: set[str], fields: set[str], texts: dict[str, str]) -> dict:
    """Args:
        want: workfields.wanted().
        keys: which of them to write.
        texts: the subject and the description to write.

    Returns:
        The fields as the API takes them.
    """
    found = dates_of(want, keys)
    if "points" in keys and POINTS in fields:
        found[POINTS] = None if want["points"] is None else round(want["points"])
    found |= {name: text if name == "subject" else {"raw": text} for name, text in texts.items()}
    joined = links_of(instance, want, keys)
    return {**found, "_links": joined} if joined else found


def read(raw: dict) -> dict:
    """Returns:
        {id, lock, updated, start, due, priority} of a work package.
    """
    priority = links(raw).get("priority")
    return {
        "id": raw["id"], "lock": raw.get("lockVersion"), "updated": raw.get("updatedAt"), "start": raw["startDate"] if raw.get("startDate") else "", "due": raw["dueDate"] if raw.get("dueDate") else "",
        "priority": priority.get("title") if isinstance(priority, dict) else None,
    }


def words(raw: dict) -> dict[str, str]:
    """Returns:
        {subject, description} of a work package.
    """
    text = raw.get("description")
    return {"subject": str(raw.get("subject")), "description": str(text.get("raw")) if isinstance(text, dict) else ""}


def of_agents(instance: Instance, project: int) -> list[dict]:
    """Returns:
        Every work package the agents' user ever made in project.
    """
    asked = [{"author": {"operator": "=", "values": [str(instance.me)]}}, EVERY]
    return instance.api.collection(f"/projects/{project}/work_packages", {"filters": json.dumps(asked)})


def fields_of(api: Client, path: str) -> set[str]:
    """Args:
        path: the form of a project or a work package.
    """
    schema = embedded_one(api.request("POST", path, None, {}), "schema")
    return {key for key, entry in schema.items() if isinstance(entry, dict) and entry.get("writable") is not False}


def created(instance: Instance, project: int, want: dict) -> dict:
    """Returns:
        The new work package as OpenProject shows it.
    """
    fields = fields_of(instance.api, f"/projects/{project}/work_packages/form")
    texts = {"subject": want["subject"], "description": whole_text(want, fields)}
    return instance.api.request("POST", f"/projects/{project}/work_packages", None, body(instance, want, set(want), fields, texts))


def changed(instance: Instance, now: dict, asked: dict) -> dict:
    """Args:
        now: the work package as it stands.
        asked: body().
    """
    return instance.api.request("PATCH", f"/work_packages/{now['id']}", None, {"lockVersion": now["lockVersion"], **asked})


def joined(instance: Instance, number: int, before: dict, wanted: dict) -> Iterator[dict]:
    """Args:
        before: {watchers, after} as this program left them.
        wanted: the same as the register has them now.

    Yields:
        before with each step that OpenProject took, one request at a time.
    """
    path, watching = f"/work_packages/{number}/watchers", {*before["watchers"]}
    for user in sorted(watching ^ {*wanted["watchers"]}):
        if user in watching:
            instance.api.request("DELETE", f"{path}/{user}")
        else:
            instance.api.request("POST", path, None, {"user": op_href("users", user)})
        watching ^= {user}
        yield {"watchers": sorted(watching), "after": before["after"]}
    follows = {*before["after"]}
    missing = sorted({*wanted["after"]} - follows)
    there = followed(instance, number) if missing else set()
    for other in missing:
        if other not in there:
            instance.api.request("POST", f"/work_packages/{number}/relations", None, {"type": "follows", "_links": {"to": op_href("work_packages", other)}})
        follows.add(other)
        yield {"watchers": sorted(watching), "after": sorted(follows)}


def followed(instance: Instance, number: int) -> set[int]:
    """Returns:
        The work packages this one follows already.
    """
    rows = [links(row).get("to") for row in instance.api.collection(f"/work_packages/{number}/relations") if row.get("type") == "follows"]
    return {int(end["href"].rsplit("/", 1)[-1]) for end in rows if isinstance(end, dict) and NUMBERED.search(str(end.get("href")))}


def said(instance: Instance, number: int, text: str) -> None:
    instance.api.request("POST", f"/work_packages/{number}/activities", None, {"comment": {"raw": text}})


def standing(instance: Instance, project: int, numbers: list[int]) -> dict[int, dict]:
    """Returns:
        The work packages with these numbers which stand in project, by
        number.
    """
    asked = [{"id": {"operator": "=", "values": [str(number) for number in numbers]}}, EVERY]
    return {row["id"]: row for row in instance.api.collection(f"/projects/{project}/work_packages", {"filters": json.dumps(asked)})}


def comments(instance: Instance, number: int) -> list[dict]:
    """Returns:
        {id, user, text} of each comment on it, the oldest first.
    """
    found = []
    for one in embedded(instance.api.get(f"/work_packages/{number}/activities"), "elements"):
        text, user = one.get("comment"), links(one).get("user")
        raw = text.get("raw") if isinstance(text, dict) else None
        name = int(user["href"].rsplit("/", 1)[-1]) if isinstance(user, dict) and NUMBERED.search(str(user.get("href"))) else None
        if isinstance(raw, str) and raw.strip():
            found.append({"id": one["id"], "user": name, "text": raw.strip()})
    return sorted(found, key=lambda one: one["id"])
