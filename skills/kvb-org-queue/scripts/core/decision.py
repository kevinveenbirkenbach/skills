from __future__ import annotations

import contextlib
import json
import shlex
from collections.abc import Callable

from kvbq_common import (
    ADMITS,
    BLOCKED,
    DEBOUNCE_SECONDS,
    DRAIN,
    FROZEN,
    GRANTED_CPU,
    GRANTED_MEM,
    OVERRIDE,
    POLL_SECONDS,
    RAMP_SECONDS,
    SILENCE,
    TARGET,
    Outside,
    aimd,
    band,
    caps,
    history,
    limit_file,
    nofollow,
    sibling,
    watch,
)
from kvbq_grant import evaluate
from kvbq_signatures import aliases_of


def register_ranks() -> dict[str, int]:
    rasci = sibling("rasci")
    return {task: index for index, task in enumerate(rasci.ranked(rasci.merged(False)))}


def agent_ranks() -> dict[str, int]:
    return {name: index for index, name in enumerate(sibling("rasci").agent_order())}


def after_waits(entries: list[dict]) -> dict[str, str]:
    rasci = sibling("rasci")
    register = rasci.load()
    waits = {}
    for entry in entries:
        task = entry["task"]
        ahead = [
            other for other in register.get(task, {}).get("after", [])
            if other in register and register[other].get("status") not in rasci.ENDED
        ]
        if entry["status"] == "waiting" and ahead and OVERRIDE not in entry:
            lift = shlex.join(["rasci.py", "set", task, "--drop-after", ahead[0]])
            waits[entry["id"]] = f"waits for {ahead[0]}, an after task of {task} not yet done or stopped; {lift} lifts it"
    return waits


def stage(cfg: dict, free_gb: float, now: float) -> str:
    state = watch.read_json(watch.STATE)
    return state["stage"] if "stage" in state else watch.stage_for(free_gb, [], cfg, now)


def silenced(now: float) -> bool:
    state = watch.read_json(SILENCE)
    return "until" in state and state["until"] > now


def footprint(entry: dict, signatures: dict[tuple[str, str], dict], kinds: dict[str, dict]) -> dict[str, float] | None:
    """Returns:
        The footprint an active entry was granted on (its footprint field,
        so what history learns later never moves a running job's
        reservation); history.ceiling of an active entry an older queue
        granted without one, so it never books less than that queue did;
        else history.footprint of its aliases.
    """
    if entry["status"] == "active":
        if FROZEN in entry:
            return entry[FROZEN]
        return history.ceiling(entry["kind"], aliases_of(entry), signatures, kinds)
    return history.footprint(entry["kind"], aliases_of(entry), signatures, kinds)


def held_back(cfg: dict, entries: list[dict], now: float, signatures: dict[str, dict], kinds: dict[str, dict],
              cpu: float, mem: float, admitted: float) -> dict[str, str]:
    """Returns:
        {waiting entry id: load_reason()} for the waiting entries the host
        load keeps out, an Outside reason when the load would keep the entry
        out alone with every queue job gone: CPU less the active jobs' CPU
        shares, RAM less the ramped ones' RAM shares.
    """
    active = [e for e in entries if e["status"] == "active"]
    ramped = sum(ram_share(e, signatures, kinds) for e in active if now - e.get("granted", now) >= RAMP_SECONDS)
    busy = sum((footprint(e, signatures, kinds) or {"cpu": 0})["cpu"] for e in active)
    loaded = {}
    for entry in entries:
        if entry["status"] == "waiting":
            pending = pending_ram(entries, entry["id"], now, signatures, kinds, mem, admitted)
            if (reason := load_reason(cfg["load_limits"], cpu, mem, pending)) is not None:
                alone = load_reason(cfg["load_limits"], cpu - busy, mem - ramped, ram_share(entry, signatures, kinds))
                loaded[entry["id"]] = reason if alone is None else Outside(reason)
    return loaded


