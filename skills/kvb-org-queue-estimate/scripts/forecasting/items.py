from __future__ import annotations

from dataclasses import replace

from .draws import range_of
from .input import Click, Facts, Gap, Promise, Release, minutes_of, stamp
from .plan import (
    MINUTES,
    PERCENT,
    TIME,
    Plan,
    basis,
    estimated,
    lacking,
    measured,
    newest,
    shown,
)
from .spread import OWN, Case, Spread, spread


def tasks(plan: Plan) -> list[dict]:
    """Returns:
        Per planned task when it starts and ends and what it uses of the
        budget.
    """
    return [
        {"id": one.id, "kind": one.kind, "repository": one.repository, "start": started(plan, place), "end": ended(plan, place), "percent": cost(plan, place)}
        for place, one in enumerate(plan.facts.planned)
    ]


def started(plan: Plan, place: int) -> dict:
    began, now = plan.facts.planned[place].started, plan.facts.now
    if began is not None:
        return measured(TIME, stamp(began), began, now)
    return lacking(plan.no_minutes) if plan.no_minutes else plan.time([runs[place][0] for runs in plan.runs], plan.draws.minutes)


def ended(plan: Plan, place: int) -> dict:
    return lacking(plan.no_minutes) if plan.no_minutes else plan.time([runs[place][1] for runs in plan.runs], plan.draws.minutes)


def cost(plan: Plan, place: int) -> dict:
    found, costs = plan.draws.percents[place], plan.costs[place]
    if isinstance(found, Gap):
        return lacking(found)
    return estimated(PERCENT, range_of(costs, plan.fixed), newest(plan.facts, [found], found.source == OWN), plan.facts.now)


def delay(facts: Facts, fixed: dict) -> Spread | Gap:
    """Returns:
        How long the measured releases took from their last task until they
        came out.
    """
    out = [Case(one.id, "release", "", one.released - one.ready, one.released) for one in facts.releases if one.released is not None]
    found = spread([(OWN, sorted(out, key=lambda case: (case.time, case.name)))], "release", "", 1.0, fixed)
    return replace(found, of="measured releases") if isinstance(found, Gap) else found


def releases(plan: Plan) -> list[dict]:
    """Returns:
        When each release comes out that waits for planned tasks, or is
        ready and not out yet; when it came out if that has happened.
    """
    waits = {one.id: [] for one in plan.facts.releases if one.released is None}
    for place, one in enumerate(plan.facts.planned):
        if one.release is not None:
            waits.setdefault(one.release, []).append(place)
    took = delay(plan.facts, plan.fixed)
    known = {one.id: one for one in plan.facts.releases}
    return [{"id": name, "tasks": len(waits[name]), **date(plan, took, waits[name], known.get(name))} for name in sorted(waits)]


def date(plan: Plan, took: Spread | Gap, places: list[int], known: Release | None) -> dict:
    """Args:
        plan: the planned tasks.
        took: what delay() found.
        places: where the tasks of the release stand in the plan.
        known: the release as the input holds it.

    Returns:
        When it came out, else when it will.
    """
    if known is not None and known.released is not None:
        return measured(TIME, stamp(known.released), known.released, plan.facts.now)
    return comes_out(plan, took, places, known)


def comes_out(plan: Plan, took: Spread | Gap, places: list[int], ready: Release | None) -> dict:
    """Args:
        plan: the planned tasks.
        took: what delay() found.
        places: where the tasks of the release stand in the plan.
        ready: the release as the input holds it; it counts once no task of
            it is planned any more.

    Returns:
        The time of its last task and the delay behind it, never before now.
    """
    gap = took if isinstance(took, Gap) else plan.no_minutes if places else None
    if gap:
        return lacking(gap)
    if places:
        last, waited = [max(runs[place][1] for place in places) for runs in plan.runs], 0.0
    else:
        last, waited = [ready.ready] * plan.draws.count, plan.facts.now - ready.ready
    delays = plan.draws.values("release", took, waited)
    return plan.time([max(plan.facts.now, end + later) for end, later in zip(last, delays, strict=True)], [took, *(plan.draws.minutes[place] for place in places)])


