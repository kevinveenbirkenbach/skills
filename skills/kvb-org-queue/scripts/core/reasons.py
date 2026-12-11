from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from kvbq_common import CLAIM_SECONDS, DRAIN_AFTER_SECONDS, OVERRIDE, Disk, Outside
from kvbq_signatures import claims


@dataclass(frozen=True)
class Pass:
    """Args:
      free_gb: free disk in GB.
      floor: GB every grant must leave free (thresholds_gb.stop).
      stage: the watch disk stage: ok, warn, stop or critical.
      memory: the watch memory stage: ok, warn or stop.
      silenced: whether a radio-silence mayday holds.
      slot_limits: {kind: max concurrent jobs}, the operator's hard caps of
        the config (slot_limits); a kind missing there has no count cap.
      footprints: {entry id: {ram, cpu}}, the learned share of every entry
        (footprint(), an active one's as granted), in percentage points.
      band: {low, high} per resource (band()), with the AIMD target per
        resource when one binds (aimed()): while a queue job runs or was
        granted in the pass, a job starts only while the load lies below
        low on every resource and with its footprint added stays at or
        below the target, else high (ceiling(), band_reason()); a job alone
        always fits.
      load: {ram, cpu}: the host load in percent the band starts from:
        measured plus what young jobs and admits still add (live_load());
        each grant of the pass, overridden ones first, adds its footprint.
      ranks: {task: index in the register's ranking}; a task missing there
        ranks after all of them.
      agents: {agent name: index in the operator's agent order}; it breaks
        ties of equal rank only, an entry whose holder is missing there after
        all of them.
      loaded: {entry id: why live CPU or RAM holds it back (load_reason())}
        for the waiting entries the host load keeps out.
      exclusive: kinds that run only beside light kinds (exclusive_kinds,
        alone_reason()); they wait in grant order, in no line of their own.
      light: kinds allowed beside an exclusive one (light_kinds).
      drain: the entry the previous pass drained for (DRAIN), else None.
      now: epoch seconds; each whole hour waited moves an entry one rank up.
      settle: (window seconds, the last grant's epoch seconds or None):
        while a queue job runs or was granted in the pass and the window
        since the last grant is open, every entry that would start waits
        with settle_reason(), so at most one grant lands per window; None
        checks no window.
    """

    free_gb: float
    floor: float
    stage: str
    memory: str
    silenced: bool
    slot_limits: dict[str, int]
    footprints: dict[str, dict[str, float]]
    band: dict[str, dict[str, float]]
    load: dict[str, float]
    ranks: dict[str, int]
    agents: dict[str, int]
    loaded: dict[str, str]
    exclusive: set[str]
    light: set[str]
    drain: str | None
    now: float
    settle: tuple[float, float | None] | None = None


def holders(active: list[dict]) -> dict[str, str]:
    return {claim: e["id"] for e in active for claim in claims(e)}


def asked(entries: list[dict], now: float) -> list[dict]:
    return sorted((e for e in entries if OVERRIDE in e and e["status"] == "waiting" and not silent(e, now)),
                  key=lambda e: e[OVERRIDE]["ts"])


def forced(entries: list[dict], view: Pass) -> tuple[list[dict], dict[str, str | None]]:
    """Returns:
        (entries with every overridden polling entry that may start marked
        active, {overridden polling entry id: None when it starts, else
        override_reason()} in the order of their OVERRIDE ts); each start
        counts against the disk and the lines of the ones after it.
    """
    active = [e for e in entries if e["status"] == "active"]
    available = view.free_gb - sum(e["need_gb"] for e in active)
    lines = holders(active)
    verdicts: dict[str, str | None] = {}
    for entry in asked(entries, view.now):
        verdicts[entry["id"]] = override_reason(entry, available, lines, view)
        if verdicts[entry["id"]] is None:
            available -= entry["need_gb"]
            lines.update((claim, entry["id"]) for claim in claims(entry))
    return activated(entries, verdicts), verdicts


def activated(entries: list[dict], verdicts: dict[str, str | None]) -> list[dict]:
    started = {entry_id for entry_id, reason in verdicts.items() if reason is None}
    return [{**e, "status": "active"} if e["id"] in started else e for e in entries]


