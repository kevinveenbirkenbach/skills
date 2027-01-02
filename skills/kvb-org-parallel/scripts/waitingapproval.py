"""Reads, checks and pins the list of tasks the operator approves (requirement 480)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import cloud_door as door
import cloud_round as rounds
import cloudlanes
import startlog
import waitingfacts

LIST = "cloud-waiting.json"
EXTRA = ("task", "session", "why")
TASK = re.compile(r"(?:[a-z0-9][a-z0-9._-]*(?:/[a-z0-9][a-z0-9._-]*)*)?")
ADDRESS = re.compile(rf"(?:{startlog.SESSION.pattern})?")
WHY = re.compile(r"[^\s].{8,298}[^\s]")
NUMBER = re.compile(r"[0-9a-f]{32}")


def held_list(home: Path) -> dict:
    """Raises:
        door.Closed: the approved list is there and cannot be read.
    """
    if not (home / LIST).exists():
        return {"claude": "", "tasks": []}
    found = door.held(home / LIST)
    if not isinstance(found.get("tasks"), list):
        raise door.Closed(f"{home / LIST} cannot be read, so nothing new starts")
    return found


def lanes_of(raw: object, file: Path) -> list[dict]:
    """Raises:
        Refused: LIST is no object with lanes that hold EXTRA.
    """
    lanes = raw.get("lanes") if isinstance(raw, dict) else None
    if not isinstance(lanes, list) or not all(isinstance(lane, dict) and set(EXTRA) <= set(lane) for lane in lanes):
        raise rounds.Refused(f"{file} holds no lanes with {', '.join(EXTRA)}: print one with propose")
    return lanes


def planned(file: Path) -> list[dict]:
    """Returns:
        The tasks of LIST: each lane, checked as a lane of a round, with its
        account, folder, owner and goal.

    Raises:
        Refused: a lane is malformed, gives no reason or no order, or its
            round lies where the host's list never sees it.
    """
    raw = json.loads(file.read_text(encoding="utf-8"))
    lanes = lanes_of(raw, file)
    bare = [{name: value for name, value in lane.items() if name not in EXTRA} for lane in lanes]
    folder, account, checked = rounds.round_of({**raw, "lanes": bare}, file)
    if folder not in waitingfacts.council().glob(waitingfacts.ROUNDS):
        raise rounds.Refused(f"{folder} is no {waitingfacts.ROUNDS} of the council, so the hub would never see its agents")
    for lane in checked:
        ordered(folder, lane)
    return [{**kept, **reasoned(lane), "account": account, "folder": str(folder), **told_by(folder, kept)} for kept, lane in zip(({name: lane[name] for name in rounds.FIELDS} for lane in checked), lanes, strict=True)]


def ordered(folder: Path, lane: dict) -> None:
    """Raises:
        Refused: the approved text holds no order of package_norm.py, so
            nobody could tell a package of this agent from another one.
    """
    number = door.held(folder / f"{lane['topic']}.json").get("number")
    if not isinstance(number, str) or not NUMBER.fullmatch(number) or number not in lane["text"]:
        raise rounds.Refused(f"lane {lane['topic']}: its text does not hold the order {lane['topic']}.json beside it; write both with package_norm.py order")


def told_by(folder: Path, lane: dict) -> dict:
    said = cloudlanes.lane_of(folder / f"{lane['topic']}.txt")
    return {"owner": said["owner"], "goal": said["goal"]}


def matched(lane: dict, name: str, pattern: re.Pattern, trouble: str) -> str:
    """Raises:
        Refused: the value name of the lane does not fit pattern.
    """
    if not isinstance(lane[name], str) or not pattern.fullmatch(lane[name]):
        raise rounds.Refused(f"lane {lane['topic']}: {trouble}")
    return lane[name]


def reasoned(lane: dict) -> dict:
    """Returns:
        The EXTRA of a lane; a session, new or not, needs its reason.
    """
    task = matched(lane, "task", TASK, "task is no name of the register")
    session = matched(lane, "session", ADDRESS, "session is neither the address of one nor empty")
    why = matched(lane, "why", WHY, f"why gives no reason in one sentence for {'this session' if session else 'a new session'}")
    return {"task": task, "session": session, "why": why}


def log_of(task: dict) -> Path:
    return Path(task["folder"]) / "logs" / f"{task['topic']}.log"


def lined_up(before: list[dict], tasks: list[dict], now: float) -> list[dict]:
    """Returns:
        The tasks before and then the new ones, each with its place.
    """
    first = max((task["place"] for task in before), default=0) + 1
    whole = [*before, *({**task, "place": first + at, "approved": now} for at, task in enumerate(tasks))]
    rounds.told_apart(whole)
    return whole


def text_of(task: dict) -> tuple[dict, str]:
    """Returns:
        (the lane with its text, "") while the brief is the approved one and
        fits the rules of today, else ({}, what is wrong with it).
    """
    try:
        return rounds.lane_of({name: task[name] for name in rounds.FIELDS}, Path(task["folder"])), ""
    except rounds.lanerules.Unfit as error:
        return {}, f"its approved text breaks a rule that came later, so it alone does not start; repair the text and approve it again: {error}"
    except (OSError, ValueError, rounds.Refused) as error:
        return {}, f"its text is not the approved one, so it alone does not start: {error}"