def decide(cfg: dict, entries: list[dict], free_gb: float, now: float, signatures: dict[str, dict],
           kinds: dict[str, dict], loaded: dict[str, str], load: dict[str, float] | None, drain: str | None, *,
           trace: dict[str, list[str]] | None = None, target: dict[str, float] | None,
           memory: dict[str, float | None] | None, granted: float | None) -> tuple[dict[str, str | None], str | None, list[dict]]:
    """Args:
        cfg: the config; slot_limits caps kinds, budget_percent is the
            footprint of a job whose kind is not learned yet, band() the band,
            load_limits.sample_seconds the settle window after a grant.
        entries: the queue's entries.
        free_gb: free disk in GB.
        now: epoch seconds.
        signatures: the signature map of history.learn().
        kinds: the kind map of history.learn().
        loaded: held_back() of the pass.
        load: live_load() of the pass; None books the active jobs'
            footprints instead, for a caller that samples no load (list).
        drain: the entry the previous pass drained for.
        trace: filled as evaluate() fills it.
        target: {ram, cpu}, the AIMD target the band's footprints must stay
            within (aimed(), stored_target()); None admits up to the band's
            high.
        memory: the watch memory sample of the pass; None samples it.
        granted: epoch seconds of the last grant (GRANTED), None for none.

    Returns:
        evaluate() over the entries no `after` task holds, those led by
        their wait.
    """
    budget = cfg["budget_percent"]
    footprints = {}
    for entry in entries:
        share = footprint(entry, signatures, kinds)
        footprints[entry["id"]] = dict(budget) if share is None else share
    if load is None:
        load = {r: sum(footprints[e["id"]][r] for e in entries if e["status"] == "active") for r in history.RESOURCES}
    waits = after_waits(entries)
    steps = {} if trace is None else trace
    verdicts, drain, order = evaluate(
        [e for e in entries if e["id"] not in waits], free_gb, cfg["thresholds_gb"]["stop"], stage(cfg, free_gb, now),
        watch.memory_stage(watch.memory() if memory is None else memory, cfg), silenced(now), caps(cfg), footprints,
        band(cfg) | ({} if target is None else {"target": target}), load, register_ranks(), agent_ranks(), loaded,
        set(cfg.get("exclusive_kinds", [])), set(cfg.get("light_kinds", [])), drain, now, trace=steps,
        settle=(cfg["load_limits"]["sample_seconds"], granted),
    )
    steps.update({entry_id: [reason] for entry_id, reason in waits.items()})
    return verdicts | waits, drain, order


def psi_calm(cfg: dict) -> float:
    held = cfg.get(limit_file.KEY)
    return aimd.PSI_CALM if held is None else held["psi"]["lower"]


def aimed(cfg: dict, load: dict[str, float], pressure: dict[str, float | None], now: float) -> dict[str, float]:
    """Args:
        cfg: the config under the limits file in force.
        load: {ram, cpu} measured this poll, in percent.
        pressure: the watch memory sample of this poll.
        now: epoch seconds.

    Returns:
        {ram, cpu}: the AIMD target after this poll's step (aimd.stepped()
        over the band(), at most one step per POLL_SECONDS however many
        holds poll), the state written back to TARGET; called under the
        store lock, so polls never interleave.
    """
    state = aimd.stepped(watch.read_json(TARGET), band(cfg), load, pressure, psi_calm(cfg), now, POLL_SECONDS)
    with contextlib.suppress(OSError):
        nofollow.replace(watch.ROOT, TARGET, json.dumps(state), 0o600)
    return aimd.target(state, band(cfg))


def stored_target(cfg: dict) -> dict[str, float]:
    return aimd.target(watch.read_json(TARGET), band(cfg))


def latched(data: dict, drain: str | None, now: float) -> str | None:
    """Returns:
        drain when the store data drains for it already, or once a new drain
        was proposed at every poll for DEBOUNCE_SECONDS (BLOCKED keeps since
        when), else None; a pass proposing none clears BLOCKED.
    """
    if drain is None or drain == data.get(DRAIN):
        data.pop(BLOCKED, None)
        return drain
    data.setdefault(BLOCKED, now)
    return drain if now - data[BLOCKED] >= DEBOUNCE_SECONDS else None


def labelled(verdicts: dict[str, str | None], fired: list[str]) -> dict[str, str | None]:
    """Returns:
        verdicts with `backfilled` for a granted entry after a blocked one,
        and `escalated <step>: ` before the first entry's reason for the last
        step fired in the stall.
    """
    shown: dict[str, str | None] = {}
    for entry_id, reason in verdicts.items():
        if reason is None:
            shown[entry_id] = "backfilled" if any(shown.values()) else None
        else:
            shown[entry_id] = f"escalated {fired[-1]}: {reason}" if fired and not shown else reason
    return shown