def override_reason(entry: dict, available: float, lines: dict[str, str], view: Pass) -> str | None:
    """Args:
        entry: an overridden waiting entry.
        available: free GB less the need of the active and forced entries.
        lines: {claim: the active or forced entry holding it}.
        view: the pass; its floor, disk stage, memory stage, radio silence
            and loaded (held_back()) count.

    Returns:
        None when the override starts entry, else `override held by` the live
        guard load_limits (load_reason()), the host, the disk or the running
        job of one of its claims.
    """
    if entry["id"] in view.loaded:
        return f"override held by the live guard load_limits: {view.loaded[entry['id']]}"
    need, floor = entry["need_gb"], view.floor
    line = next((lines[claim] for claim in claims(entry) if claim in lines), None)
    reason = (host_reason(view.memory, view.silenced) or disk_reason(view.stage, need)
              or (None if available - need >= floor else floor_reason(need, floor))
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


def fitted(step: str | None, pool: tuple[dict[str, float], float], share: dict[str, float], need: float,
           blocked: list[dict]) -> list[str]:
    """Returns:
        The trace steps of a granted entry: step when a head reserves, its
        fit beside pool (used, available), and the blocked entry it passes.
    """
    used, available = pool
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


def hotfix_ahead(entry: dict, blocked: list[dict], view: Pass) -> tuple[str, str] | None:
    """Returns:
        (why, the trace step) when the first of blocked (the blocked entries
        not unstartable()) is a hotfix and entry is not light, or load the
        queue causes holds that hotfix (view.loaded, no Outside reason);
        else None.
    """
    first = blocked[0] if blocked else None
    if not (first and first["hotfix"]):
        return None
    pressed = first["id"] in view.loaded and not isinstance(view.loaded[first["id"]], Outside)
    if entry["kind"] in view.light and not pressed:
        return None
    return f"waits behind hotfix {first['id']}", f"hotfix {first['id']} blocked ahead" + (": load holds it" if pressed else "")


def drain_ahead(entry: dict, blocked: list[dict], drain: str | None, view: Pass) -> tuple[str, str] | None:
    """Returns:
        (why, the trace step) when drain, the entry that reserves
        (evaluate()), is blocked before entry, entry is not light, and live
        load holds drain or its kind is exclusive; else None.
    """
    loaded = view.loaded
    if entry["kind"] in view.light:
        return None
    for e in blocked:
        if e["id"] == drain and (drain in loaded or e["kind"] in view.exclusive):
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


def ceiling(band: dict[str, dict[str, float]]) -> dict[str, float]:
    return band.get("target", band["high"])


def band_reason(used: dict[str, float], share: dict[str, float], band: dict[str, dict[str, float]]) -> str | None:
    """Args:
        used: the load per resource in percent: measured, still to come and
            granted earlier in the pass.
        share: the job's footprint in percentage points.
        band: {low, high} per resource (band()), with target per resource
            when the AIMD target binds (aimed()).

    Returns:
        None when every resource lies below low and stays at or below
        ceiling() with share added, else why not: `load <n> % <RESOURCE> >=
        <low> % band`, else `would reach <n> % <RESOURCE> > <high> %`, or
        `> target <t> %` while the target binds.
    """
    hot = [resource for resource in used if used[resource] >= band["low"][resource]]
    if hot:
        return ", ".join(f"load {used[r]:.0f} % {r.upper()} >= {band['low'][r]:g} % band" for r in hot)
    return over_reason(used, share, band)


def over_reason(used: dict[str, float], share: dict[str, float], band: dict[str, dict[str, float]]) -> str | None:
    limit = ceiling(band)
    over = [resource for resource in used if used[resource] + share[resource] > limit[resource]]
    if not over:
        return None
    named = {r: f"target {limit[r]:.1f}" if "target" in band else f"{limit[r]:g}" for r in over}
    return ", ".join(f"would reach {used[r] + share[r]:.0f} % {r.upper()} > {named[r]} %" for r in over)


def settle_reason(settle: tuple[float, float | None] | None, now: float) -> str | None:
    """Args:
        settle: (the settle window in seconds, load_limits.sample_seconds;
            epoch seconds of the last grant or None), None for no window.
        now: epoch seconds.

    Returns:
        `settles: the last grant was <n> s ago, one grant per <w> s` while
        the window since the last grant is open, else None.
    """
    if settle is None or settle[1] is None:
        return None
    window, last = settle
    waited = now - last
    return f"settles: the last grant was {waited:.0f} s ago, one grant per {window:g} s" if 0 <= waited < window else None


def takes(job: tuple[float, dict[str, float]], pool: tuple[dict[str, float], float], reserve: tuple[dict[str, float], float],
          slotted: str | None, view: Pass) -> str | None:
    """Returns:
        What a job of (disk need, footprint), beside pool (a load used and
        available GB), takes that the head's reserve (footprint, disk need)
        leaves too short: `its <kind> slot` when slotted names the head's
        kind whose last capped slot it takes, the resources whose load plus
        both footprints passes ceiling() of view.band, or disk under
        view.floor; None when it takes none of a short resource.
    """
    need, share = job
    used, available = pool
    held, held_need = reserve
    limit = ceiling(view.band)
    over = plus(plus(used, held), share)
    short = [r.upper() for r in limit if share[r] > 0 and over[r] > limit[r]]
    if slotted:
        return f"its {slotted} slot"
    if short:
        return " and ".join(short)
    return "disk" if need > 0 and available - held_need - need < view.floor else None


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
        return f"{kind} runs only beside {besides(light)}, but {', '.join(running)} runs"
    blocking = [k for k in running if k in exclusive]
    if blocking:
        return f"{', '.join(blocking)} runs only beside {besides(light)}"
    return None


def besides(light: set[str]) -> str:
    named = ", ".join(sorted(light))
    return named if named else "nothing"
