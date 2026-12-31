from __future__ import annotations

import heapq
import math
import random
from dataclasses import dataclass

from .budget import Budget, Course, Rates, Use, rates
from .input import Facts, Gap, Planned, Task
from .spread import (
    NORMAL,
    OWN,
    Spread,
    factor,
    minutes_spread,
    percent_spread,
    reach,
)


@dataclass(frozen=True)
class Range:
    middle: float
    low: float
    high: float


def range_of(found: list[float], fixed: dict) -> Range:
    """Returns:
        The middle draw and the two that leave fixed["outside"] of the draws
        beyond each side.
    """
    ordered = sorted(found)
    edge = int(fixed["outside"] * len(ordered))
    return Range(ordered[len(ordered) // 2], ordered[edge], ordered[-1 - edge])


def fewest(found: list[object]) -> Gap | None:
    """Returns:
        The gap with the fewest cases among found, None when it holds none.
    """
    return min((one for one in found if isinstance(one, Gap)), key=lambda gap: gap.cases, default=None)


class Draws:
    def __init__(self, facts: Facts, fixed: dict) -> None:
        self.facts, self.fixed = facts, fixed
        self.count = fixed["draws"]
        self.random = random.Random(fixed["seed"])
        self.normal = [NORMAL.inv_cdf((place + 0.5) / self.count) for place in range(self.count)]
        self.shared: dict[tuple[str, str, str], list[float]] = {}
        self.rates: Rates = rates(facts, fixed)
        self.budget = Budget(facts.readings[-1], facts.period) if facts.readings else None
        self.level_factor = factor(facts.errors, "level", fixed)
        self.percents = [percent_spread(facts, self.rates, one.kind, one.repository, fixed) for one in facts.planned]
        self.minutes = [minutes_spread(facts, one.kind, one.repository, fixed) for one in facts.planned]
        self.token_scale, self.others = self.scales()
        self.recent = self.finished()

    def sure(self) -> bool:
        """Returns:
            Whether the other use and the percent of every task are known.
        """
        return self.rates.known and all(isinstance(spread, Spread) for spread in self.percents)

    def widened(self, levels: list[float], floors: list[float]) -> list[float]:
        """Args:
            levels: the level of the budget per draw.
            floors: per draw the level it cannot fall below.

        Returns:
            The levels, each as much farther from their middle as the errors
            of the past ask for.
        """
        middle = range_of(levels, self.fixed).middle
        return [max(floor, middle + self.level_factor * (level - middle)) for level, floor in zip(levels, floors, strict=True)]

    def scores(self) -> list[float]:
        """Returns:
            One standard score per draw, evenly spread and in random order.
        """
        return sorted(self.normal, key=lambda _: self.random.random())

    def scales(self) -> tuple[list[float], list[Course | None]]:
        """Returns:
            Per draw what the percent of a token is multiplied by, and the
            other use from a random minute of its record on.
        """
        fit, other = self.rates.fit, self.rates.other
        first, second, places = self.scores(), self.scores(), self.scores()
        if fit is None:
            return [1.0] * self.count, [None] * self.count
        wide = reach(fit.free + 1, self.fixed) / reach(self.fixed["sample_from"], self.fixed)
        tokens = [1.0] * self.count
        if fit.per_token:
            tokens = [max(0.0, 1 + wide * fit.token_error / fit.per_token * score) for score in first]
        if other is None:
            return tokens, [None] * self.count
        apart = math.sqrt(1 - fit.tied**2)
        minutes = [max(0.0, 1 + wide * fit.minute_error / fit.per_minute * (fit.tied * one + apart * two)) for one, two in zip(first, second, strict=True)]
        return tokens, [Course(other, NORMAL.cdf(place) * other.ends[-1], scale) for place, scale in zip(places, minutes, strict=True)]

    def values(self, what: str, spread: Spread, least: float) -> list[float]:
        """Args:
            what: minutes or percent.
            spread: what one task may take.
            least: only cases above this value count, for a task that has
                run that long.
        """
        common = self.shared.setdefault((what, spread.step, spread.source), self.scores())
        same = 1 / (spread.cases + 1)
        mixed = [math.sqrt(same) * one + math.sqrt(1 - same) * two for one, two in zip(common, self.scores(), strict=True)]
        below = spread.share(least) if least > 0 else 0.0
        found = [0.0] * self.count
        for rank, draw in enumerate(sorted(range(self.count), key=mixed.__getitem__)):
            found[draw] = spread.at(below + (rank + 0.5) / self.count * (1 - below))
        return found

    def costs(self, spread: Spread) -> list[float]:
        """Returns:
            Per draw the percent of one task.
        """
        found = self.values("percent", spread, 0.0)
        return [cost * scale for cost, scale in zip(found, self.token_scale, strict=True)] if spread.source == OWN else found

    def cost_of(self, task: Task) -> list[float] | Gap:
        """Returns:
            Per draw the percent a finished task cost, by its tokens or else
            by its kind; what is missing when neither says it.
        """
        if task.tokens is not None and self.rates.per_token is not None:
            return [task.tokens * self.rates.per_token * scale for scale in self.token_scale]
        spread = percent_spread(self.facts, self.rates, task.kind, task.repository, self.fixed)
        return self.costs(spread) if isinstance(spread, Spread) else spread

    def finished(self) -> list[list[Use]] | Gap:
        """Returns:
            Per draw the use of the tasks that ended after the last reading;
            what is missing when nothing says what one of them cost.
        """
        late = [task for task in self.facts.tasks if self.budget and task.ended > self.budget.reading.time]
        costs = [self.cost_of(task) for task in late]
        return fewest(costs) or [[Use(task.started, task.ended, cost[draw], self.rates.shape) for task, cost in zip(late, costs, strict=True)] for draw in range(self.count)]

    def runs(self) -> list[list[tuple[float, float]]]:
        """Returns:
            Per draw the start and end of each planned task, in their order.
        """
        now = self.facts.now
        columns = [self.values("minutes", spread, now - one.started if one.started is not None else 0.0) for one, spread in zip(self.facts.planned, self.minutes, strict=True)]
        return [placed(self.facts.planned, [column[draw] for column in columns], now, self.facts.places) for draw in range(self.count)]

    def uses(self, runs: list[list[tuple[float, float]]], columns: list[list[float]]) -> list[list[Use]]:
        """Args:
            runs: per draw the start and end of each planned task.
            columns: per planned task the costs() of its spread.
        """
        return [[Use(*run, column[draw], self.rates.shape) for run, column in zip(runs[draw], columns, strict=True)] for draw in range(self.count)]


def placed(plan: tuple[Planned, ...], minutes: list[float], now: float, places: int) -> list[tuple[float, float]]:
    """Args:
        plan: the planned tasks; those with a start work already.
        minutes: how long each one takes.
        now: the time the first waiting task may start.
        places: how many work at the same time.

    Returns:
        Start and end of each task: a waiting one takes the first place that
        gets free, in the order of the plan.
    """
    found = [None if one.started is None else (one.started, max(now, one.started + length)) for one, length in zip(plan, minutes, strict=True)]
    free = [run[1] for run in found if run is not None]
    free += [now] * (places - len(free))
    heapq.heapify(free)
    while len(free) > places:
        heapq.heappop(free)
    for place, length in enumerate(minutes):
        if found[place] is None:
            start = heapq.heappop(free)
            found[place] = (start, start + length)
            heapq.heappush(free, start + length)
    return found