def clicks(plan: Plan) -> list[dict]:
    """Returns:
        What waits for a click of the owner, then the tasks whose end will,
        the next one first.
    """
    coming = [(one.id, ended(plan, place)) for place, one in enumerate(plan.facts.planned) if one.click]
    return [
        *({"id": one.id, **waits(one, plan.facts.now)} for one in sorted(plan.facts.clicks, key=lambda one: (one.since, one.id))),
        *({"id": name, **end} for name, end in sorted(coming, key=lambda entry: (entry[1].get("middle", ""), entry[0]))),
    ]


def waits(one: Click, now: float) -> dict:
    return measured(MINUTES, shown(MINUTES, now - one.since), now, now)


def moved(old: Promise, found: dict) -> bool:
    """Args:
        old: the range on record.
        found: the release as releases() forecasts it.

    Returns:
        Whether its middle has left that range; without a middle it has not.
    """
    return found["value"] == "estimated" and not old.low <= minutes_of(found["middle"], "middle") <= old.high


def notes(plan: Plan, used_up: dict, coming: list[dict]) -> list[dict]:
    """Args:
        plan: the planned tasks.
        used_up: when the budget is used up.
        coming: what releases() found.

    Returns:
        What the owner should hear of, one note per cause. A cause keeps its
        words as long as it lasts, so that nobody hears of it twice.
    """
    facts = plan.facts
    return [*empties(facts, used_up), *moves(facts, coming), *late(plan), *(note("click", f"{one.id} waits only for a click", waits(one, facts.now)) for one in facts.clicks)]


def note(about: str, cause: str, number: dict) -> dict:
    return {"about": about, "cause": cause, "number": number}


def empties(facts: Facts, used_up: dict) -> list[dict]:
    """Returns:
        A note when the middle forecast ends before the refill; its cause
        names the refill to the minute, as readings differ by seconds.
    """
    if not used_up.get("middle"):
        return []
    refill = stamp(round(minutes_of(used_up["refill"], "refill")))
    return [note("budget", f"budget {facts.label} is used up before its refill {refill}", used_up)]


def moves(facts: Facts, coming: list[dict]) -> list[dict]:
    """Returns:
        A note for each release that has left its range on record.
    """
    old = {one.id: one for one in facts.promised}
    left = [(old[one["id"]], one) for one in coming if one["id"] in old and moved(old[one["id"]], one)]
    return [note("release", f"release {before.id} leaves its range {stamp(before.low)} to {stamp(before.high)}", one) for before, one in left]


def late(plan: Plan) -> list[dict]:
    """Returns:
        A note for each running task that takes longer than nearly all of
        its kind, with the cases it was held against.
    """
    found, now, share = [], plan.facts.now, plan.fixed["late_share"]
    for one, minutes in zip(plan.facts.planned, plan.draws.minutes, strict=True):
        if one.started is None or isinstance(minutes, Gap):
            continue
        if minutes.shorter(now - one.started) >= share:
            cause = f"task {one.id} takes longer than {round(100 * share)} of 100 of its kind"
            found.append({**note("task", cause, measured(MINUTES, shown(MINUTES, now - one.started), now, now)), "basis": basis(minutes, one.kind)})
    return found


def promises(plan: Plan) -> list[dict]:
    """Returns:
        The range on record for each release that is still open: the one the
        input holds until the forecast leaves it, then the new one.
    """
    old, found = {one.id: one for one in plan.facts.promised}, []
    for one in releases(plan):
        before = old.get(one["id"])
        if one["value"] == "estimated" and (before is None or moved(before, one)):
            found.append({"id": one["id"], "low": one["low"], "high": one["high"], "given": stamp(plan.facts.now)})
        elif before and one["value"] != "measured":
            found.append({"id": before.id, "low": stamp(before.low), "high": stamp(before.high), "given": stamp(before.given)})
    return found
