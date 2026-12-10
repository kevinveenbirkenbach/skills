from __future__ import annotations

from collections import Counter

from kvbq_common import CLAIM_SECONDS, DRAIN_AFTER_SECONDS, OVERRIDE, Disk, Outside
from kvbq_signatures import claims


def forced(entries: list[dict], free_gb: float, floor: float, stage: str, memory: str, silenced: bool,
           loaded: dict[str, str], now: float) -> tuple[list[dict], dict[str, str | None]]:
    """Returns:
        (entries with every overridden polling entry that may start marked
        active, {overridden polling entry id: None when it starts, else
        override_reason()} in the order of their OVERRIDE ts); each start
        counts against the disk and the lines of the ones after it.
    """
    active = [e for e in entries if e["status"] == "active"]
    available = free_gb - sum(e["need_gb"] for e in active)
    lines = {claim: e["id"] for e in active for claim in claims(e)}
    asked = sorted((e for e in entries if OVERRIDE in e and e["status"] == "waiting" and not silent(e, now)),
                   key=lambda e: e[OVERRIDE]["ts"])
    verdicts: dict[str, str | None] = {}
    for entry in asked:
        verdicts[entry["id"]] = override_reason(entry, available, floor, stage, (memory, silenced), loaded, lines)
        if verdicts[entry["id"]] is None:
            available -= entry["need_gb"]
            lines.update((claim, entry["id"]) for claim in claims(entry))
    started = {entry_id for entry_id, reason in verdicts.items() if reason is None}
    return [{**e, "status": "active"} if e["id"] in started else e for e in entries], verdicts


def override_reason(entry: dict, available: float, floor: float, stage: str, host: tuple[str, bool],
                    loaded: dict[str, str], lines: dict[str, str]) -> str | None:
    """Args:
        entry: an overridden waiting entry.
        available: free GB less the need of the active and forced entries.
        floor: GB every grant must leave free.
        stage: the watch disk stage.
        host: (the watch memory stage, whether a radio-silence mayday holds).
        loaded: held_back() of the pass.
        lines: {claim: the active or forced entry holding it}.

    Returns:
        None when the override starts entry, else `override held by` the live
        guard load_limits (load_reason()), the host, the disk or the running
        job of one of its claims.
    """
    if entry["id"] in loaded:
        return f"override held by the live guard load_limits: {loaded[entry['id']]}"
    need = entry["need_gb"]
    line = next((lines[claim] for claim in claims(entry) if claim in lines), None)
    reason = (host_reason(*host) or disk_reason(stage, need) or (None if available - need >= floor else floor_reason(need, floor))
              or (None if line is None else f"its line runs {line}"))
    return None if reason is None else f"override held by {reason}"


def overridden(verdicts: dict[str, str | None], overrides: dict[str, str | None],
               steps: dict[str, list[str]]) -> dict[str, str | None]:
    """Returns:
        verdicts led by the overrides forced() granted, each overridden entry
        held back with its override reason; steps gets the override step of
        each.
    """
    for entry_id, reason in overrides.items():
        steps[entry_id] = ["override: skips the band, slots, reservations and rank", *([] if reason is None else [reason])]
    granted = {entry_id: None for entry_id, reason in overrides.items() if reason is None}
    return granted | {entry_id: overrides.get(entry_id) or reason for entry_id, reason in verdicts.items()}


def fitted(step: str | None, used: dict[str, float], share: dict[str, float], need: float, available: float,
           blocked: list[dict]) -> list[str]:
    """Returns:
        The trace steps of a granted entry: step when a head reserves, its
        fit beside used and available, and the blocked entry it passes.
    """
    fit = ", ".join(f"{r.upper()} {used[r]:.0f} % + {share[r]:.0f} %" for r in used) + f", {need:g} GB of {available:.0f} GB fits"
    return [*([step] if step else []), fit, *([f"backfilled past {blocked[0]['id']}"] if blocked else [])]


