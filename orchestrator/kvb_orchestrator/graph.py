from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import NamedTuple

from .council import CHAIR_OFFICE, HUMAN, agent, ordered, subagent
from .names import Directory
from .orbits import Contacts, affinity
from .people import AGENT_ROLE, INTERNAL, OPERATOR_ROLE
from .records import shown
from .register import ENDED, parties, status_of


@dataclass(frozen=True, slots=True)
class Scene:
    """Args:
        radio: message rows with ts, class, and source and targets as node
            keys.
        grant_rows: the chair's grants, their target a node key.
        tasks: register rows.
        claims: claims; their session is a node key.
        span: the first and the last moment the graph shows.
        directory: resolves a name to its node key at a moment.
    """

    radio: list[dict]
    grant_rows: list[dict]
    tasks: dict[str, dict]
    claims: list[dict]
    span: tuple[float, float]
    directory: Directory


class Place(NamedTuple):
    """Args:
        key: the node key.
        kind: operator, chair, session or subagent.
        parent: the key a subagent circles, None for every other kind.
        label: the name shown at it.
    """

    key: str
    kind: str
    parent: str | None
    label: str


def chair_of(claims: list[dict], directory: Directory, end: float) -> str:
    """Returns:
        The node key of the chair office's holder, empty while it is vacant.
    """
    claim = next((claim for claim in claims if claim["office"] == CHAIR_OFFICE), None)
    if claim is None:
        return ""
    if claim["session"] != "-":
        return claim["session"]
    return directory.key(claim["agent"], end)


def parent_of(roles: dict[str, str], known: set[str], fallback: str) -> str:
    for letter in "AR":
        names = sorted(name for name, letters in roles.items() if letter in letters and name in known)
        if names:
            return names[0]
    return fallback


def duties(name: str, task: str, row: dict, holders: dict[str, dict[str, dict]]) -> dict:
    entry = {"task": task, "title": shown(row.get("title")), "status": status_of(row), "worker": False, "letters": ""}
    return holders.setdefault(name, {}).setdefault(task, entry)


def edges(radio: list[dict], grant_rows: list[dict], chair: str) -> list[dict]:
    counts: Counter[tuple[str, str, str]] = Counter()
    for row in (row for row in radio if row["source"]):
        for target in row["targets"] or ["*"]:
            counts[(row["source"], target, row["class"])] += 1
    for grant in grant_rows:
        counts[(chair, grant["target"], "grant")] += 1
    return [{"source": s, "target": t, "class": c, "count": n} for (s, t, c), n in sorted(counts.items())]


def attending(scene: Scene, workers: dict[str, str]) -> set[str]:
    """Args:
        workers: the worker of each open task.

    Returns:
        The node keys of who sent or got a message, claims an office under a
        name or works on an open task, "" for one without a name.
    """
    end = scene.span[1]
    keys = {row["source"] for row in scene.radio} | {key for row in scene.radio for key in row["targets"]}
    keys |= {claim["session"] for claim in scene.claims if claim["agent"] and claim["session"] != "-"}
    return keys | {scene.directory.key(name, end) for name in workers.values() if not subagent(name)}


def letters_of(row: dict, scene: Scene) -> dict[str, str]:
    """Returns:
        The RASCI letters of a task by node key, those of two names of one
        session joined.
    """
    roles: dict[str, str] = {}
    for name, letters in parties(row).items():
        key = scene.directory.key(name, scene.span[1])
        roles[key] = roles.get(key, "") + letters
    return roles


def staffed(scene: Scene, workers: dict[str, str], chair: str, known: set[str]) -> tuple[dict[str, dict[str, dict]], list[Place]]:
    """Args:
        workers: the worker of each open task.
        chair: the node key of the chair, "" while it is vacant.
        known: the keys of the nodes a subagent may circle.

    Returns:
        The duties() of each node key by task, and the places of the
        subagents, each at the parent_of() its task.
    """
    holders: dict[str, dict[str, dict]] = {}
    moons: dict[str, Place] = {}
    for task, worker in workers.items():
        row = scene.tasks[task]
        roles = letters_of(row, scene)
        holder = scene.directory.key(worker, scene.span[1])
        if subagent(worker):
            parent = parent_of(roles, known, chair or HUMAN)
            holder = f"{worker} @ {parent}"
            moons[holder] = Place(holder, "subagent", parent, worker)
        if holder:
            duties(holder, task, row, holders)["worker"] = True
        for key, letters in roles.items():
            duties(key, task, row, holders)["letters"] += letters
    return holders, [moons[key] for key in ordered(set(moons))]


def node(place: Place, scene: Scene, tasks: list[dict]) -> dict:
    """Args:
        tasks: the duties() of the place.
    """
    begin, end = scene.span
    return {
        "id": place.key,
        "kind": place.kind,
        "parent": place.parent,
        "label": place.label,
        "names": scene.directory.names(place.key) or [place.label],
        "timeline": scene.directory.timeline(place.key, begin) or [{"name": place.label, "since": end}],
        "tasks": tasks,
        "claims": [claim for claim in scene.claims if claim["session"] == place.key],
        "scope": INTERNAL,
        "roles": [OPERATOR_ROLE if place.kind == "operator" else AGENT_ROLE],
    }


def drawn(scene: Scene) -> dict:
    """Returns:
        nodes: the operator, the chair, every other agent by its label and
            the subagents; edges: the edges() between them; layout: their
            affinity().
    """
    end, directory = scene.span[1], scene.directory
    workers = {task: agent(row.get("worker")) for task, row in sorted(scene.tasks.items()) if status_of(row) not in ENDED}
    chair = chair_of(scene.claims, directory, end)
    found = sorted(attending(scene, workers) - {"", HUMAN, chair}, key=lambda key: (directory.label(key, end).lower(), key))
    holders, moons = staffed(scene, workers, chair, {chair, *found} - {""})
    places = [
        Place(HUMAN, "operator", None, HUMAN),
        *([Place(chair, "chair", None, directory.label(chair, end))] if chair else []),
        *(Place(key, "session", None, directory.label(key, end)) for key in found),
        *moons,
    ]
    nodes = [node(place, scene, list(holders.get(place.key, {}).values())) for place in places]
    layout = affinity(nodes, Contacts(scene.radio, scene.tasks, scene.claims), end, lambda name: directory.key(name, end))
    return {"nodes": nodes, "edges": edges(scene.radio, scene.grant_rows, chair or HUMAN), "layout": layout}


def graph(*read: *tuple[list[dict], list[dict], dict[str, dict], list[dict], tuple[float, float], Directory]) -> dict:
    """Args:
        read: the fields of Scene in their order.

    Returns:
        The drawn() graph.
    """
    return drawn(Scene(*read))
