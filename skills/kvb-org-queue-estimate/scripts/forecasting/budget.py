from __future__ import annotations

import math
import operator
from bisect import bisect_left
from dataclasses import dataclass, replace
from itertools import accumulate, pairwise

from .input import Facts, Gap, Reading, Task


@dataclass(frozen=True)
class Shape:
    """Args:
        minutes: how long the start of a task lasts.
        share: which part of its use a task spends there; the rest spreads
            evenly over its whole run.
    """

    minutes: float
    share: float


@dataclass(frozen=True)
class Use:
    start: float
    end: float
    percent: float
    shape: Shape

    def within(self, length: float, low: float, high: float) -> float:
        """Returns:
            The share of the first length minutes that lies from low to high.
        """
        return max(0.0, min(self.start + length, high) - max(self.start, low)) / length

    def between(self, low: float, high: float) -> float:
        """Returns:
            The percent used from low to high; a run without length uses all
            of it at its end.
        """
        if low <= self.start and low < self.end <= high:
            return self.percent
        if self.end <= low or high <= self.start:
            return 0.0
        length, share = self.end - self.start, self.shape.share
        return self.percent * ((1 - share) * self.within(length, low, high) + share * self.within(min(length, self.shape.minutes), low, high))


@dataclass(frozen=True)
class Stretch:
    """Args:
        minutes: its length.
        rise: the percent the budget rose by.
        tokens: what its tasks used.
        early: what they would have used if every task spent all of it at
            its start.
    """

    minutes: float
    rise: float
    tokens: float
    early: float


@dataclass(frozen=True)
class Other:
    """Args:
        ends: the minutes since the first stretch at the end of each one.
        used: the percent used until then.
    """

    ends: tuple[float, ...]
    used: tuple[float, ...]

    def upto(self, minutes: float) -> float:
        """Returns:
            The percent used in the first minutes, the record played again
            from its start whenever it ends.
        """
        rounds, rest = divmod(minutes, self.ends[-1])
        place = min(bisect_left(self.ends, rest), len(self.ends) - 1)
        before, sofar = (self.ends[place - 1], self.used[place - 1]) if place else (0.0, 0.0)
        return rounds * self.used[-1] + sofar + (self.used[place] - sofar) * (rest - before) / (self.ends[place] - before)


@dataclass(frozen=True)
class Course:
    """Args:
        record: the measured other use.
        offset: the minute of the record that stands for the last reading.
        scale: what the draw multiplies it by.
    """

    record: Other
    offset: float
    scale: float

    def between(self, low: float, high: float) -> float:
        """Args:
            low: minutes after the last reading.
            high: the same.
        """
        return self.scale * (self.record.upto(self.offset + high) - self.record.upto(self.offset + low))


@dataclass(frozen=True)
class Fit:
    """Args:
        per_token: percent per token.
        per_minute: percent of other use per minute.
        token_error: the standard error of per_token.
        minute_error: the standard error of per_minute.
        tied: the correlation of both errors.
        free: the stretches less the fitted rates.
    """

    per_token: float
    per_minute: float
    token_error: float
    minute_error: float
    tied: float
    free: int


@dataclass(frozen=True)
class Rates:
    """Args:
        fit: the two rates, None when they are not known.
        other: the other use, None when there is none or it is not known.
        stretches: the number of stretches behind both.
        working: how many of them hold a task.
        shape: how a task spreads its use over its run.
        known: whether the other use is known, none at all included.
    """

    fit: Fit | None
    other: Other | None
    stretches: int
    working: int
    shape: Shape
    known: bool

    @property
    def per_token(self) -> float | None:
        return self.fit.per_token or None if self.fit else None

    def gap(self, needed: int) -> Gap:
        """Returns:
            Why the percent of a token is not known.
        """
        if self.stretches < needed:
            return Gap("stretches between readings", self.stretches, needed)
        if self.working < needed:
            return Gap("stretches that hold a task", self.working, needed)
        return Gap("stretches that rise with their tasks", 0, needed)


