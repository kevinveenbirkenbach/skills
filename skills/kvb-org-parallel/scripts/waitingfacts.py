"""Reads what the waiting list goes by: limit, lanes, agents, packages and use (requirement 480)."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path

import cloud_door as door
import cloud_use as use
import waitinglist

USE = "cloud-use.json"
ROUNDS = "rows/cloud-*/"
COLUMN = "remote"
LANE = re.compile(r"P([0-9]{1,3})")
REGISTER = "rasci.json"
ENDED = ("done", "stopped")
SKEW = 300


def council() -> Path:
    return door.helper("councilroot").root()


def board_in(file: Path) -> dict:
    """Args:
        file: what the hub keeps of the board, in its own folder, which no
            sandboxed agent writes.

    Returns:
        {limits, lanes} as the operator and the chairman set them, none of
        either while nobody changed one yet; {} when nobody can read it.
    """
    if file.parent.is_dir() and not os.path.lexists(file):
        return {"limits": {}, "lanes": {}}
    return door.held(file)


def limit_in(board: dict) -> int:
    """Args:
        board: board_in().

    Returns:
        The limit of the column Remote, at most door.MOST (480), also where the
        board sets a higher one or none.

    Raises:
        door.Closed: the board names no limits or one that is no number.
    """
    limits = board.get("limits")
    if not isinstance(limits, dict):
        raise door.Closed("the board of the hub cannot be read, so nobody knows the limit of Remote and nothing new starts")
    limit = limits.get(COLUMN)
    if limit is None:
        return door.MOST
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 0:
        raise door.Closed("the board names a limit of Remote that is no whole number, so nothing new starts")
    return min(limit, door.MOST)


def listed_in(home: Path) -> dict:
    """Raises:
        door.Closed: the list of the host's timer is missing or of another form.
    """
    listed = door.held(home / door.AGENTS)
    if not isinstance(listed.get("lanes"), list) or not isinstance(listed.get("over"), dict) or listed.get("t") is None:
        raise door.Closed(f"{home / door.AGENTS} does not say which agents work, so nothing new starts; the timer kvb-orchestrator-github writes it")
    return listed


def open_tasks() -> set[str]:
    """Returns:
        The tasks of the register that did not end.

    Raises:
        door.Closed: the register cannot be read.
    """
    register = door.read(council() / REGISTER)
    if register is None:
        raise door.Closed("the register of the tasks cannot be read, so nobody knows which lane of the board still counts and nothing new starts")
    return {task for task, row in register.items() if isinstance(row, dict) and row.get("status") not in ENDED}


def pins_in(board: dict) -> dict[str, int]:
    """Returns:
        The pin of each of open_tasks() the operator or the chairman moved to
        a lane, for a lane stays signed after its task ended; a pin any agent
        can write into the register moves no start (480).

    Raises:
        door.Closed: the board names no lanes.
    """
    lanes = board.get("lanes")
    if not isinstance(lanes, dict):
        raise door.Closed("the board of the hub cannot be read, so nobody knows the lane of a task and nothing new starts")
    tasks = open_tasks() if lanes else set()
    return {task: int(pin[1]) for task, lane in lanes.items() if task in tasks and isinstance(lane, str) and (pin := LANE.fullmatch(lane))}


def epoch(stamp: str) -> float:
    return datetime.fromisoformat(stamp).timestamp()


def use_in(home: Path, listed: dict, now: float) -> dict[str, dict]:
    """Returns:
        The use of each account with what the agents measured last, as
        cloud_use.heard() takes their word.
    """
    found = door.held(home / USE).get("accounts") or {}
    for account in listed["accounts"]:
        figure = account["use"]
        if not figure:
            continue
        resets, at = epoch(figure["resets"]), epoch(figure["measured"])
        if at <= now + SKEW and now < resets <= at + use.WEEK + SKEW:
            found[account["label"]] = use.heard(found.get(account["label"]), figure["week"], resets, at)
    return found


def kept_use(home: Path, accounts: dict[str, dict]) -> None:
    door.write(home / USE, {"v": 1, "accounts": accounts})


def measured(home: Path, label: str, said: object, now: float) -> None:
    """Notes the use an agent runtime tells its status line, without a model.

    Args:
        said: {rate_limits: {seven_day: {used_percentage, resets_at}}}, the
            JSON Claude Code gives its status line; the name of the window is
            its own, any runtime can write the same.

    Raises:
        ValueError: it names no share of the week.

    Returns:
        Nothing; it counts more than any word of an agent.
    """
    rates = said.get("rate_limits") if isinstance(said, dict) else None
    week = rates.get("seven_day") if isinstance(rates, dict) else None
    share, resets = (week.get("used_percentage"), week.get("resets_at")) if isinstance(week, dict) else (None, None)
    if not use.told(share) or not use.told(resets) or not 0 <= share <= 100 or not now < resets <= now + use.WEEK + SKEW:
        raise ValueError("the input names no used_percentage and resets_at of rate_limits.seven_day")
    home.mkdir(parents=True, exist_ok=True)
    with door.alone(home):
        accounts = door.held(home / USE).get("accounts") or {}
        kept_use(home, {**accounts, label: use.read_here(accounts.get(label), share, resets, now)})


def seen_in(home: Path, listed: dict) -> float:
    """Returns:
        The moment up to which the list and the packages are known.

    Raises:
        door.Closed: nobody could read the packages yet, so an agent that
            handed one in would look silent.
    """
    read = door.held(home / door.PACKAGES).get("t")
    if read is None:
        raise door.Closed("nobody could read the packages of the agents yet, so nothing new starts")
    return min(listed["t"], read)


def unread_in(home: Path) -> dict[str, float]:
    return door.held(home / door.PACKAGES).get("unread") or {}


def facts_in(home: Path, labels: set[str], pins: dict[str, int], now: float) -> waitinglist.Facts:
    """Args:
        labels: the accounts the waiting tasks start on.
        pins: pins_in(), {} for a look that starts nothing.

    Returns:
        The facts of this moment; whoever calls it holds the door.
    """
    listed = listed_in(home)
    accounts = use_in(home, listed, now)
    kept_use(home, accounts)
    return waitinglist.Facts(
        now, seen_in(home, listed), {agent["topic"]: agent for agent in listed["lanes"]}, listed["over"], door.packages_in(home), unread_in(home), pins,
        {label: use.forecast(label, accounts.get(label), now) for label in labels | set(accounts)},
    )


def answered(text: str) -> object:
    """Returns:
        The JSON in text, None for anything else.
    """
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        return None
