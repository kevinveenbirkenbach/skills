from __future__ import annotations

import math
from dataclasses import replace

from .budget import Use
from .draws import Draws, Range, fewest, range_of
from .input import Facts, Gap, stamp
from .spread import Spread

FULL = 100.0
MINUTES, PERCENT, TOKENS, TASKS, TIME = "minutes", "percent", "tokens", "tasks", "time"
DIGITS = {MINUTES: 1, PERCENT: 2, TOKENS: 0, TASKS: 0}


def shown(unit: str, found: float) -> float | int | str | None:
    """Returns:
        The number as an answer prints it; a time that lies behind the next
        refill is None.
    """
    if unit == TIME:
        return None if found == math.inf else stamp(round(found))
    return round(found, DIGITS[unit]) if DIGITS[unit] else round(found)


def aged(newest: float, now: float) -> dict:
    return {"as_of": stamp(newest), "age_minutes": round(now - newest)}


def estimated(unit: str, found: Range, newest: float, now: float) -> dict:
    return {"value": "estimated", "unit": unit, **{side: shown(unit, getattr(found, side)) for side in ("middle", "low", "high")}, **aged(newest, now)}


def measured(unit: str, amount: float | str, time: float, now: float) -> dict:
    return {"value": "measured", "unit": unit, "amount": amount, **aged(time, now)}


def lacking(gap: Gap) -> dict:
    return {"value": "not enough data", "of": gap.of, "cases": gap.cases, "needed": gap.needed}


def read(facts: Facts) -> dict:
    """Returns:
        The last reading of the budget, the one measured number.
    """
    if not facts.readings:
        return lacking(Gap("readings", 0, 1))
    last = facts.readings[-1]
    return {**measured(PERCENT, shown(PERCENT, last.percent), last.time, facts.now), "refill": stamp(last.refill)}


def basis(spread: Spread | Gap, asked: str) -> dict:
    """Returns:
        Which cases a number comes from, the finished tasks by name with the
        newest last, and which narrower kinds had too few.
    """
    if isinstance(spread, Gap):
        return {"asked": asked, **lacking(spread)}
    few = [{"step": step, "cases": cases} for step, cases in spread.skipped]
    return {"asked": asked, "step": spread.step, "source": spread.source, "cases": spread.cases, "newest": stamp(spread.newest), "tasks": list(spread.names), "too_few": few}


def newest(facts: Facts, spreads: list[Spread], reading: bool) -> float:
    """Args:
        facts: the input.
        spreads: the spreads a number rests on.
        reading: whether it rests on the last reading too.

    Returns:
        The time of the last entry of the source whose last entry is the
        oldest: a number is as old as that one.
    """
    return min([spread.newest for spread in spreads] + ([facts.readings[-1].time] if reading else []))


class Plan:
    def __init__(self, facts: Facts, fixed: dict) -> None:
        self.facts, self.fixed = facts, fixed
        self.draws = Draws(facts, fixed)
        self.no_plan = None if facts.planned else Gap("planned tasks", 0, 1)
        self.no_minutes, self.no_percents = fewest(self.draws.minutes), fewest(self.draws.percents)
        self.runs = None if self.no_minutes else self.draws.runs()
        self.costs = [self.draws.costs(spread) if isinstance(spread, Spread) else spread for spread in self.draws.percents]
        self.no_level = self.missing()
        self.uses = None if self.no_level else self.draws.uses(self.runs, self.costs)

    def missing(self) -> Gap | None:
        """Returns:
            Why nothing can be said about the level of the budget, None when
            it can.
        """
        draws = self.draws
        if draws.budget is None:
            return Gap("readings", 0, 1)
        if not draws.rates.known:
            return draws.rates.gap(self.fixed["cases_needed"])
        return self.no_minutes or self.no_percents or fewest([draws.recent])

    def together(self, draw: int) -> list[Use]:
        return self.draws.recent[draw] + self.uses[draw]

    def used(self, uses: list[list[Use]]) -> list[float]:
        """Args:
            uses: the tasks per draw.

        Returns:
            The level per draw they lead to until the next refill, without
            the other use.
        """
        budget = self.draws.budget
        (since, percent), refill = budget.anchor(self.facts.now), budget.next_refill(self.facts.now)
        return [percent + sum(use.between(since, refill) for use in tasks) for tasks in uses]

    def levels(self, times: list[float]) -> list[float]:
        """Args:
            times: the time the level counts for, per draw.
        """
        draws, budget = self.draws, self.draws.budget
        found = [budget.level(time, self.together(draw), draws.others[draw]) for draw, time in enumerate(times)]
        return draws.widened(found, [budget.anchor(time)[1] for time in times])

    def at(self, time: float) -> list[float]:
        return self.levels([time] * self.draws.count)

    def time(self, times: list[float], spreads: list[Spread]) -> dict:
        """Args:
            times: the time per draw.
            spreads: what it rests on.
        """
        return estimated(TIME, range_of(times, self.fixed), newest(self.facts, spreads, False), self.facts.now)

    def budget(self, unit: str, found: Range) -> dict:
        """Args:
            unit: what the number counts.
            found: a middle and range that rest on the budget too.
        """
        return estimated(unit, found, newest(self.facts, [*self.draws.minutes, *self.draws.percents], True), self.facts.now)

    def level(self, levels: list[float]) -> dict:
        """Args:
            levels: the level per draw; none shows above FULL.
        """
        return self.budget(PERCENT, range_of([min(FULL, level) for level in levels], self.fixed))

    def head(self) -> dict:
        """Returns:
            What both questions about the plan share. The level now counts
            the tasks that work, not those that wait.
        """
        facts, kinds = self.facts, {}
        for one, minutes, percent in zip(facts.planned, self.draws.minutes, self.draws.percents, strict=True):
            kinds[one.kind, one.repository] = {"repository": one.repository, "minutes": basis(minutes, one.kind), "percent": basis(percent, one.kind)}
        working = Plan(replace(facts, planned=tuple(one for one in facts.planned if one.started is not None)), self.fixed)
        return {
            "budget": facts.label, "now": stamp(facts.now), "reading": read(facts),
            "budget_now": lacking(working.no_level) if working.no_level else working.level(working.at(facts.now)),
            "planned": len(facts.planned), "working": len(working.facts.planned), "places": facts.places, "course": self.course(), "basis": [kinds[key] for key in sorted(kinds)],
        }

    def course(self) -> dict:
        """Returns:
            What the readings say about the course of the use: a task spends
            start_share of its use in its first start_minutes, the rest
            evenly over its run.
        """
        found, needed = self.draws.rates, self.fixed["cases_needed"]
        if min(found.stretches, found.working) < needed:
            start = lacking(found.gap(needed))
        else:
            start = {"value": "estimated", "unit": "share", "amount": round(found.shape.share, 2), **aged(self.facts.readings[-1].time, self.facts.now)}
        return {"stretches": found.stretches, "start_minutes": found.shape.minutes, "start_share": start}
