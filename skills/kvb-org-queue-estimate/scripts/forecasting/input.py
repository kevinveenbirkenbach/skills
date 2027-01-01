from __future__ import annotations

import datetime
import json
import math
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from operator import attrgetter
from pathlib import Path

VALUES = Path(__file__).resolve().parents[2] / "forecast.json"
LONGEST = 100
FAR = 1e301
KIND = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*(?:\.[a-z0-9]+(?:-[a-z0-9]+)*)*")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/#:-]*")
LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]*")
ALL = "all"
LAST = datetime.datetime(9999, 12, 31, 23, 59, tzinfo=datetime.UTC).timestamp() / 60
ABOUT = ("minutes", "tokens", "level")


class Refused(ValueError):
    pass


@dataclass(frozen=True)
class Gap:
    """Args:
        of: what there is too little of.
        cases: how many there are.
        needed: how many it takes.
    """

    of: str
    cases: int
    needed: int


@dataclass(frozen=True)
class Task:
    id: str
    kind: str
    repository: str
    minutes: float
    tokens: float | None
    ended: float
    model: str | None

    @property
    def started(self) -> float:
        return self.ended - self.minutes

    def planned(self, at: float) -> Planned:
        """Returns:
            The task as the plan held it at that time.
        """
        return Planned(self.id, self.kind, self.repository, self.started if self.started < at else None, None, False)


@dataclass(frozen=True)
class Quarters:
    middle: float
    low_quarter: float
    high_quarter: float
    cases: int


@dataclass(frozen=True)
class Start:
    """Args:
        name: what the answers call these numbers.
        as_of: when they were measured; no forecast before counts them.
        kinds: per kind the percent of the budget one task took.
    """

    name: str
    as_of: float
    kinds: dict[str, Quarters]


@dataclass(frozen=True)
class Reading:
    time: float
    percent: float
    refill: float


@dataclass(frozen=True)
class Planned:
    """Args:
        id: its id.
        kind: its kind.
        repository: its repository.
        started: when it began, None while it waits.
        release: the release that waits for it.
        click: whether its result waits for a click of the owner.
    """

    id: str
    kind: str
    repository: str
    started: float | None
    release: str | None
    click: bool


@dataclass(frozen=True)
class Release:
    """Args:
        id: its name.
        ready: when its last task had ended.
        released: when it came out, None while it waits.
    """

    id: str
    ready: float
    released: float | None


@dataclass(frozen=True)
class Promise:
    """Args:
        id: the release.
        low: the early end of the range on record.
        high: its late end.
        given: when it was forecast.
    """

    id: str
    low: float
    high: float
    given: float


@dataclass(frozen=True)
class Click:
    """Args:
        id: the work that waits only for a click of the owner.
        since: since when.
    """

    id: str
    since: float


@dataclass(frozen=True)
class Goal:
    percent: float
    low: float
    high: float


@dataclass(frozen=True)
class Error:
    about: str
    case: str
    time: float
    score: float | None
    held: bool


@dataclass(frozen=True)
class Facts:
    now: float
    label: str
    period: float
    other_use: bool
    start: Start | None
    model: str | None
    places: int
    tasks: tuple[Task, ...]
    readings: tuple[Reading, ...]
    planned: tuple[Planned, ...]
    goal: Goal | None
    errors: tuple[Error, ...]
    releases: tuple[Release, ...]
    promised: tuple[Promise, ...]
    clicks: tuple[Click, ...]

    def working(self, at: float) -> tuple[Planned, ...]:
        """Returns:
            The tasks that worked at that time, finished since or not.
        """
        ended = [task.planned(at) for task in self.tasks if task.started < at < task.ended]
        return (*ended, *(one for one in self.planned if one.started is not None and one.started < at))

    def known(self, at: float, errors: tuple[Error, ...]) -> Facts:
        """Args:
            at: a time in minutes.
            errors: the errors stored so far.

        Returns:
            What stood on record at that time: of the plan only the tasks
            that worked then, no goal.
        """
        return replace(
            self,
            now=at,
            tasks=tuple(task for task in self.tasks if task.ended <= at),
            readings=tuple(reading for reading in self.readings if reading.time <= at),
            planned=self.working(at),
            goal=None,
            errors=tuple(error for error in errors if error.time <= at),
        )


