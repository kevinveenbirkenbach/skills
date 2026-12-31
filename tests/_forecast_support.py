from __future__ import annotations

import copy
import datetime
import json
import math
import random
import statistics
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "skills" / "kvb-org-queue-estimate" / "scripts"
FORECAST = SCRIPTS / "forecast.py"
sys.path.insert(0, str(SCRIPTS))

import forecast as command
from forecasting import answers
from forecasting import input as checked

START = datetime.datetime(2026, 12, 1, tzinfo=datetime.UTC)
WEEK = 7 * 24 * 60
MILLION = 1_000_000
PLACES = 4
SHAPE = {"build": (0.5, 0.3, 0.8, 60, 60), "join": (1.0, 0.7, 1.4, 10, 90), "read": (0.6, 0.4, 0.9, 5, 40), "small": (0.25, 0.15, 0.4, 30, 25)}
START_NUMBERS = {
    "name": "made-up",
    "as_of": "2026-12-20T00:00:00Z",
    "kinds": {"build": {"middle": 2, "low_quarter": 1, "high_quarter": 4, "cases": 30}, "read": {"middle": 1, "low_quarter": 0.5, "high_quarter": 3, "cases": 3}},
}
FIXED = checked.fixed_values()
NORMAL = statistics.NormalDist()
DOUBLING = (10, 20, 40, 80, 160)
GOAL = {"percent": 96, "low": 94, "high": 98}
STUDENT = math.log(2) * math.sqrt(2.5) * 2.132 * math.sqrt(1.2)


def at(minutes: float) -> str:
    """Returns:
        The time that many minutes after START, a refill of the budget.
    """
    return (START + datetime.timedelta(minutes=minutes)).isoformat()


def task(name: str, ended: float, **more: object) -> dict:
    """Args:
        name: its id.
        ended: the minute it ended.
        more: what differs from a build of an hour and a million tokens.
    """
    return {"id": name, "kind": "build", "repository": "o/r", "minutes": 60, "tokens": MILLION, "ended": at(ended), **more}


