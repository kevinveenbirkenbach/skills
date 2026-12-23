from __future__ import annotations

import bisect
import functools
import itertools
import math
from collections.abc import Callable
from dataclasses import dataclass, field

from .council import agent
from .names import Directory
from .register import ENDED, parties, status_of

HALF_LIFE = 1800.0
INNER = 150.0
OUTER = 300.0
TRACK_STEPS = 12


@dataclass(frozen=True, slots=True)
class Contacts:
    """Args:
        radio: rows with ts, source and targets as node keys.
        tasks: register rows; workers and role holders are names.
        claims: claims; their session is a node key.
    """

    radio: list[dict]
    tasks: dict[str, dict]
    claims: list[dict]


@dataclass(frozen=True, slots=True)
class Sampling:
    """Args:
        nodes: graph nodes as affinity() takes them.
        radio: rows with ts, source and targets as node keys, sorted by ts.
        tasks: register rows.
        claims: claims.
        span: the first and the last moment to sample.
        directory: resolves a name to its node key at a moment.
        steps: the intervals between the samples; 0 samples nothing.
    """

    nodes: list[dict]
    radio: list[dict]
    tasks: dict[str, dict]
    claims: list[dict]
    span: tuple[float, float]
    directory: Directory
    steps: int


def pair_weight(weights: dict[tuple[str, str], float], first: str, second: str) -> float:
    return weights.get((min(first, second), max(first, second)), 0.0)


def chain(names: list[str], weights: dict[tuple[str, str], float], activity: dict[str, float]) -> list[str]:
    left = sorted(names, key=lambda name: (name.lower(), name))
    if not left:
        return []
    current = max(left, key=lambda name: activity[name])
    order = [current]
    left.remove(current)
    while left:
        last = current
        current = max(left, key=lambda name: (pair_weight(weights, last, name), activity[name]))
        order.append(current)
        left.remove(current)
    return order


@dataclass(frozen=True, slots=True)
class Bonds:
    """Args:
        activity: how much each agent on the circle talked and worked.
        weights: how much each two of them did so together, as pair_weight()
            reads it.
    """

    activity: dict[str, float]
    weights: dict[tuple[str, str], float] = field(default_factory=dict)

    def link(self, first: str, second: str, amount: float) -> None:
        if first != second and first in self.activity and second in self.activity:
            pair = (min(first, second), max(first, second))
            self.weights[pair] = self.weights.get(pair, 0.0) + amount
            self.activity[first] += amount
            self.activity[second] += amount

    def link_all(self, members: set[str]) -> None:
        for first, second in itertools.combinations(sorted(members), 2):
            self.link(first, second, 1.0)

    def add_radio(self, radio: list[dict], end: float) -> None:
        """Args:
            radio: the rows of Contacts.
            end: the moment the decay counts back from.
        """
        for row in radio:
            fade = 0.5 ** (max(end - row["ts"], 0.0) / HALF_LIFE)
            if row["source"] in self.activity and not row["targets"]:
                self.activity[row["source"]] += fade
            for target in row["targets"]:
                self.link(row["source"], target, fade)

    def add_work(self, contacts: Contacts, key_of: Callable[[str], str]) -> None:
        """Args:
            contacts: whose open tasks link everybody on one of them, and
                everybody on tasks that share a workdir or a branch.
            key_of: maps a name to its node key.
        """
        places: dict[str, set[str]] = {}
        for task, row in sorted(contacts.tasks.items()):
            if status_of(row) in ENDED:
                continue
            members = {key_of(agent(row.get("worker"))), *map(key_of, parties(row))} | {claim["session"] for claim in contacts.claims if claim["office"] == task}
            members.discard("")
            self.link_all(members)
            for place in (row.get("workdir"), row.get("branch")):
                if isinstance(place, str) and place.strip():
                    places.setdefault(place.strip(), set()).update(members)
        for members in places.values():
            self.link_all(members)


def orbit_of(order: list[str], bonds: Bonds) -> dict[str, dict]:
    """Args:
        order: the chain() of the agents around the circle.

    Returns:
        {key: {angle, radius}}: neighbours closer the stronger their bond,
        the most active agent on INNER, one without activity on OUTER.
    """
    gaps = [1.0 / (1.0 + pair_weight(bonds.weights, first, second)) for first, second in zip(order, order[1:] + order[:1], strict=True)]
    total = sum(gaps) or 1.0
    top = max(bonds.activity.values(), default=0.0)
    angle = -math.pi / 2
    orbit = {}
    for name, gap in zip(order, gaps, strict=True):
        share = bonds.activity[name] / top if top > 0 else 0.0
        orbit[name] = {"angle": round(angle, 4), "radius": round(OUTER - (OUTER - INNER) * share, 2)}
        angle += 2 * math.pi * gap / total
    return orbit


def affinity(nodes: list[dict], contacts: Contacts, end: float, key_of: Callable[[str], str]) -> dict:
    """Args:
        nodes: graph nodes keyed by session; chair and session nodes take part.
        contacts: what ties the agents together.
        end: the moment the decay counts back from.
        key_of: maps a name to its node key.

    Returns:
        orbit: {key: {angle, radius}}, closer and inner for agents that talk
            or work together recently; order: the keys around the circle.
    """
    names = [node["id"] for node in nodes if node["kind"] in ("chair", "session")]
    bonds = Bonds(dict.fromkeys(names, 0.0))
    bonds.add_radio(contacts.radio, end)
    bonds.add_work(contacts, key_of)
    for node in nodes:
        if node["kind"] == "subagent" and node["parent"] in bonds.activity:
            bonds.activity[node["parent"]] += 1.0
    order = chain(names, bonds.weights, bonds.activity)
    return {"orbit": orbit_of(order, bonds), "order": order}


def sampled(found: Sampling) -> list[dict]:
    """Returns:
        steps + 1 samples {ts, orbit}, evenly spaced over span, each orbit the
        affinity() layout of the radio heard up to its moment.
    """
    if found.steps <= 0:
        return []
    start, end = found.span
    stamps = [row["ts"] for row in found.radio]
    samples = []
    for moment in [start + (end - start) * index / found.steps for index in range(found.steps)] + [end]:
        heard = Contacts(found.radio[: bisect.bisect_right(stamps, moment)], found.tasks, found.claims)
        layout = affinity(found.nodes, heard, moment, functools.partial(found.directory.key, ts=moment))
        samples.append({"ts": moment, "orbit": layout["orbit"]})
    return samples


def track(*read: *tuple[list[dict], list[dict], dict[str, dict], list[dict], tuple[float, float], Directory, int]) -> list[dict]:
    """Args:
        read: the fields of Sampling in their order.

    Returns:
        The sampled() layouts.
    """
    return sampled(Sampling(*read))
