"""The one order of the register's tasks (requirement 380): the rank of the
circle a task is done for, the rank of its agent, the pin, the WSJF score.
rasci.py, the queue and the hub rank through it.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

CIRCLES = "memory-circles.json"
ORDER = "memory-circle-order.json"
CIRCLE, AGENT, PRIO, WSJF, NAME, AFTER = "circle", "agent", "prio", "wsjf", "name", "after"
NO_CIRCLE = "none yet"
LAYERS = (CIRCLE, AGENT, PRIO, PRIO, WSJF, WSJF, NAME)


def content(file: Path) -> dict:
    """Returns:
        The JSON object of file, {} while there is none.

    Raises:
        LookupError: the file holds no JSON object.
    """
    try:
        found = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError) as error:
        raise LookupError(f"{file} cannot be read: {error}") from None
    if isinstance(found, dict):
        return found
    raise LookupError(f"{file} holds no JSON object")


def whole(row: object) -> bool:
    return isinstance(row, dict) and isinstance(row.get("name"), str) and isinstance(row.get("agents"), list)


class Circles(NamedTuple):
    """Args:
        rows: {"name", "agents", "people", "circles"} by circle, in the order
            circles.py of kvb-dream keeps them.
        order: the circles the operator ranked, the first one first.
    """

    rows: dict[str, dict]
    order: list[str]

    def of(self, row: dict, agent: str) -> str:
        """Args:
            row: a task of the register.
            agent: the agent that works on it.

        Returns:
            The circle the task is done for: the one it names, else the first
            one of its agent, "" without any.
        """
        named = row.get("circle")
        if named in self.rows:
            return named
        return next((circle for circle, held in self.rows.items() if agent in held["agents"]), "")

    def checked(self, circle: str) -> str:
        """Returns:
            circle, the type of `--circle`: the id of a circle that exists, ""
            for the first one of the task's agent.

        Raises:
            argparse.ArgumentTypeError: there is no such circle.
        """
        if circle and circle not in self.rows:
            raise argparse.ArgumentTypeError(f"there is no circle {circle!r}; the circles are {', '.join(self.rows) or NO_CIRCLE}")
        return circle

    def place(self, circle: str) -> int:
        return self.order.index(circle) if circle in self.order else len(self.order)

    def told(self, circle: str) -> str:
        if not circle:
            return "no circle"
        name = self.rows[circle]["name"]
        return f"circle {name} rank {self.place(circle) + 1}" if circle in self.order else f"circle {name} without a rank"


NONE = Circles({}, [])


def with_circle(parser: argparse.ArgumentParser, circles: Callable[[], Circles]) -> argparse.ArgumentParser:
    """Args:
        parser: takes `--circle` as well.
        circles: reads the circles once a value is given.
    """
    parser.add_argument("--circle", type=lambda circle: circles().checked(circle))
    return parser


def held(folder: Path) -> Circles:
    """Args:
        folder: the durable council root, where circles.py of kvb-dream keeps
            what the operator signed.

    Returns:
        The circles and their order, a circle that is gone left out of it.

    Raises:
        LookupError: from content(), a circle without its name or agents, or
            the order is no list of circles.
    """
    rows, order = content(folder / CIRCLES), content(folder / ORDER).get("order", [])
    broken = [circle for circle, row in rows.items() if not whole(row)]
    if broken:
        raise LookupError(f"{folder / CIRCLES} holds no name or no agents of the circle {', '.join(broken)}")
    if not isinstance(order, list) or not all(isinstance(circle, str) for circle in order):
        raise LookupError(f"{folder / ORDER} holds no list of circles")
    return Circles(rows, [circle for circle in order if circle in rows])


class Ranking(NamedTuple):
    """Args:
        agents: the agent each worker text stands for.
        order: the agents the operator ranked, the first one first.
        circles: held().
        score: the WSJF score of a task, None without one.
    """

    agents: dict[str, str]
    order: list[str]
    circles: Circles
    score: Callable[[dict], float | None]

    def agent(self, row: dict) -> str:
        worker = row.get("worker")
        return self.agents.get(worker, "") if isinstance(worker, str) else ""

    def key(self, task: str, row: dict) -> tuple:
        agent, pin, score = self.agent(row), row.get(PRIO), self.score(row)
        place = self.order.index(agent) if agent in self.order else len(self.order)
        return (self.circles.place(self.circles.of(row, agent)), place, pin is None, 0 if pin is None else pin, score is None, 0 if score is None else -score, task)

    def ranked(self, rows: dict[str, dict]) -> list[str]:
        """Returns:
            The tasks by key(), each behind the ones it comes after.
        """
        placed: dict[str, None] = {}
        for task in sorted(rows, key=lambda name: self.key(name, rows[name])):
            trail = {} if task in placed else {task: iter(rows[task].get(AFTER, []))}
            while trail:
                last = next(reversed(trail))
                before = next((name for name in trail[last] if name in rows and name not in placed and name not in trail), None)
                if before is None:
                    del trail[last]
                    placed[last] = None
                else:
                    trail[before] = iter(rows[before].get(AFTER, []))
        return list(placed)

    def ranks(self, rows: dict[str, dict]) -> dict[str, int]:
        """Returns:
            The rank of each task from 0 on. Neighbours that differ by their
            name alone share one, so their jobs run first in, first out.
        """
        found: dict[str, int] = {}
        last, rank = None, -1
        for task in self.ranked(rows):
            key = self.key(task, rows[task])[:-1]
            rank += key != last
            last, found[task] = key, rank
        return found

    def layers(self, rows: dict[str, dict]) -> dict[str, dict]:
        """Returns:
            Per task {"layer", "text"}: the layer that placed it, the first
            one that tells it from the task before it, for the first task
            from the one behind it, AFTER where a task that follows another
            stands behind it; and what the layers say of it.
        """
        order = self.ranked(rows)
        keys = {task: self.key(task, rows[task]) for task in order}
        found = {}
        for at, task in enumerate(order):
            above, below = (order[at - 1], task) if at else (task, order[at + 1] if len(order) > 1 else task)
            layer = AFTER if keys[above] > keys[below] else next((name for name, mine, theirs in zip(LAYERS, keys[above], keys[below], strict=True) if mine != theirs), NAME)
            found[task] = {"layer": layer, "text": self.told(rows[task], layer)}
        return found

    def line(self, rows: dict[str, dict], task: str) -> str:
        """Returns:
            The line `get` prints of an open task's place, "" for any other.
        """
        return f"place: {self.layers(rows)[task]['text']}\n" if task in rows else ""

    def told(self, row: dict, layer: str) -> str:
        agent, score = self.agent(row), self.score(row)
        ranked = f"agent {agent} rank {self.order.index(agent) + 1}" if agent in self.order else f"agent {agent} without a rank" if agent else "no agent"
        words = {PRIO: f"prio {row['prio']}" if row.get("prio") is not None else "no prio", WSJF: "no WSJF" if score is None else f"WSJF {score:g}",
                 NAME: "first in, first out", AFTER: "waits for the task before it"}
        return ", ".join([self.circles.told(self.circles.of(row, agent)), ranked, *([words[layer]] if layer in words else [])])