def reading(time: float, percent: float) -> dict:
    return {"time": at(time), "percent": percent, "refill": at((time // WEEK + 1) * WEEK)}


def plan(count: int) -> list[dict]:
    return [{"id": f"plan-{number}", "kind": "build", "repository": "o/r"} for number in range(count)]


def record(now: float, tasks: list[dict], **more: object) -> dict:
    """Args:
        now: the minute of the forecast.
        tasks: the finished tasks.
        more: what differs from two places without readings or a plan.
    """
    return {"now": at(now), "budget": {"label": "week one", "period_hours": 168, "other_use": True}, "places": 2, "tasks": tasks, "readings": [], "planned": [], **more}


def steady(percent: float, planned: int, **more: object) -> dict:
    """Args:
        percent: the last reading, at minute 600.
        planned: how many tasks wait.
        more: what differs from record().

    Returns:
        Ten hours, in every second one a task of 60 minutes: such an hour
        raises the budget by 3 percent, each other one by 1. So a task costs
        2 percent and the other use 1 percent per hour.
    """
    hours = [3 if hour % 2 else 1 for hour in range(10)]
    first = percent - sum(hours)
    readings = [reading(60 * hour, first + sum(hours[:hour])) for hour in range(11)]
    return record(600, [task(f"done-{hour}", 60 * hour + 60) for hour in range(1, 10, 2)], readings=readings, planned=plan(planned), **more)


def shaped(seed: int) -> tuple[list[dict], list[dict]]:
    """Args:
        seed: another one makes another list.

    Returns:
        105 finished tasks on PLACES places, of a made-up shape, each with
        its start in minutes as `begin`, and a reading per hour. Two
        million tokens are one percent; the other use is 0.45 percent in
        every third hour or so.
    """
    draw = random.Random(seed)
    kinds = [kind for kind, shape in SHAPE.items() for _ in range(shape[3])]
    draw.shuffle(kinds)
    free, tasks = [0.0] * PLACES, []
    for number, kind in enumerate(kinds):
        middle, low, high, _, minutes = SHAPE[kind]
        percent = middle * math.exp(math.log(high / low) / 1.349 * draw.gauss(0, 1))
        length = round(minutes * math.exp(0.5 * draw.gauss(0, 1)), 1)
        place = free.index(min(free))
        begin, free[place] = free[place], free[place] + length
        tasks.append({**task(f"t{number}", begin + length, minutes=length, tokens=round(percent * 2 * MILLION), kind=kind, repository=f"o/r{number % 3}"), "begin": begin})
    bursts = [0.45 if draw.random() < 1 / 3 else 0.0 for _ in range(int(max(free) // 60) + 2)]
    readings = []
    for hour in range(len(bursts) + 1):
        used = sum(one["tokens"] * max(0.0, min(1.0, (60 * hour - one["begin"]) / one["minutes"])) for one in tasks) / 2 / MILLION
        readings.append(reading(60 * hour, round(used + sum(bursts[:hour]))))
    return tasks, readings


def plain(tasks: list[dict]) -> list[dict]:
    return [{key: value for key, value in one.items() if key != "begin"} for one in tasks]


def ending(one: dict) -> float:
    return one["begin"] + one["minutes"]


def waiting(one: dict, now: float) -> dict:
    """Args:
        one: a task of shaped().
        now: the minute of the forecast.

    Returns:
        The task as the plan holds it.
    """
    entry = {key: one[key] for key in ("id", "kind", "repository")}
    return {**entry, "started": at(one["begin"])} if one["begin"] < now else entry


def midway(seed: int, now: float) -> dict:
    """Args:
        seed: as in shaped().
        now: the minute the record ends.

    Returns:
        What stood on record then: the finished tasks, the readings, and as
        the plan the tasks that still ran.
    """
    tasks, readings = shaped(seed)
    ended = [one for one in tasks if ending(one) <= now]
    running = [waiting(one, now) for one in tasks if one["begin"] < now < ending(one)]
    return record(now, plain(ended), readings=[one for one in readings if one["time"] <= at(now)], planned=running)


def halves(seed: int) -> tuple[dict, list[dict], str, int]:
    """Args:
        seed: as in shaped().

    Returns:
        The input at the end of the middle task, with everything after it as
        the plan; those later tasks; when the last of them ended, and the
        next reading's percent.
    """
    tasks, readings = shaped(seed)
    tasks.sort(key=ending)
    middle, last = ending(tasks[len(tasks) // 2]) + 1, at(ending(tasks[-1]))
    first, second = tasks[: len(tasks) // 2 + 1], sorted(tasks[len(tasks) // 2 + 1 :], key=lambda one: one["begin"])
    known = [one for one in readings if one["time"] <= at(middle)]
    found = record(middle, plain(first), readings=known, planned=[waiting(one, middle) for one in second], places=PLACES)
    return found, second, last, next(one["percent"] for one in readings if one["time"] >= last)


def run(folder: Path, found: dict, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    """Args:
        folder: where the input goes.
        found: the input.
        args: the question and its options; the file goes behind the first.
    """
    path = folder / "input.json"
    path.write_text(json.dumps(found), encoding="utf-8")
    return subprocess.run([sys.executable, str(FORECAST), args[0], str(path), *args[1:]], capture_output=True, text=True, timeout=120, check=False, env=env)


def changed(found: dict, **more: object) -> dict:
    return {**copy.deepcopy(found), **more}


def facts(found: dict) -> checked.Facts:
    return checked.facts(found, FIXED)


def one(found: dict, kind: str, repository: str) -> dict:
    return answers.one(facts(found), kind, repository, FIXED)


def build(found: dict) -> dict:
    return one(found, "build", "o/r")


def whole(found: dict) -> dict:
    return answers.whole(facts(found), FIXED)


def fitting(found: dict) -> dict:
    return answers.fitting(facts(found), FIXED)


def sides(found: dict) -> tuple:
    return found["middle"], found["low"], found["high"]


def doubling(**more: object) -> dict:
    return record(1000, [task(f"t{minutes}", 500 + minutes, minutes=minutes) for minutes in DOUBLING], **more)


def since_start(time: str) -> float:
    return checked.minutes_of(time, "time") - checked.minutes_of(at(0), "start")


def uneven(percent: float, planned: int, **more: object) -> dict:
    """Returns:
        steady() with one task of half as many tokens again, so that the
        readings do not fit any rate exactly.
    """
    found = steady(percent, planned, **more)
    found["tasks"][0]["tokens"] = 1.5 * MILLION
    return found


def refilled(found: dict, time: float) -> dict:
    """Args:
        found: an input.
        time: the minute of the refill all its readings name.
    """
    return changed(found, readings=[{**one_reading, "refill": at(time)} for one_reading in found["readings"]])


def missed(about: str, scores: list[float]) -> list[dict]:
    return [{"about": about, "case": f"c{place}", "time": at(place), "middle": 1, "low": 1, "high": 1, "actual": 1, "score": score, "held": False} for place, score in enumerate(scores)]


def learn(path: Path) -> dict:
    return command.learn(path, FIXED)