def run_of(task: Task, shape: Shape) -> Use:
    return Use(task.started, task.ended, 0.0 if task.tokens is None else task.tokens, shape)


def unknown_runs(facts: Facts) -> list[tuple[float, float]]:
    """Returns:
        The runs whose tokens nobody knows: tasks without a count and the
        planned ones that work already.
    """
    return [(task.started, task.ended) for task in facts.tasks if task.tokens is None] + [(plan.started, facts.now) for plan in facts.planned if plan.started is not None]


def follows(facts: Facts, before: Reading, after: Reading) -> bool:
    """Returns:
        Whether the two readings say something about the time between them:
        no refill until the second one, no fall, and no run of unknown
        tokens inside.
    """
    if after.time >= before.refill or after.percent < before.percent:
        return False
    return not any(start < after.time and before.time < end for start, end in unknown_runs(facts))


def stretches(facts: Facts, start: float) -> list[Stretch]:
    """Args:
        facts: the input.
        start: how many minutes the start of a task lasts.

    Returns:
        Every pair of neighbouring readings that follows(), its tokens as if
        a task used them evenly.
    """
    evenly, early = ([run_of(task, Shape(start, share)) for task in facts.tasks] for share in (0.0, 1.0))
    return [
        Stretch(after.time - before.time, after.percent - before.percent, *(sum(run.between(before.time, after.time) for run in runs) for runs in (evenly, early)))
        for before, after in pairwise(facts.readings)
        if follows(facts, before, after)
    ]


def start_share(found: list[Stretch], other_use: bool, sure: float) -> float:
    """Args:
        found: the stretches.
        other_use: whether something beside the tasks uses the budget.
        sure: how many standard errors the use at the start has to reach.

    Returns:
        Which part of its tokens a task uses at its start: the one that
        comes closest to the rises (least squares), 0 when the stretches
        cannot tell it from an even use.
    """
    minutes = product(found, "minutes", "minutes")

    def left(name: str) -> list[float]:
        rate = product(found, name, "minutes") / minutes if other_use else 0.0
        return [getattr(one, name) - rate * one.minutes for one in found]

    parts = solved(left("early"), left("tokens"), left("rise"), len(found) - other_use)
    if parts is None or parts.one <= sure * parts.one_error or parts.one + parts.two <= 0:
        return 0.0
    return min(1.0, parts.one / (parts.one + parts.two))


def dot(one: list[float], two: list[float]) -> float:
    return sum(map(operator.mul, one, two))


@dataclass(frozen=True)
class Pair:
    """Args:
        one: the factor of the first list.
        two: the factor of the second.
        one_error: the standard error of one.
        two_error: the standard error of two.
        tied: the correlation of both errors.
    """

    one: float
    two: float
    one_error: float
    two_error: float
    tied: float


def solved(one: list[float], two: list[float], rise: list[float], free: int) -> Pair | None:
    """Args:
        one: a value per stretch.
        two: another one.
        rise: what both together should come to.
        free: how many stretches are left for the two factors.

    Returns:
        The factors that come closest to rise (least squares), None when
        nobody can tell the two apart.
    """
    ones, twos, mixed = dot(one, one), dot(two, two), dot(one, two)
    apart = ones * twos - mixed**2
    if apart <= 1e-9 * ones * twos:
        return None
    by_one, by_two = dot(one, rise), dot(two, rise)
    first, second = (by_one * twos - by_two * mixed) / apart, (by_two * ones - by_one * mixed) / apart
    scatter = sum((wanted - first * x - second * y) ** 2 for x, y, wanted in zip(one, two, rise, strict=True)) / (free - 2) / apart
    return Pair(first, second, math.sqrt(scatter * twos), math.sqrt(scatter * ones), -mixed / math.sqrt(ones * twos))


