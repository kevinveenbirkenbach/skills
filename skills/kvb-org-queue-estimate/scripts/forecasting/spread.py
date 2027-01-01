from __future__ import annotations

import math
import statistics
from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import dataclass, replace

from .budget import Rates
from .input import ALL, Error, Facts, Gap, Task

NORMAL = statistics.NormalDist()
LARGEST = math.log(1e300)
OWN = "own cases"


@dataclass(frozen=True)
class Case:
    name: str
    kind: str
    repository: str
    value: float
    time: float


@dataclass(frozen=True)
class Spread:
    """Args:
        knots: (standard score, logarithm) in rising order.
        step: the kind the cases are of, or all.
        source: OWN or the name of the start numbers.
        names: the tasks they come from, the newest last; a stand-in case
            of the start numbers has none.
        values: the cases themselves in rising order.
        cases: how many there are.
        newest: the time of the newest one.
        skipped: (step, cases) of each narrower kind with too few cases.
        stretch: the factor the past errors ask for.
    """

    knots: tuple[tuple[float, float], ...]
    step: str
    source: str
    names: tuple[str, ...]
    values: tuple[float, ...]
    cases: int
    newest: float
    skipped: tuple[tuple[str, int], ...] = ()
    stretch: float = 1.0

    def at(self, share: float) -> float:
        """Args:
            share: between 0 and 1, both left out.

        Returns:
            The value that share of the cases stays below.
        """
        middle = line(self.knots, 0.0)
        return math.exp(min(LARGEST, middle + self.stretch * (line(self.knots, NORMAL.inv_cdf(share)) - middle)))

    def shorter(self, value: float) -> float:
        """Returns:
            The share of the cases themselves that lie below value.
        """
        return bisect_left(self.values, value) / self.cases

    def share(self, value: float) -> float:
        """Returns:
            The share of the cases below value, by halving, between 0 and 1.
        """
        low, high = 0.0, 1.0
        for _ in range(40):
            half = (low + high) / 2
            low, high = (half, high) if self.at(half) < value else (low, half)
        return low


def line(knots: tuple[tuple[float, float], ...], score: float) -> float:
    """Returns:
        The height at score: straight between two knots, beyond the outer
        ones with the slope from the first to the last.
    """
    first, last = knots[0], knots[-1]
    if first[0] < score < last[0]:
        right = bisect_right(knots, (score, math.inf))
        (left_score, left), (right_score, height) = knots[right - 1], knots[right]
        return left + (height - left) * (score - left_score) / (right_score - left_score)
    near = first if score <= first[0] else last
    return near[1] + (last[1] - first[1]) / (last[0] - first[0]) * (score - near[0])


def reach(count: int, fixed: dict) -> float:
    """Returns:
        How many standard deviations the range of count cases reaches from
        its middle: Student's t while they are few.
    """
    return fixed["student"][str(count)] if count < fixed["sample_from"] else NORMAL.inv_cdf(1 - fixed["outside"])


def knots_of(found: list[float], fixed: dict) -> tuple[tuple[float, float], ...]:
    """Args:
        found: at least fixed["cases_needed"] values above 0.
        fixed: the values of forecast.json.

    Returns:
        From fixed["sample_from"] cases on the cases themselves, each at the
        score of its rank; below that the outer cases do not reach 90 of 100
        and the range is the one of Student's t for one more case.
    """
    logs = sorted(math.log(value) for value in found)
    count = len(logs)
    if count >= fixed["sample_from"]:
        return tuple((NORMAL.inv_cdf((rank + 1) / (count + 1)), value) for rank, value in enumerate(logs))
    middle = statistics.median(logs)
    wide = reach(count, fixed) * statistics.stdev(logs) * math.sqrt(1 + 1 / count)
    edge = NORMAL.inv_cdf(1 - fixed["outside"])
    return ((-edge, middle - wide), (edge, middle + wide))


def steps(kind: str) -> list[str]:
    """Returns:
        The kind, then each wider one: a.b goes to a, and a to all.
    """
    parts = kind.split(".")
    return [".".join(parts[:count]) for count in range(len(parts), 0, -1)] + [ALL]


def within(case: Case, step: str, home: str | None) -> bool:
    """Args:
        case: a case.
        step: a kind or all.
        home: the repository it has to come from, None for any.
    """
    return home in (None, case.repository) and (step == ALL or case.kind == step or case.kind.startswith(f"{step}."))


def start_cases(facts: Facts) -> list[Case]:
    """Returns:
        For the start numbers the budget names as many stand-in cases per
        kind as were counted, spread so that middle and quarters fit; none
        before their date.
    """
    if facts.start is None or facts.start.as_of > facts.now:
        return []
    quarter = NORMAL.inv_cdf(0.75)
    found = []
    for kind, one in facts.start.kinds.items():
        knots = ((-quarter, math.log(one.low_quarter)), (0.0, math.log(one.middle)), (quarter, math.log(one.high_quarter)))
        found += [Case("", kind, "", math.exp(line(knots, NORMAL.inv_cdf(rank / (one.cases + 1)))), facts.start.as_of) for rank in range(1, one.cases + 1)]
    return found