def blocking(lead: str | None, staged: str | None, rest: str | None, floored: str | None,
             late: str | None) -> str | None:
    """Returns:
        The first reason of lead, staged, rest, floored and late, a Disk
        when only staged or floored, the disk checks, hold the entry back.
    """
    reason = lead or staged or rest or floored or late
    return Disk(reason) if reason is not None and lead is None and rest is None and late is None else reason


def behind(entry: dict, mine: list[str], lines: dict[str, str], blocked: list[dict], drain: str | None,
           exclusive: set[str], light: set[str], loaded: dict[str, str]) -> tuple[str, str] | None:
    """Returns:
        (why an entry before it holds entry back, its trace step), else None:
        the first of blocked (the blocked entries not unstartable()) is a
        hotfix and entry is not light, or load
        the queue causes holds that hotfix (loaded, no Outside reason); an
        entry enqueued before it shares one of its claims mine (lines maps a
        claim to the first entry holding it); or drain, the entry that
        reserves (evaluate()), is blocked before it, entry is not light, and
        live load holds drain or its kind is exclusive.
    """
    first = blocked[0] if blocked else None
    if first and first["hotfix"]:
        pressed = first["id"] in loaded and not isinstance(loaded[first["id"]], Outside)
        if entry["kind"] not in light or pressed:
            return f"waits behind hotfix {first['id']}", f"hotfix {first['id']} blocked ahead" + (": load holds it" if pressed else "")
    ahead = [(claim, lines[claim]) for claim in mine if claim in lines]
    if ahead:
        return f"waits in line behind {ahead[0][1]}", f"line {ahead[0][0]} behind {ahead[0][1]}"
    for e in blocked:
        if entry["kind"] not in light and e["id"] == drain and (drain in loaded or e["kind"] in exclusive):
            return f"drained for {drain}", f"drained for {drain}: " + ("load holds it" if drain in loaded else f"{e['kind']} is exclusive")
    return None


def loaded_exclusive(able: list[dict], verdicts: dict[str, str | None], loaded: dict[str, str],
                     exclusive: set[str]) -> str | None:
    """Returns:
        The id of the first entry of able (blocked, not unstartable()) whose
        kind is exclusive and that only live load holds back (its verdict is
        its loaded reason), the queue's own jobs causing that load; a job of
        a kind that is not light, started now, would keep it out once they
        end (alone_reason()). None when there is none. An Outside reason
        never counts: the entry stays out with the queue empty, so holding
        others back would only starve them while that load lasts, and once
        it drops, the jobs then running turn the reason into the queue's.
    """
    return next((e["id"] for e in able if e["kind"] in exclusive and e["id"] in loaded and not isinstance(loaded[e["id"]], Outside)
                 and verdicts[e["id"]] == loaded[e["id"]]), None)


def drained(order: list[dict], verdicts: dict[str, str | None], drain: str | None, could: set[str],
            now: float) -> str | None:
    """Returns:
        The entry the next pass drains for, among could, the entries of order
        that could start with no queue job running: drain while it still
        waits, else the first blocked one that waited DRAIN_AFTER_SECONDS,
        else the first of order once none of order fits; None when there is
        none.
    """
    blocked = [e["id"] for e in order if verdicts[e["id"]] is not None]
    aged = [e["id"] for e in order if e["id"] in blocked and now - e["enqueued"] >= DRAIN_AFTER_SECONDS]
    stuck = [order[0]["id"]] if order and len(blocked) == len(order) else []
    return next((e for e in [drain, *aged, *stuck] if e in could), None)


def silent(entry: dict, now: float) -> bool:
    return entry["status"] == "waiting" and now - entry.get("polled", now) > CLAIM_SECONDS


def rejoin(data: dict, entry: dict, now: float) -> None:
    if silent(entry, now):
        data["seq"] += 1
        entry.update(seq=data["seq"], enqueued=now)
    entry["polled"] = now


def plus(used: dict[str, float], share: dict[str, float]) -> dict[str, float]:
    return {resource: used[resource] + share[resource] for resource in used}


