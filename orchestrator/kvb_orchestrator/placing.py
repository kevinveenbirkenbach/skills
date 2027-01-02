from __future__ import annotations

from pathlib import Path

from .errors import ToolError
from .register import UNASSIGNED, canonical_agents
from .signed import notes
from .skill_scripts import script_module
from .tasks import ENDED, OPEN_SHOWN, estimates_of, prio_of, status_of, wsjf

RANKING = "kvb-org-rasci/scripts/core/ranking.py"
UNRANKED = f"The open tasks stand in the order of their names, not of their rank, and only the first {OPEN_SHOWN} are listed: {{}}."
NO_RANKING = "the skill kvb-org-rasci is not installed; run make install in the skills repository"
NO_CIRCLE = "there is no circle {} to rank"


def check_ranked(circles: dict[str, dict], items: list[dict]) -> None:
    """Args:
        circles: CircleBook.listed().
        items: the notes changes of one signature, in their order.

    Raises:
        ToolError: one ranks a circle that is not there, nor made by a change
            before it.
    """
    there = set(circles)
    for argv in (item["argv"] for item in items):
        if argv[0] == notes.CIRCLE:
            there.add(argv[1])
        missing = next((circle for circle in argv[1:] if circle not in there), None) if argv[0] == notes.ORDER else None
        if missing:
            raise ToolError(NO_CIRCLE.format(missing))


def readable(row: dict) -> dict:
    """Args:
        row: a task of the register, as any agent wrote it.

    Returns:
        What the ranking reads of it, each field without a value of another
        shape than rasci.py writes.
    """
    after = row.get("after")
    texts = {field: row[field] for field in ("worker", "circle") if isinstance(row.get(field), str)}
    return {**texts, "prio": prio_of(row), "after": [task for task in after if isinstance(task, str)] if isinstance(after, list) else [], "estimates": row.get("estimates")}


def score_of(row: dict) -> float | None:
    found = wsjf(estimates_of(row))
    return None if found is None else found["score"]


def names_of(rows: dict[str, dict], agents: list[str]) -> dict[str, str]:
    workers = [row["worker"] for row in rows.values() if "worker" in row]
    return {worker: "" if agent == UNASSIGNED else agent for worker, agent in canonical_agents(workers, agents).items()}


def register_places(skills: Path, kept: Path, tasks: dict[str, dict], agents: list[str]) -> tuple[dict[str, int], dict[str, dict], str]:
    """Args:
        skills: the installed skills, whose kvb-org-rasci ranks the register.
        kept: the durable council root, which holds the circles and their
            order.
        tasks: the register rows by task.
        agents: the operator's agent order.

    Returns:
        (the rank, the layer that placed it, why there are none), the first
        two by open task: Ranking.ranks() and Ranking.layers() of that skill,
        so the hub holds no order of its own (requirement 380). Both are
        empty while it is not installed or cannot read the order of the
        circles.
    """
    module = script_module(skills / RANKING)
    if module is None:
        return {}, {}, UNRANKED.format(NO_RANKING)
    current = {task: readable(row) for task, row in tasks.items() if status_of(row) not in ENDED}
    try:
        circles = module.held(kept)
    except LookupError as error:
        return {}, {}, UNRANKED.format(error)
    ranking = module.Ranking(names_of(current, agents), [name for name in agents if name != UNASSIGNED], circles, score_of)
    return ranking.ranks(current), ranking.layers(current), ""


def placed(rows: list[dict], layers: dict[str, dict]) -> list[dict]:
    """Returns:
        rows, each task of the register with its "place" {"layer", "text"}.
    """
    return [{**row, "place": layers[row["task"]]} if row["task"] in layers else row for row in rows]
