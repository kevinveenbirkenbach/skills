from __future__ import annotations

import collections
import re
import time
from pathlib import Path

from .cloudagents import NOT_STARTED, SILENT
from .cloudagents import served as cloud_served
from .council import subagent
from .github import GITHUB
from .openproject import OPENPROJECT
from .openproject import served as openproject_served
from .register import ENDED, OPERATOR, REGISTER, is_open, read_register, status_of
from .settings import BOARD_COLUMNS
from .tasks import movable

WAITS, LAPTOP, REMOTE, DONE, OPEN, QUEUED = "waits", "laptop", "remote", "done", "open", "queued"
HELD = (WAITS, LAPTOP, REMOTE)
ALWAYS = (*HELD, DONE, OPEN, QUEUED)
NAMED = (*HELD, *BOARD_COLUMNS)
CLOUD_OVER = frozenset({"merged", "closed", "done", "handed over", "handed-over", "failed", "wrong user", "wrong-user"})
STATUS_WORDS = tuple((re.compile(words, re.IGNORECASE | re.ASCII), column) for words, column in (
    ("reject|cancel|duplicate|closed|done|resolved|finished", DONE),
    (r"review|test|qa\b|verif|approv", "review"),
    ("hold|wait|block|feedback|paused", QUEUED),
    ("progress|develop|doing|work|implement|build", "running"),
    ("new|open|to ?do|backlog|scheduled|specified|confirmed", OPEN),
))


def task_column(row: dict) -> str:
    """Returns:
        The column of a register row, by the rule of the board: done once it
        ended, laptop while it runs or is blocked after its start, else
        queued.
    """
    status = status_of(row)
    if status in ENDED:
        return DONE
    return LAPTOP if status == "running" or (status == "blocked" and row.get("start") is not None) else QUEUED


def cloud_column(lane: dict) -> str:
    """Returns:
        The column whose place a cloud agent holds: remote from its start to
        its end or its last package, by the rule the start door counts with
        (cloud_door.counted()), also while it waits for an answer; one whose
        start holds a place by the waiting list has it whatever the host saw
        of it, and one the host did not see start or whose start gave no sign
        of life for longer than it holds its place stands where its card does.
    """
    if lane["queue"] and lane["queue"]["holds"]:
        return REMOTE
    if lane["state"] in NOT_STARTED or (lane["queue"] and lane["queue"]["state"] == SILENT):
        return lane["column"]
    said = lane["status"]["state"] if lane["status"] else ""
    return DONE if lane["handed"] or lane["state"] in CLOUD_OVER or said in CLOUD_OVER else REMOTE


def package_column(row: dict, statuses: dict[int, dict], overrides: dict) -> str:
    """Args:
        row: a served work package.
        statuses: the served statuses by id.
        overrides: status id to board column, as the operator set it.

    Returns:
        Its column, by the rule of the page (OpenProjectInbox.standing()): the
        operator's mapping, then done for a closed status, the column whose
        STATUS_WORDS its name holds, open for the default one and for one
        OpenProject does not list, else the name itself. Never waits, laptop
        or remote, since no program works on it here.
    """
    status = statuses.get(row["status"]["id"]) if row["status"] else None
    if status is None:
        return OPEN
    if chosen := overrides.get(str(status["id"])):
        return chosen
    if status["closed"]:
        return DONE
    told = next((column for words, column in STATUS_WORDS if words.search(status["name"])), OPEN if status["default"] else status["name"])
    return "running" if told in ("", *HELD) else told


class BoardColumns:
    kept: Path

    def waiting_for_operator(self, tasks: dict[str, dict]) -> int:
        """Returns:
            How many cards and operator rows are open; an ask or a decision
            that lapsed longer than LAPSE_WINDOW ago is none, as in the inbox.
        """
        now = time.time()
        cards = (self.reviews.pending(), self.asks.waiting(now), self.decisions.waiting(now), self.rule_requests.pending())
        return sum(map(len, cards)) + sum(is_open(task, row, True) for task, row in tasks.items() if task.startswith(OPERATOR))

    def own_tasks(self, tasks: dict[str, dict]) -> list[dict]:
        """Returns:
            The rows of the register that are cards of their own: no helper
            and no task of an external principal.
        """
        outside = self.principal_names()
        named = [(str(row.get("worker", "")), row) for task, row in tasks.items() if movable(task)]
        return [row for worker, row in named if worker not in outside and not subagent(worker)]

    def package_columns(self) -> list[str]:
        plan = openproject_served(self.kept / OPENPROJECT)
        statuses, overrides = {status["id"]: status for status in plan["statuses"]}, self.settings.get()["openproject"]["statuses"]
        return [package_column(row, statuses, overrides) for row in plan["work_packages"]]

    def column_work(self) -> dict[str, int | None]:
        """Returns:
            How many cards each column holds now, the columns of ALWAYS first
            and every other one while a source gives it: tasks of the
            register, what waits for the operator, cloud agents, tasks of
            their waiting list and work packages. remote is None while no
            list says how many cloud agents run.
        """
        tasks, cloud = read_register(self.council / REGISTER), cloud_served(self.kept / GITHUB)
        lanes, waiting = cloud["lanes"], [REMOTE if row["queue"]["holds"] else row["column"] for row in cloud["waiting"]]
        found = collections.Counter([*map(task_column, self.own_tasks(tasks)), *map(cloud_column, lanes or []), *waiting, *self.package_columns()])
        found[WAITS] += self.waiting_for_operator(tasks)
        always = {name: found.pop(name, 0) for name in ALWAYS}
        return {**always, **({REMOTE: None} if lanes is None else {}), **dict(sorted(found.items()))}