def rates(facts: Facts, fixed: dict) -> Rates:
    """Args:
        facts: the input.
        fixed: the values of forecast.json.

    Returns:
        The two rates under which tokens times one plus minutes times the
        other come closest to the rises (least squares), neither below 0. A
        rate with fewer than fixed["cases_needed"] stretches is not known.
    """
    needed, minutes = fixed["cases_needed"], fixed["start_minutes"]
    found = stretches(facts, minutes)
    working = sum(one.tokens > 0 for one in found)
    enough = min(len(found), working) >= needed
    share = start_share(found, facts.other_use, fixed["start_errors"]) if enough else 0.0
    found = [replace(one, tokens=(1 - share) * one.tokens + share * one.early) for one in found]
    free, counts = len(found) - (share > 0), (len(found), working, Shape(minutes, share))
    if not facts.other_use:
        return Rates(alone(found, "tokens", free) if enough else None, None, *counts, True)
    if len(found) < needed or 0 < working < needed:
        return Rates(None, None, *counts, False)
    fit = both(found, free) if working else alone(found, "minutes", free)
    return Rates(fit, other_of(found, fit), *counts, True)


def alone(found: list[Stretch], name: str, free: int) -> Fit:
    """Args:
        found: the stretches.
        name: tokens or minutes, the one that carries every rise.
        free: how many stretches are left for the rates.
    """
    square = product(found, name, name)
    rate = product(found, name, "rise") / square
    error = math.sqrt(sum((one.rise - rate * getattr(one, name)) ** 2 for one in found) / (free - 1) / square)
    return Fit(rate, 0.0, error, 0.0, 0.0, free - 1) if name == "tokens" else Fit(0.0, rate, 0.0, error, 0.0, free - 1)


def product(found: list[Stretch], one: str, two: str) -> float:
    return sum(getattr(each, one) * getattr(each, two) for each in found)


def both(found: list[Stretch], free: int) -> Fit:
    """Args:
        found: the stretches.
        free: how many of them are left for the rates.

    Returns:
        The rates by least squares. When every stretch holds the same tokens
        per minute nobody can tell the two apart, and the tasks carry all of
        it.
    """
    parts = solved(*([getattr(one, name) for one in found] for name in ("tokens", "minutes", "rise")), free)
    if parts is None or parts.two < 0:
        return alone(found, "tokens", free)
    if parts.one < 0:
        return alone(found, "minutes", free)
    return Fit(parts.one, parts.two, parts.one_error, parts.two_error, parts.tied, free - 2)


def other_of(found: list[Stretch], fit: Fit) -> Other | None:
    """Returns:
        The rise of each stretch its tasks leave open, never below 0 and
        scaled to the rate over all of them; None without other use.
    """
    left = [max(0.0, one.rise - fit.per_token * one.tokens) for one in found]
    total = fit.per_minute * sum(one.minutes for one in found)
    if total <= 0 or sum(left) <= 0:
        return None
    return Other(tuple(accumulate(one.minutes for one in found)), tuple(accumulate(value * total / sum(left) for value in left)))


@dataclass(frozen=True)
class Budget:
    reading: Reading
    period: float

    def anchor(self, time: float) -> tuple[float, float]:
        """Returns:
            The time and percent the level at time is counted from: the
            reading, or the last refill until time.
        """
        if time < self.reading.refill:
            return self.reading.time, self.reading.percent
        return self.reading.refill + (time - self.reading.refill) // self.period * self.period, 0.0

    def next_refill(self, time: float) -> float:
        """Returns:
            The first refill after time.
        """
        return self.reading.refill if time < self.reading.refill else self.anchor(time)[0] + self.period

    def other(self, course: Course | None, since: float, time: float) -> float:
        """Returns:
            The other use from since to time.
        """
        return 0.0 if course is None else course.between(since - self.reading.time, time - self.reading.time)

    def level(self, time: float, uses: list[Use], course: Course | None) -> float:
        """Args:
            time: at or after the reading.
            uses: the tasks' use.
            course: the other use, None when there is none.

        Returns:
            The percent used at time; it may pass 100.
        """
        since, percent = self.anchor(time)
        return percent + sum(use.between(since, time) for use in uses) + self.other(course, since, time)
