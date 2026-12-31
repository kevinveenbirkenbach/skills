from __future__ import annotations

import math
from collections.abc import Callable
from functools import cache, partial

from .budget import rates
from .draws import Range, range_of
from .input import Facts, Gap, stamp
from .items import clicks, notes, releases, tasks
from .plan import (
    FULL,
    MINUTES,
    PERCENT,
    TASKS,
    TIME,
    TOKENS,
    Plan,
    basis,
    estimated,
    lacking,
    newest,
    read,
)
from .spread import OWN, minutes_spread, percent_spread, tokens_spread

TOLERANCE = 1e-6
MOMENT = 1e-6
PRECISION = 0.1


def one(facts: Facts, kind: str, repository: str, fixed: dict) -> dict:
    """Args:
        facts: the input.
        kind: the kind of the task.
        repository: its repository.
        fixed: the values of forecast.json.

    Returns:
        What one task takes in minutes, tokens and percent of the budget.
    """
    edge = fixed["outside"]
    spreads = {
        MINUTES: minutes_spread(facts, kind, repository, fixed),
        TOKENS: tokens_spread(facts, kind, repository, fixed),
        PERCENT: percent_spread(facts, rates(facts, fixed), kind, repository, fixed),
    }
    answer = {}
    for unit, spread in spreads.items():
        if isinstance(spread, Gap):
            answer[unit] = lacking(spread)
            continue
        sides = Range(spread.at(0.5), spread.at(edge), spread.at(1 - edge))
        time = newest(facts, [spread], unit == PERCENT and spread.source == OWN)
        answer[unit] = {**estimated(unit, sides, time, facts.now), "basis": basis(spread, kind)}
    return {"budget": facts.label, "now": stamp(facts.now), "reading": read(facts), "kind": kind, "repository": repository, **answer}


def whole(facts: Facts, fixed: dict) -> dict:
    """Returns:
        When the planned tasks end, how full the budget is then and when it
        is used up, both for the next fixed["horizon_hours"] and until the
        refill, each task, release and click by itself, and what to warn of.
    """
    plan = Plan(facts, fixed)
    no_end, no_cost, no_level = plan.no_plan or plan.no_minutes, plan.no_plan or plan.no_percents, plan.no_plan or plan.no_level
    answer = {
        **plan.head(),
        "end": lacking(no_end) if no_end else plan.time(ends(plan), plan.draws.minutes),
        "use": lacking(no_cost) if no_cost else cost(plan),
        "budget_at_end": lacking(no_level) if no_level else plan.level(plan.levels(ends(plan))),
        "used_up": lacking(plan.no_level) if plan.no_level else used_up(plan),
        "next_hours": ahead(plan, facts.now + fixed["horizon_hours"] * 60),
        "until_refill": lacking(Gap("readings", 0, 1)) if plan.draws.budget is None else ahead(plan, plan.draws.budget.next_refill(facts.now) - MOMENT),
        "tasks": tasks(plan),
        "releases": releases(plan),
        "clicks": clicks(plan),
    }
    return {**answer, "notes": notes(plan, answer["used_up"], answer["releases"])}


def ahead(plan: Plan, until: float) -> dict:
    """Returns:
        How many planned tasks are done until then and how full the budget
        is.
    """
    gap = plan.no_plan or plan.no_minutes
    return {
        "until": stamp(until),
        "done": lacking(gap) if gap else done(plan, until),
        "budget": lacking(plan.no_level) if plan.no_level else plan.level(plan.at(until)),
    }


def ends(plan: Plan) -> list[float]:
    return [max(end for _, end in runs) for runs in plan.runs]


def done(plan: Plan, until: float) -> dict:
    counts = [sum(end <= until for _, end in runs) for runs in plan.runs]
    return estimated(TASKS, range_of(counts, plan.fixed), newest(plan.facts, plan.draws.minutes, False), plan.facts.now)


def cost(plan: Plan) -> dict:
    """Returns:
        What the planned tasks use of the budget, all together.
    """
    spreads = plan.draws.percents
    time = newest(plan.facts, spreads, any(spread.source == OWN for spread in spreads))
    return estimated(PERCENT, range_of([sum(costs) for costs in zip(*plan.costs, strict=True)], plan.fixed), time, plan.facts.now)


def first(reached: Callable[[float], bool], low: float, high: float) -> float:
    """Args:
        reached: whether a time lies at or behind the one looked for.
        low: the earliest time.
        high: the latest one.

    Returns:
        The first time reached() holds, to PRECISION minutes; infinity when
        it does not at high.
    """
    if not reached(high):
        return math.inf
    if reached(low):
        return low
    while high - low > PRECISION:
        half = (low + high) / 2
        low, high = (low, half) if reached(half) else (half, high)
    return high


def crossing(levels: Callable[[float], list[float]], limit: float, plan: Plan) -> Range:
    """Args:
        levels: the level of the budget per draw at a time.
        limit: the level looked for.
        plan: the planned tasks.

    Returns:
        When the level reaches limit before the next refill: its highest
        level gives the earliest time, its lowest the latest.
    """
    now = plan.facts.now

    @cache
    def sides(time: float) -> Range:
        return range_of(levels(time), plan.fixed)

    def reached(side: str, time: float) -> bool:
        return getattr(sides(time), side) >= limit

    last = plan.draws.budget.next_refill(now) - MOMENT
    return Range(*(first(partial(reached, side), now, last) for side in ("middle", "high", "low")))


