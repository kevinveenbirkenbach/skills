"""Which project the large tasks of an agent go to, and who may write there (requirement 453)."""

from __future__ import annotations

import contextlib
import json
import sqlite3
from pathlib import Path
from typing import NamedTuple

import cloudshelf

SETTINGS = "settings.json"
SECTION = "task_boards"
PEOPLE = "people.db"
ALL = "*"
ALLOW, ASK, NEVER = "allow", "ask", "never"
CREATE, CHANGE = "create", "change"
OPERATOR = "Operator"
CIRCLES = Path("kvb-dream") / "scripts" / "circles.py"
HISTORY = CIRCLES.with_name("history.py")
MEMBERS = "SELECT people.name AS name, people.roles AS roles, identities.value AS value FROM people JOIN identities ON identities.person = people.id WHERE identities.kind = 'openproject' AND identities.value NOT LIKE '%@%' ORDER BY identities.seq DESC"


class Unknown(Exception):
    """Args:
        The message says what nobody can read, so that nothing is written.
    """


def held(state: Path) -> dict:
    """Args:
        state: the state folder of the hub.

    Returns:
        Its setting {on, size, boards, rights} with columns, the column the
        operator set for a status id; {"on": False} before the hub saved one.
    """
    try:
        found = json.loads((state / SETTINGS).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"on": False}
    except (OSError, ValueError) as error:
        raise Unknown(f"the settings of the hub do not read: {error}") from error
    return {**found[SECTION], "columns": found["openproject"]["statuses"]} if SECTION in found else {"on": False}


def circles(skills: Path, kept: Path) -> dict[str, dict]:
    """Args:
        kept: the durable folder that holds the notes and their circles.

    Returns:
        The signed circles of this laptop, {name, agents, people, circles} by id.
    """
    ledger, history = cloudshelf.script(skills, CIRCLES), cloudshelf.script(skills, HISTORY)
    if ledger is None or history is None:
        raise Unknown(f"{CIRCLES} is not installed")
    return ledger.Ledger(history.History(Path("/"), kept)).circles()


def people(state: Path) -> dict[str, int]:
    """Returns:
        The OpenProject user of each person of the hub by name, the operator
        also under the name the register uses.
    """
    file = state / PEOPLE
    if not file.is_file():
        return {}
    with contextlib.closing(sqlite3.connect(f"{file.as_uri()}?mode=ro", uri=True)) as db:
        rows = db.execute(MEMBERS).fetchall()
    return {named: int(value) for name, told, value in rows for named in ([name, OPERATOR] if "operator" in json.loads(told) else [name])}


def the_one(projects: set[int | str], agent: str, names: str) -> tuple[int | None, str]:
    """Args:
        projects: what the circles of agent name; text is a project of
            another instance.
        names: these circles.

    Returns:
        Boards.place().
    """
    if not projects:
        return None, f"no project is set for the circle {names}"
    if any(isinstance(project, str) for project in projects):
        return None, f"the project of the circle {names} lies on another OpenProject than the one the agents write to"
    return (projects.pop(), "") if len(projects) == 1 else (None, f"{agent} belongs to {names}, and these name different projects")


class Boards(NamedTuple):
    """Args:
        setting: held().
        circles: circles().
    """

    setting: dict
    circles: dict[str, dict]

    def above(self, circle: str, below: frozenset[str]) -> list[str]:
        """Args:
            below: the circles the way came through, so that two which hold
                each other end it.

        Returns:
            circle and those around it, up to the first with a board.
        """
        if circle in self.setting["boards"]:
            return [circle]
        way = below | {circle}
        around = [other for other, row in self.circles.items() if circle in row["circles"] and other not in way]
        return [found for other in around for found in self.above(other, way)]

    def place(self, agent: str) -> tuple[int | None, str]:
        """Returns:
            (project, "") of the circle agent belongs to, or of the next one
            around it, else (None, why nothing is written).
        """
        own = [circle for circle, row in self.circles.items() if agent in row["agents"]]
        if not own:
            return None, f"{agent} belongs to no circle"
        projects = {self.setting["boards"][circle] for mine in own for circle in self.above(mine, frozenset())}
        names = ", ".join(sorted(self.circles[circle]["name"] for circle in own))
        return the_one(projects, agent, names)

    def right(self, agent: str, project: int, act: str) -> str:
        """Returns:
            What the rules say about act: the line of this agent, else the
            line for all, else ASK.
        """
        lines = {line["agent"]: line for line in self.setting["rights"] if line["project"] == project}
        found = next((lines[name] for name in (agent, ALL) if name in lines), None)
        return found[act] if found else ASK