def fixed_values() -> dict:
    return json.loads(VALUES.read_text(encoding="utf-8"))


def minutes_of(text: object, where: str) -> float:
    """Returns:
        The ISO 8601 time in minutes since 1970, cut to the second as the
        answers show it.

    Raises:
        Refused: it is no time, or names no offset from UTC.
    """
    try:
        found = datetime.datetime.fromisoformat(text)
    except (TypeError, ValueError):
        raise Refused(f"{where} is no ISO 8601 time") from None
    if found.tzinfo is None:
        raise Refused(f"{where} names no offset from UTC")
    return math.floor(found.timestamp()) / 60


def stamp(minutes: float) -> str:
    """Returns:
        The time in UTC; what lies outside 1970 to 9999 takes the nearer end.
    """
    return datetime.datetime.fromtimestamp(round(min(LAST, max(0.0, minutes)) * 60), datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def row(found: object, where: str, needed: tuple[str, ...], optional: tuple[str, ...]) -> dict:
    """Returns:
        The fields of found, without the optional ones that are null.
    """
    if not isinstance(found, dict):
        raise Refused(f"{where} is no object")
    missing = [name for name in needed if name not in found]
    if missing:
        raise Refused(f"{where} lacks {missing[0]}")
    if set(found) - set(needed) - set(optional):
        raise Refused(f"{where} holds a field the forecast does not know; it knows {', '.join((*needed, *optional))}")
    return {name: value for name, value in found.items() if name in needed or value is not None}


def rows(found: object, where: str) -> list[tuple[str, object]]:
    if not isinstance(found, list):
        raise Refused(f"{where} is no list")
    return [(f"{where}[{place}]", one) for place, one in enumerate(found)]


def number(found: object, where: str, least: float, most: float) -> float:
    if isinstance(found, bool) or not isinstance(found, int | float) or not least <= found <= most:
        raise Refused(f"{where} is no number from {least:g} to {most:g}")
    return float(found)


def above_zero(found: object, where: str, most: float) -> float:
    if number(found, where, 0, most) == 0:
        raise Refused(f"{where} is 0")
    return float(found)


def word(found: object, where: str, form: re.Pattern) -> str:
    if not isinstance(found, str) or len(found) > LONGEST or not form.fullmatch(found):
        raise Refused(f"{where} does not fit {form.pattern} in {LONGEST} characters; an address, an account or a login never stands here")
    return found


def kind_of(found: object, where: str) -> str:
    if word(found, where, KIND).split(".")[0] == ALL:
        raise Refused(f"{where} starts with {ALL}, the name of all kinds together")
    return found


def past(found: object, where: str, now: float) -> float:
    time = minutes_of(found, where)
    if time > now:
        raise Refused(f"{where} lies after now")
    return time


def task(found: object, where: str, now: float, limits: dict) -> Task:
    one = row(found, where, ("id", "kind", "repository", "minutes", "tokens", "ended"), ("model",))
    return Task(
        word(one["id"], f"{where}.id", NAME),
        kind_of(one["kind"], f"{where}.kind"),
        word(one["repository"], f"{where}.repository", NAME),
        above_zero(one["minutes"], f"{where}.minutes", limits["minutes"]),
        None if one["tokens"] is None else above_zero(one["tokens"], f"{where}.tokens", limits["tokens"]),
        past(one["ended"], f"{where}.ended", now),
        word(one["model"], f"{where}.model", NAME) if "model" in one else None,
    )


def reading(found: object, where: str, now: float, longest: float) -> Reading:
    """Args:
        found: the entry.
        where: its place in the input.
        now: the time of the forecast.
        longest: how many minutes after a reading its refill may lie.
    """
    one = row(found, where, ("time", "percent", "refill"), ())
    time, refill = past(one["time"], f"{where}.time", now), minutes_of(one["refill"], f"{where}.refill")
    if not time < refill <= time + longest:
        raise Refused(f"{where}.refill does not lie within one period after the reading")
    return Reading(time, number(one["percent"], f"{where}.percent", 0, 100), refill)


def planned(found: object, where: str, now: float) -> Planned:
    one = row(found, where, ("id", "kind", "repository"), ("started", "release", "click"))
    if not isinstance(one.get("click", False), bool):
        raise Refused(f"{where}.click is neither true nor false")
    return Planned(
        word(one["id"], f"{where}.id", NAME),
        kind_of(one["kind"], f"{where}.kind"),
        word(one["repository"], f"{where}.repository", NAME),
        past(one["started"], f"{where}.started", now) if "started" in one else None,
        word(one["release"], f"{where}.release", NAME) if "release" in one else None,
        one.get("click", False),
    )


def release(found: object, where: str, now: float) -> Release:
    one = row(found, where, ("id", "ready"), ("released",))
    ready = past(one["ready"], f"{where}.ready", now)
    released = past(one["released"], f"{where}.released", now) if "released" in one else None
    if released is not None and released <= ready:
        raise Refused(f"{where}.released does not lie after its ready")
    return Release(word(one["id"], f"{where}.id", NAME), ready, released)


def promise(found: object, where: str, now: float) -> Promise:
    one = row(found, where, ("id", "low", "high", "given"), ())
    low, high = minutes_of(one["low"], f"{where}.low"), minutes_of(one["high"], f"{where}.high")
    if low > high:
        raise Refused(f"{where}.low lies after its high")
    return Promise(word(one["id"], f"{where}.id", NAME), low, high, past(one["given"], f"{where}.given", now))


def click(found: object, where: str, now: float) -> Click:
    one = row(found, where, ("id", "since"), ())
    return Click(word(one["id"], f"{where}.id", NAME), past(one["since"], f"{where}.since", now))


def goal(found: object) -> Goal:
    one = row(found, "goal", ("percent", "low", "high"), ())
    wanted = Goal(*(number(one[name], f"goal.{name}", 0, 100) for name in ("percent", "low", "high")))
    if not wanted.low <= wanted.percent <= wanted.high:
        raise Refused("goal.percent does not lie between goal.low and goal.high")
    return wanted


def error(found: object, where: str, limits: dict) -> Error:
    one = row(found, where, ("about", "case", "time", "middle", "low", "high", "actual", "score", "held"), ())
    if one["about"] not in ABOUT:
        raise Refused(f"{where}.about is none of {', '.join(ABOUT)}")
    for name in ("middle", "low", "high", "actual"):
        number(one[name], f"{where}.{name}", 0, FAR)
    score = None if one["score"] is None else number(one["score"], f"{where}.score", 0, limits["score"])
    if not isinstance(one["held"], bool):
        raise Refused(f"{where}.held is neither true nor false")
    return Error(one["about"], word(one["case"], f"{where}.case", NAME), minutes_of(one["time"], f"{where}.time"), score, one["held"])


DATED = {"releases": release, "promised": promise, "clicks": click}


def in_order(errors: Iterable[Error]) -> tuple[Error, ...]:
    return tuple(sorted(errors, key=attrgetter("time", "about", "case")))


def once(names: list, where: str) -> None:
    if len(set(names)) < len(names):
        raise Refused(f"{where} holds one entry twice")


def quarters(found: object, where: str, limits: dict) -> Quarters:
    one = row(found, where, ("middle", "low_quarter", "high_quarter", "cases"), ())
    middle, low, high = (above_zero(one[name], f"{where}.{name}", 100) for name in ("middle", "low_quarter", "high_quarter"))
    if not low <= middle <= high:
        raise Refused(f"{where}.middle does not lie between its quarters")
    return Quarters(middle, low, high, whole_number(one["cases"], f"{where}.cases", limits["start_cases"]))


def start(found: object, limits: dict) -> Start:
    one = row(found, "budget.start", ("name", "as_of", "kinds"), ())
    if not isinstance(one["kinds"], dict) or not one["kinds"]:
        raise Refused("budget.start.kinds names no kind")
    kinds = {kind_of(kind, "a kind of budget.start.kinds"): quarters(shape, f"budget.start.kinds.{kind}", limits) for kind, shape in one["kinds"].items()}
    return Start(word(one["name"], "budget.start.name", NAME), minutes_of(one["as_of"], "budget.start.as_of"), kinds)


def account(found: object, fixed: dict) -> dict:
    """Returns:
        The label, period in minutes, other_use and start of the budget.
    """
    one = row(found, "budget", ("label", "period_hours", "other_use"), ("start",))
    if not isinstance(one["other_use"], bool):
        raise Refused("budget.other_use is neither true nor false")
    return {
        "label": word(one["label"], "budget.label", LABEL),
        "period": above_zero(one["period_hours"], "budget.period_hours", fixed["limits"]["period_hours"]) * 60,
        "other_use": one["other_use"],
        "start": start(one["start"], fixed["limits"]) if "start" in one else None,
    }


def whole_number(found: object, where: str, most: int) -> int:
    if number(found, where, 1, most) != int(found):
        raise Refused(f"{where} is no whole number")
    return int(found)


def plan(found: list[Planned], limits: dict) -> tuple[Planned, ...]:
    """Returns:
        The planned tasks, those that work already before the waiting ones.
    """
    if len(found) > limits["planned"]:
        raise Refused(f"planned holds more than {limits['planned']} tasks")
    return tuple(sorted(found, key=lambda one: one.started is None))


def unique(checked: Facts) -> None:
    """Raises:
        Refused: a list holds one entry twice; two readings within one
            second count as one.
    """
    once([one.id for one in (*checked.tasks, *checked.planned)], "tasks and planned")
    once([stamp(one.time) for one in checked.readings], "readings")
    once([(one.about, one.case) for one in checked.errors], "errors")
    for name in DATED:
        once([one.id for one in getattr(checked, name)], name)


def facts(found: object, fixed: dict) -> Facts:
    """Args:
        found: the parsed input.
        fixed: the values of forecast.json.

    Returns:
        The input, checked, its tasks, readings and errors in order of time.

    Raises:
        Refused: a field is missing, unknown or breaks its rule.
    """
    whole = row(found, "the input", ("now", "budget", "places", "tasks", "readings", "planned"), ("goal", "errors", "model", *DATED))
    now, budget, limits = minutes_of(whole["now"], "now"), account(whole["budget"], fixed), fixed["limits"]

    def each(name: str, make: Callable, *more: object) -> list:
        return [make(one, where, *more) for where, one in rows(whole.get(name, []), name)]

    checked = Facts(
        now=now,
        **budget,
        model=word(whole["model"], "model", NAME) if "model" in whole else None,
        places=whole_number(whole["places"], "places", limits["places"]),
        tasks=tuple(sorted(each("tasks", task, now, limits), key=attrgetter("ended", "id"))),
        readings=tuple(sorted(each("readings", reading, now, budget["period"] + limits["refill_late"]), key=attrgetter("time"))),
        planned=plan(each("planned", planned, now), limits),
        goal=goal(whole["goal"]) if "goal" in whole else None,
        errors=in_order(each("errors", error, limits)),
        **{name: tuple(sorted(each(name, make, now), key=attrgetter("id"))) for name, make in DATED.items()},
    )
    unique(checked)
    return checked