def factor(errors: tuple[Error, ...], about: str, fixed: dict) -> float:
    """Args:
        errors: the stored errors in order of time.
        about: minutes, tokens or level.
        fixed: the values of forecast.json.

    Returns:
        The factor under which the ranges of the last fixed["errors_kept"]
        forecasts would have held 90 of 100 cases, the next one counted as a
        miss; never below 1, and 1 while there are too few for that.
    """
    scores = sorted([error.score for error in errors if error.about == about and error.score is not None][-fixed["errors_kept"] :])
    rank = math.ceil(round((len(scores) + 1) * (1 - 2 * fixed["outside"]), 9))
    return max(1.0, scores[rank - 1]) if rank <= len(scores) else 1.0


def spread_of(found: list[Case], step: str, source: str, fixed: dict) -> Spread:
    """Args:
        found: enough cases, the newest last.
        step: what they are the cases of.
        source: where they come from.
        fixed: the values of forecast.json.
    """
    names = tuple(case.name for case in found if case.name)
    return Spread(knots_of([case.value for case in found], fixed), step, source, names, tuple(sorted(case.value for case in found)), len(found), found[-1].time)


def best(groups: list[tuple[str, list[Case]]], step: str, home: str | None, needed: int) -> tuple[str, list[Case]]:
    """Args:
        groups: the sources in the order they count.
        step: as in within().
        home: as in within().
        needed: how many cases are enough.

    Returns:
        The first source with enough cases of that kind, else the one with
        the most.
    """
    found = [(source, [case for case in cases if within(case, step, home)]) for source, cases in groups]
    return max(found, key=lambda entry: min(needed, len(entry[1])))


def spread(groups: list[tuple[str, list[Case]]], kind: str, repository: str, stretch: float, fixed: dict) -> Spread | Gap:
    """Args:
        groups: the sources in the order they count, own cases first.
        kind: the kind asked for.
        repository: the repository asked for.
        stretch: factor() of the errors.
        fixed: the values of forecast.json.

    Returns:
        The spread of the narrowest step with enough cases in one source:
        the kind in that repository, the kind, each wider kind, all. The
        number of all cases when no step has enough.
    """
    skipped = []
    for step, home in [(kind, repository), *((step, None) for step in steps(kind))]:
        source, found = best(groups, step, home, fixed["cases_needed"])
        if len(found) >= fixed["cases_needed"]:
            plain = spread_of(found, f"{step} in {home}" if home else step, source, fixed)
            return replace(plain, skipped=tuple(skipped), stretch=stretch if source == OWN else 1.0)
        if home is None:
            skipped.append((step, len(found)))
    return Gap("finished tasks", skipped[-1][1], fixed["cases_needed"])


def of_model(tasks: list[Task], model: str | None, needed: int) -> list[Task]:
    """Args:
        tasks: finished tasks.
        model: the one new tasks run with, None when nobody named it.
        needed: how many cases are enough.

    Returns:
        Of a kind with enough tasks of that model those alone, of every other
        kind all.
    """
    done = Counter(task.kind for task in tasks if task.model == model)
    return [task for task in tasks if model is None or task.model == model or done[task.kind] < needed]


def minutes_spread(facts: Facts, kind: str, repository: str, fixed: dict) -> Spread | Gap:
    cases = [Case(task.id, task.kind, task.repository, task.minutes, task.ended) for task in of_model(list(facts.tasks), facts.model, fixed["cases_needed"])]
    return spread([(OWN, cases)], kind, repository, factor(facts.errors, "minutes", fixed), fixed)


def token_cases(facts: Facts, needed: int) -> list[Case]:
    counted = [task for task in facts.tasks if task.tokens is not None]
    return [Case(task.id, task.kind, task.repository, task.tokens, task.ended) for task in of_model(counted, facts.model, needed)]


def tokens_spread(facts: Facts, kind: str, repository: str, fixed: dict) -> Spread | Gap:
    return spread([(OWN, token_cases(facts, fixed["cases_needed"]))], kind, repository, factor(facts.errors, "tokens", fixed), fixed)


def percent_spread(facts: Facts, rates: Rates, kind: str, repository: str, fixed: dict) -> Spread | Gap:
    """Args:
        facts: the input.
        rates: what the readings say; without the percent of a token only
            the start numbers count.
        kind: the kind asked for.
        repository: the repository asked for.
        fixed: the values of forecast.json.
    """
    own = [] if rates.per_token is None else [replace(case, value=case.value * rates.per_token) for case in token_cases(facts, fixed["cases_needed"])]
    found = spread([(OWN, own), *([(facts.start.name, start_cases(facts))] if facts.start else [])], kind, repository, factor(facts.errors, "tokens", fixed), fixed)
    if isinstance(found, Spread) or rates.per_token is not None:
        return found
    tokens = tokens_spread(facts, kind, repository, fixed)
    return rates.gap(fixed["cases_needed"]) if isinstance(tokens, Spread) else tokens