def load_reason(limits: dict, cpu: float, mem: float, ram_share: float) -> str | None:
    """Args:
        limits: load_limits of the config.
        cpu: CPU busy now, in percent.
        mem: RAM used now, in percent; stacks and jobs outside the queue
            included.
        ram_share: what the job and the active ones may still take, in
            percentage points (pending_ram()).

    Returns:
        None when CPU stays below cpu_percent and RAM used plus the share
        below mem_percent, else why not.
    """
    if cpu >= limits["cpu_percent"]:
        return f"CPU {cpu:.0f} % busy reaches the limit {limits['cpu_percent']} %"
    if mem + ram_share >= limits["mem_percent"]:
        return f"RAM {mem:.0f} % used + {ram_share:.0f} % still to come reach the limit {limits['mem_percent']} %"
    return None


def ram_share(entry: dict, signatures: dict[str, dict], kinds: dict[str, dict]) -> float:
    share = footprint(entry, signatures, kinds)
    return history.seed_ram(kinds) if share is None else share["ram"]


def ramping_ram(entries: list[dict], now: float, signatures: dict[str, dict], kinds: dict[str, dict],
                mem: float) -> float:
    """Returns:
        What the active jobs granted less than RAMP_SECONDS ago (or without a
        grant time) may still add: the shares of those whose grant recorded
        the RAM used (GRANTED_MEM) minus what RAM used gained since the
        earliest of these grants, between 0 and those shares (a RAM used
        that fell since counts as no gain), plus the whole share of the
        others. An older job counts as ramped, its RAM inside the RAM used;
        one that peaks later is bounded by the memory stage only.
    """
    return ramping(entries, now, mem, GRANTED_MEM, lambda e: ram_share(e, signatures, kinds))


def ramping_cpu(entries: list[dict], now: float, signatures: dict[str, dict], kinds: dict[str, dict],
                cpu: float) -> float:
    """Returns:
        ramping_ram() for CPU busy cpu: the young jobs' CPU shares (0 for a
        kind not learned yet) less what CPU busy gained since the earliest
        grant that recorded it (GRANTED_CPU).
    """
    return ramping(entries, now, cpu, GRANTED_CPU, lambda e: (footprint(e, signatures, kinds) or {"cpu": 0.0})["cpu"])


def ramping(entries: list[dict], now: float, measured: float, mark: str, share: Callable[[dict], float]) -> float:
    young = [e for e in entries if e["status"] == "active" and now - e.get("granted", now) < RAMP_SECONDS]
    dated = [e for e in young if mark in e]
    gained = max(0.0, measured - min((e[mark] for e in dated), default=measured))
    ramp = max(0.0, sum(share(e) for e in dated) - gained)
    return ramp + sum(share(e) for e in young if mark not in e)


def live_load(entries: list[dict], now: float, signatures: dict[str, dict], kinds: dict[str, dict],
              cpu: float, mem: float, admitted: float) -> dict[str, float]:
    """Returns:
        {ram, cpu}, the load the band starts from: RAM used mem plus
        admitted (admitted_ram()) and ramping_ram(), CPU busy cpu plus
        ramping_cpu().
    """
    return {
        "ram": mem + admitted + ramping_ram(entries, now, signatures, kinds, mem),
        "cpu": cpu + ramping_cpu(entries, now, signatures, kinds, cpu),
    }


def pending_ram(entries: list[dict], entry_id: str, now: float, signatures: dict[str, dict],
                kinds: dict[str, dict], mem: float, admitted: float) -> float:
    """Returns:
        The RAM share of entry_id plus admitted (admitted_ram()) plus
        ramping_ram() at RAM used mem.
    """
    mine = [e for e in entries if e["id"] == entry_id]
    return ram_share(mine[0], signatures, kinds) + admitted + ramping_ram(entries, now, signatures, kinds, mem)


def admitted_ram(data: dict, now: float) -> float:
    return sum(record["ram"] for record in data.get(ADMITS, []) if record["expires"] > now)
