"""The large tasks of the agents in OpenProject, as the hub sets and shows them (requirement 453)."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from .council import UNASSIGNED, canonical_agents
from .errors import ToolError
from .openproject import DAY, OPENPROJECT, instances, sources, text, whole
from .records import read_json
from .register import ENDED, status_of
from .signed import notes
from .skill_scripts import RASCI, script_module

__all__ = ["DEFAULTS", "OPENPROJECT", "boarded", "boards_item", "problem_of", "task_boards_setting", "task_gaps"]

TASKS_FILE = "tasks.json"
RIGHTS = ("allow", "ask", "never")
KEYS = ("on", "size", "boards", "rights")
LINE = ("agent", "project", "create", "change")
ALL = "*"
LINES_LIMIT = 200
SIZES = (1, 2, 3, 5, 8, 13, 21, 34, 55, 89)
DEFAULTS = {"on": False, "size": 8, "boards": {}, "rights": []}


def project_id(value: object, name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not 0 < value <= sources.ID_LIMIT:
        raise ToolError(f"{name} must be the whole number of an OpenProject project; take it from its address")
    return value


def board(value: object) -> int | str:
    """Args:
        value: the project of a circle: its id on the default instance, or
            <instance>:<id> on a further one (375).
    """
    name, _, ident = value.partition(":") if isinstance(value, str) else ("", "", "")
    if instances.further(name) and ident.isdecimal() and ident == str(int(ident)):
        project_id(int(ident), "task_boards.boards")
        return value
    return project_id(value, "task_boards.boards")


def rule(raw: object) -> dict:
    """Returns:
        {agent, project, create, change} of one line of the rules.
    """
    if not isinstance(raw, dict) or set(raw) != set(LINE):
        raise ToolError(f"a line of task_boards.rights must hold exactly {', '.join(LINE)}")
    if not isinstance(raw["agent"], str) or raw["agent"] != ALL and not notes.a_name(raw["agent"]):
        raise ToolError(f"task_boards.rights names an agent, or {ALL} for all")
    if any(raw[act] not in RIGHTS for act in LINE[2:]):
        raise ToolError(f"create and change must be one of {', '.join(RIGHTS)}")
    return {**raw, "project": project_id(raw["project"], "task_boards.rights")}


def boards_item(boards: dict) -> dict:
    return {"kind": "task-boards", "boards": boards}


def task_boards_setting(raw: object) -> dict:
    """Args:
        raw: {on, size, boards, rights}: whether large tasks go to
            OpenProject at all, the complexity from which one is large, the
            project of each circle by its id, and the rules, one line for an
            agent or for all in one project.

    Returns:
        The setting; ToolError for anything else and for two lines about the
        same agent and project.
    """
    if not isinstance(raw, dict) or set(raw) != set(KEYS):
        raise ToolError(f"task_boards must be an object with {', '.join(KEYS)}")
    if not isinstance(raw["on"], bool) or raw["size"] not in SIZES or isinstance(raw["size"], bool):
        raise ToolError(f"task_boards.on is true or false, and size one of {', '.join(map(str, SIZES))}")
    return {"on": raw["on"], "size": raw["size"], "boards": boards_of(raw["boards"]), "rights": rules(raw["rights"])}


def boards_of(raw: object) -> dict[str, int | str]:
    """Returns:
        The project of each circle, sorted by the id of the circle.
    """
    if not isinstance(raw, dict) or len(raw) > LINES_LIMIT or not all(isinstance(circle, str) and notes.CIRCLE_ID.fullmatch(circle) for circle in raw):
        raise ToolError(f"task_boards.boards names a project for at most {LINES_LIMIT} circles by their id")
    return {circle: board(value) for circle, value in sorted(raw.items())}


def rules(raw: object) -> list[dict]:
    if not isinstance(raw, list) or len(raw) > LINES_LIMIT:
        raise ToolError(f"task_boards.rights lists at most {LINES_LIMIT} lines")
    lines = [rule(line) for line in raw]
    if len({(line["agent"], line["project"]) for line in lines}) != len(lines):
        raise ToolError("task_boards.rights holds two lines for the same agent and project; keep one")
    return lines


def shown_package(raw: object) -> dict | None:
    """Args:
        raw: what the host wrote about one task.

    Returns:
        {id, url, project, reason, person} for the page: where its work
        package stands, why none does or what went wrong, and what a person
        changed there.
    """
    if not isinstance(raw, dict):
        return None
    person = raw["person"] if isinstance(raw.get("person"), dict) else {}
    url = raw["url"] if isinstance(raw.get("url"), str) and sources.URL.fullmatch(raw["url"]) else ""
    dates = {name: person[name] for name in ("start", "due") if isinstance(person.get(name), str) and (person[name] == "" or DAY.fullmatch(person[name]))}
    return {"id": whole(raw.get("id")), "url": text(url), "project": whole(raw.get("project")), "reason": text(raw.get("reason")), "person": {**dates, **({"priority": text(person["priority"])} if person.get("priority") else {})}}


def boarded(rows: list[dict], folder: Path) -> list[dict]:
    """Args:
        rows: the shown task rows.
        folder: the kept folder the host writes TASKS_FILE into.

    Returns:
        The rows, each task the host wrote about with its package.
    """
    held = read_json(folder / TASKS_FILE)
    tasks = held["tasks"] if isinstance(held, dict) and isinstance(held.get("tasks"), dict) else {}
    return [{**row, "package": found} if (found := shown_package(tasks.get(row["task"]))) else row for row in rows]


def problem_of(folder: Path) -> str:
    """Returns:
        Why the last run wrote nothing at all, "" when it did its work.
    """
    held = read_json(folder / TASKS_FILE)
    return text(held.get("error")) if isinstance(held, dict) else ""


def whole_row(row: dict) -> dict:
    """Returns:
        The register row with a status, roles and a worker of the shape that
        rasci.py expects.
    """
    return {**row, "status": status_of(row), "roles": row["roles"] if isinstance(row.get("roles"), dict) else {}, "worker": row["worker"] if isinstance(row.get("worker"), str) else ""}


def task_gaps(tasks: dict[str, dict], agents: list[str], skills: Path) -> list[dict]:
    """Args:
        agents: the operator's agent order.
        skills: the installed skills; their rasci.py says what a gap is.

    Returns:
        [{agent, tasks}]: how many open tasks of each agent miss a role or a
        key result, the most first.
    """
    script = script_module(skills / RASCI)
    if script is None:
        return []
    rows = {task: whole_row(row) for task, row in tasks.items()}
    lacking = [row["worker"] for task, row in rows.items() if row["status"] not in ENDED and script.gaps(task, row)]
    named = canonical_agents(lacking, [name for name in agents if name != UNASSIGNED])
    counted = Counter(named[worker] for worker in lacking)
    return [{"agent": agent, "tasks": number} for agent, number in sorted(counted.items(), key=lambda pair: (-pair[1], pair[0]))]