def used_up(plan: Plan) -> dict:
    """Returns:
        In how many of 100 cases the budget is used up before its next
        refill, and when.
    """
    refill = plan.draws.budget.next_refill(plan.facts.now)
    return {
        "refill": stamp(refill),
        "cases_of_100": of_100([level >= FULL - TOLERANCE for level in plan.at(refill - MOMENT)]),
        **plan.budget(TIME, crossing(plan.at, FULL - TOLERANCE, plan)),
    }


def of_100(cases: list[bool]) -> int:
    return round(100 * sum(cases) / len(cases))


def fitting(facts: Facts, fixed: dict) -> dict:
    """Returns:
        How many of the waiting tasks fit until the budget stands at the
        goal, those that work counted in any case, and when the other use
        has to stop so that all of them fit.
    """
    plan, wanted = Plan(facts, fixed), facts.goal
    answer = {**plan.head(), "goal": {"value": "given", "unit": PERCENT, "amount": wanted.percent, "low": wanted.low, "high": wanted.high}}
    gap = plan.no_plan or plan.no_level
    if gap:
        return {**answer, **dict.fromkeys(("fit", "fit_without_other", "budget_then", "other_stops"), lacking(gap))}
    going, alone = Course(plan, True), Course(plan, False)
    count, most = going.most(wanted.percent), alone.most(wanted.percent)
    starts = going.careful(count.middle, wanted.high)
    then = going.levels[starts]
    return {
        **answer,
        "fit": {**plan.budget(TASKS, count), "starts": starts, "at_low": going.most(wanted.low).middle, "at_high": going.most(wanted.high).middle},
        "fit_without_other": plan.budget(TASKS, most),
        "budget_then": {**plan.level(then), "inside_of_100": of_100([wanted.low <= level <= wanted.high for level in then]), "above_of_100": of_100([level > wanted.high for level in then])},
        "other_stops": other_stops(alone, wanted.percent),
    }


class Course:
    def __init__(self, plan: Plan, going: bool) -> None:
        """Args:
            plan: the planned tasks.
            going: whether the other use goes on until the tasks end; else it
                stops now.
        """
        self.plan, self.going = plan, going
        self.since, self.percent = plan.draws.budget.anchor(plan.facts.now)
        self.refill = plan.draws.budget.next_refill(plan.facts.now)
        self.used, self.until = plan.used(plan.draws.recent), [plan.facts.now] * plan.draws.count
        self.late = [False] * plan.draws.count
        self.levels, self.ranges = [], []
        working = sum(one.started is not None for one in plan.facts.planned)
        for number in range(working):
            self.take(number)
        self.add()
        for number in range(working, len(plan.facts.planned)):
            self.take(number)
            self.add()

    def take(self, number: int) -> None:
        """Args:
            number: the place of a task in the plan; its use and its end now
                count, and whether it starts behind the refill.
        """
        tasks = [uses[number] for uses in self.plan.uses]
        self.used = [before + task.between(self.since, self.refill) for before, task in zip(self.used, tasks, strict=True)]
        self.until = [max(before, min(task.end, self.refill)) for before, task in zip(self.until, tasks, strict=True)]
        self.late = [task.start >= self.refill for task in tasks]

    def add(self) -> None:
        levels = self.level(self.until if self.going else [self.plan.facts.now] * self.plan.draws.count)
        self.levels.append(levels)
        self.ranges.append(range_of(self.counted(levels), self.plan.fixed))

    def level(self, stops: list[float]) -> list[float]:
        """Args:
            stops: when the other use stops, per draw.
        """
        draws = self.plan.draws
        other = [draws.budget.other(course, self.since, time) for course, time in zip(draws.others, stops, strict=True)]
        return draws.widened([round(one + two, 6) for one, two in zip(self.used, other, strict=True)], [self.percent] * draws.count)

    def counted(self, levels: list[float]) -> list[float]:
        """Returns:
            The levels, above every limit in a draw whose last task starts
            behind the refill.
        """
        return [math.inf if late else level for level, late in zip(levels, self.late, strict=True)]

    def most(self, limit: float) -> Range:
        """Returns:
            The largest number of waiting tasks after which the level keeps
            to limit: in half of the cases, in all but the outer few, and in
            those few only.
        """

        def largest(side: str) -> int:
            return max((number for number, one in enumerate(self.ranges) if getattr(one, side) <= limit + TOLERANCE), default=0)

        return Range(largest("middle"), largest("high"), largest("low"))


    def careful(self, count: int, limit: float) -> int:
        """Args:
            count: how many waiting tasks may start at most.
            limit: the level that only the outer few cases may pass.

        Returns:
            count, or as many tasks fewer as it takes for that.
        """
        most = self.plan.fixed["outside"] * self.plan.draws.count
        return max((number for number in range(count + 1) if sum(level > limit for level in self.levels[number]) <= most), default=0)


def other_stops(alone: Course, limit: float) -> dict:
    """Args:
        alone: every planned task without the other use.
        limit: the goal.

    Returns:
        The last moment for the other use at which all planned tasks still
        fit below limit, or that they do not fit even without it; None as a
        time says that it need not stop before the refill.
    """
    plan = alone.plan
    if plan.draws.rates.other is None:
        return {"value": "no other use measured"}
    if alone.ranges[-1].middle > limit + TOLERANCE:
        return {"value": "not all fit"}

    def levels(time: float) -> list[float]:
        return alone.counted(alone.level([time] * plan.draws.count))

    return plan.budget(TIME, crossing(levels, limit + TOLERANCE, plan))