def takes(need: float, share: dict[str, float], used: dict[str, float], available: float, floor: float,
          limit: dict[str, float], reserve: tuple[dict[str, float], float], slotted: str | None) -> str | None:
    """Returns:
        What a job of disk need and footprint share, beside a load of used
        and available GB, takes that the head's reserve (footprint, disk
        need) leaves too short: `its <kind> slot` when slotted names the
        head's kind whose last capped slot it takes, the resources whose
        load plus both footprints passes limit (the band's high), or disk;
        None when it takes none of a short resource.
    """
    held, held_need = reserve
    over = plus(plus(used, held), share)
    short = [r.upper() for r in limit if share[r] > 0 and over[r] > limit[r]]
    if slotted:
        return f"its {slotted} slot"
    if short:
        return " and ".join(short)
    return "disk" if need > 0 and available - held_need - need < floor else None


def held_for(kind: str, need: float, share: dict[str, float], hold: tuple[dict[str, float], float, str, str, set[str]],
             counts: Counter, slot_limits: dict[str, int], exclusive: set[str], light: set[str],
             pools: tuple[dict[str, float], float, dict[str, float], float], floor: float, limit: dict[str, float]) -> str | None:
    """Returns:
        Why a job of kind, disk need and footprint share takes what hold
        (footprint, disk need, id, kind, claims), a job whose line only runs
        or waits for the machine, lacks: `<kind> is exclusive` when one of
        the two is exclusive and the other not light, else `takes` what
        takes() finds beside pools (used, available, then the light jobs'
        beside and room, which count when hold's kind is exclusive) under
        limit, the band's high, its last capped slot of hold's kind
        included; None when it takes nothing.
    """
    held = hold[3]
    if held in exclusive and kind not in light or kind in exclusive and held not in light:
        return f"{held if held in exclusive else kind} is exclusive"
    used, available, beside, room = pools
    slotted = held if kind == held and last_slot(kind, slot_limits, counts) else None
    short = takes(need, share, *((beside, room) if held in exclusive else (used, available)), floor, limit, hold[:2], slotted)
    return f"takes {short}" if short else None


def last_slot(kind: str, slot_limits: dict[str, int], counts: Counter) -> bool:
    return kind in slot_limits and counts[kind] + 1 >= slot_limits[kind]


def unstartable(entry: dict, free_gb: float, floor: float, slot_limits: dict[str, int]) -> str | None:
    """Returns:
        Why entry could not start even with no queue job running: `<cap>
        <kind> slots` when the config caps its kind at 0 or below,
        floor_reason() when its disk need cuts into floor of free_gb; else
        None.
    """
    cap = slot_limits.get(entry["kind"])
    if cap is not None and cap <= 0:
        return f"{cap} {entry['kind']} slots"
    return floor_reason(entry["need_gb"], floor) if free_gb - entry["need_gb"] < floor else None


def floor_reason(need: float, floor: float) -> str:
    return f"{need:g} GB would cut into the {floor:g} GB floor"


def disk_reason(stage: str, need: float) -> str | None:
    if stage in ("stop", "critical"):
        return f"disk stage {stage}"
    if stage == "warn" and need > 0:
        return "disk stage warn admits only jobs that need no disk"
    return None


def host_reason(memory: str, silenced: bool) -> str | None:
    if memory == "stop":
        return "memory stage stop"
    if silenced:
        return "radio silence"
    return None


def slot_reason(kind: str, slot_limits: dict[str, int], counts: Counter) -> str | None:
    if kind in slot_limits and counts[kind] >= slot_limits[kind]:
        return f"all {slot_limits[kind]} {kind} slots taken"
    return None


def alone_reason(kind: str, counts: Counter, exclusive: set[str], light: set[str]) -> str | None:
    if kind in light:
        return None
    running = sorted(k for k, n in counts.items() if n and k not in light)
    if kind in exclusive and running:
        return f"{kind} runs only beside {', '.join(sorted(light)) or 'nothing'}, but {', '.join(running)} runs"
    blocking = [k for k in running if k in exclusive]
    if blocking:
        return f"{', '.join(blocking)} runs only beside {', '.join(sorted(light)) or 'nothing'}"
    return None
