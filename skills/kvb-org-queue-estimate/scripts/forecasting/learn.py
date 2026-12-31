from __future__ import annotations

import math
from dataclasses import replace
from itertools import pairwise, repeat

from .budget import follows
from .draws import Draws, Range, fewest, range_of
from .input import (
    ABOUT,
    Error,
    Facts,
    Reading,
    Task,
    in_order,
    minutes_of,
    stamp,
)
from .spread import Spread, factor, minutes_spread, tokens_spread


def scored(result: dict, given: Range, distances: tuple[float, float], slack: float, fixed: dict) -> dict:
    """Args:
        result: about (minutes, tokens or level), case (the task's id or the
            reading's time), time (when it was known) and actual.
        given: the forecast as it was given.
        distances: how far the result lies from the middle, and how far the
            range reached on that side before the errors widened it.
        slack: how far beyond the given range a result still counts as held.
        fixed: the values of forecast.json.

    Returns:
        The error to store. Its score is the first distance by the second: 1
        is a result at the edge of the range, None a range without width
        that missed.
    """
    miss, width = distances
    score = 0.0 if miss == 0 else min(miss / width, fixed["limits"]["score"]) if width > 0 else None
    numbers = {"middle": given.middle, "low": given.low, "high": given.high, "actual": result["actual"], "score": score}
    numbers = {name: None if value is None else round(value, 4) for name, value in numbers.items()}
    held = miss == 0 or numbers["low"] - slack <= numbers["actual"] <= numbers["high"] + slack
    return {**result, "time": stamp(result["time"]), "held": held, **numbers}


def of_task(facts: Facts, task: Task, errors: tuple[Error, ...], fixed: dict) -> list[dict]:
    """Args:
        facts: the input.
        task: a finished task.
        errors: the errors stored so far.
        fixed: the values of forecast.json.

    Returns:
        The errors of the forecast as it stood when the task started, one
        for its minutes and one for its tokens where there was one.
    """
    known, edge = facts.known(task.started, errors), fixed["outside"]
    found = []
    for about, actual, make in (("minutes", task.minutes, minutes_spread), ("tokens", task.tokens, tokens_spread)):
        spread = make(known, task.kind, task.repository, fixed)
        if actual is None or not isinstance(spread, Spread):
            continue
        given, plain = (Range(one.at(0.5), one.at(edge), one.at(1 - edge)) for one in (spread, replace(spread, stretch=1.0)))
        side = plain.high if actual > plain.middle else plain.low
        miss, width = abs(math.log(actual / plain.middle)), abs(math.log(side / plain.middle))
        result = {"about": about, "case": task.id, "time": task.ended, "actual": actual}
        found.append(scored(result, given, (miss if miss > 1e-9 else 0.0, width if width > 1e-9 else 0.0), 0.0, fixed))
    return found


def between(facts: Facts, before: Reading, after: Reading) -> list[Task]:
    return [task for task in facts.tasks if task.started < after.time and before.time < task.ended]


def settled(facts: Facts, before: Reading, after: Reading) -> float:
    """Returns:
        When the forecast for the reading after can be judged: once every
        task that ran until then has ended and its tokens are known.
    """
    return max([after.time, *(task.ended for task in between(facts, before, after))])


def of_reading(facts: Facts, before: Reading, after: Reading, errors: tuple[Error, ...], fixed: dict) -> list[dict]:
    """Args:
        facts: the input.
        before: a reading.
        after: the next one.
        errors: the errors stored so far.
        fixed: the values of forecast.json.

    Returns:
        The error of the level forecast at the reading before, for the time
        of the next one and the tasks that ran until then; none while one of
        them still works, across a refill, after a fall or without data.
    """
    if not follows(facts, before, after):
        return []
    ran = between(facts, before, after)
    draws = Draws(replace(facts.known(before.time, errors), planned=tuple(task.planned(before.time) for task in ran)), fixed)
    if not draws.rates.known or fewest(draws.percents):
        return []
    uses = draws.uses([[(task.started, task.ended) for task in ran]] * draws.count, [draws.costs(spread) for spread in draws.percents])
    levels = list(map(draws.budget.level, repeat(after.time), uses, draws.others))
    given, plain = range_of(draws.widened(levels, [before.percent] * draws.count), fixed), range_of(levels, fixed)
    side = plain.high if after.percent > plain.middle else plain.low
    miss = max(0.0, abs(after.percent - plain.middle) - fixed["reading_rounding"])
    result = {"about": "level", "case": stamp(after.time), "time": settled(facts, before, after), "actual": after.percent}
    return [scored(result, given, (miss, abs(side - plain.middle)), fixed["reading_rounding"], fixed)]


def due(facts: Facts) -> list[tuple]:
    """Returns:
        Every finished task and every reading with one before it as (when
        its forecast can be judged, whether it is a reading, its case, what
        it is), in order of time.
    """
    tasks = [(task.ended, False, task.id, (task,)) for task in facts.tasks]
    readings = [(settled(facts, *pair), True, stamp(pair[1].time), pair) for pair in pairwise(facts.readings)]
    return sorted([*tasks, *readings], key=lambda entry: entry[:3])


def learned(facts: Facts, fixed: dict) -> list[dict]:
    """Args:
        facts: the input.
        fixed: the values of forecast.json.

    Returns:
        The error of every finished task and every reading that has none
        yet, in order of time. Each forecast knows only what was on record
        when it was due, the errors before it included.
    """
    errors, new = facts.errors, []
    have = {(error.about, error.case) for error in errors}
    for _, read, case, what in due(facts):
        if have.issuperset((about, case) for about in (ABOUT[2:] if read else ABOUT[:2])):
            continue
        found = (of_reading if read else of_task)(facts, *what, errors, fixed)
        fresh = [entry for entry in found if (entry["about"], entry["case"]) not in have]
        new += fresh
        errors = in_order((*errors, *map(stored, fresh)))
    return new


def stored(entry: dict) -> Error:
    return Error(entry["about"], entry["case"], minutes_of(entry["time"], "time"), entry["score"], entry["held"])


def record(errors: tuple[Error, ...], fixed: dict) -> dict:
    """Returns:
        Per question the number of stored errors, how many of 100 forecasts
        held and the factor the next range gets.
    """
    found = {}
    for about in ABOUT:
        held = [error.held for error in errors if error.about == about]
        found[about] = {"errors": len(held), "held_of_100": round(100 * sum(held) / len(held)) if held else None, "factor": round(factor(errors, about, fixed), 3)}
    return found
