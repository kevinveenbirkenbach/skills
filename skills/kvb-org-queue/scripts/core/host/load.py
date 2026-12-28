from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from kvbq_common import (
    ADMITS,
    CAP_RAM,
    DAMP_SECONDS,
    FROZEN,
    FULL_RAM,
    GRANTED_CPU,
    GRANTED_MEM,
    MARGIN_LEFT,
    NEVER_FITS,
    NEVER_FITS_AT,
    OUTSIDE_SINCE,
    PAGE_BYTES,
    RAMP_SECONDS,
    REVIEW_KIND,
    SEED,
    SETTLED,
    Outside,
    cores,
    history,
    hubrows,
    memcap,
    standstill,
    swapgate,
    unmark,
    watch,
)
from kvbq_overrides import layer_of, ridden
from kvbq_signatures import aliases_of


@dataclass(frozen=True)
class Live:
    """Args:
        cpu: CPU busy now, in percent.
        mem: RAM used now, in percent.
        admitted: admitted_ram() of the pass.
        now: epoch seconds.
        ramp: policy.ramp_seconds, how long a granted job may still add load.
    """

    cpu: float
    mem: float
    admitted: float
    now: float
    ramp: float


def seed_binds(entry: dict, layer: dict | None, signatures: dict[tuple[str, str], dict]) -> bool:
    """Returns:
        True for an entry with a SEED whose signature has no history.own()
        runs under its kind and whose layer (layer_of()) is no layer of its
        own subkind.
    """
    sub = entry.get(history.SUBKIND)
    learned = layer is not None and sub is not None and layer["kind"] == sub
    return SEED in entry and not learned and history.own(signatures, entry["kind"], aliases_of(entry)) is None


def footprint(entry: dict, signatures: dict[tuple[str, str], dict], kinds: dict[str, dict]) -> dict[str, float] | None:
    """Returns:
        The footprint an active entry was granted on (its footprint field,
        so what history learns later never moves a running job's
        reservation); history.ceiling of an active entry an older queue
        granted without one, so it never books less than that queue did;
        else history.footprint of its aliases on the layer layer_of() picks
        (history.layered()), else hubrows.seeded(), its RAM share replaced by
        the SEED of hold's --seed-gb while neither its signature has
        history.own() runs under its learned kind nor layer_of() finds a
        layer of its own subkind, the SEED too never above the kind's
        ram_cap (history.capped()) nor what the hold lets the job take
        (bounded()), its CPU share replaced by the declared
        `cpus` of the machine's cores when hold got --cpus. Each with the
        operator's RAM and CPU overrides on top (ridden()). A waiting
        entry with MARGIN_LEFT books its RAM at the eased margins (eased()),
        its CPU at the full ones. A waiting review learns from its own
        subkind's runs once they suffice (narrowed()).
    """
    if entry["status"] == "active":
        if FROZEN in entry:
            return ridden(entry[FROZEN], entry, kinds)
        return ridden(history.ceiling(entry["kind"], aliases_of(entry), signatures, kinds), entry, kinds)
    layer = layer_of(entry, kinds)
    stats = history.layered(kinds, entry["kind"], layer)
    signatures = narrowed(signatures, entry)
    share = history.footprint(entry["kind"], aliases_of(entry), signatures, stats)
    if share is not None and MARGIN_LEFT in entry:
        share = {**share, "ram": history.footprint(entry["kind"], aliases_of(entry), eased(signatures, entry), stats)["ram"]}
    share = share or hubrows.seeded(entry, aliases_of(entry), hubrows.Learned(signatures, kinds, history, watch.LIGHT_KIND))
    if share is not None:
        if seed_binds(entry, layer, signatures):
            share = history.capped(kinds.get(entry["kind"], {}), {**share, "ram": entry[SEED]})
        share = bounded(share, entry)
    if not entry.get(cores.CPUS):
        return ridden(share, entry, kinds)
    return ridden({**(share or {"ram": history.seed_ram(kinds)}), "cpu": 100 * entry[cores.CPUS] / len(watch.core_times())}, entry, kinds)


def bounded(share: dict[str, float], entry: dict) -> dict[str, float]:
    """Returns:
        share with its RAM lowered to the entry's CAP_RAM, the --max-gb at
        which hold ends the job, so no margin books RAM the job can never
        hold (requirement 428); share itself without one and for a kind
        outside memcap.TREE_ONLY: the cap reads the job's own tree, and a
        daemon may hold RAM for it far past the cap.
    """
    return {**share, "ram": min(share["ram"], entry[CAP_RAM])} if CAP_RAM in entry and entry["kind"] in memcap.TREE_ONLY else share


def narrowed(signatures: dict[tuple[str, str], dict], entry: dict) -> dict[tuple[str, str], dict]:
    """Returns:
        signatures with the stats of a review entry's history.SUBKIND
        (learning.subkinded()) in place of its kind's and the pooled ones
        of every alias, once that subkind holds history.MIN_RUNS runs of
        its signature (history.own()), so runs of another size bucket
        neither raise its p95 nor its margin (requirement 417); signatures
        itself for any other entry.
    """
    sub = entry.get(history.SUBKIND)
    mine = history.own(signatures, sub, aliases_of(entry)) if entry["kind"] == REVIEW_KIND and sub else None
    if mine is None:
        return signatures
    return {**signatures, **{(kind, name): mine for name in aliases_of(entry) for kind in (entry["kind"], history.ANY_KIND)}}


def need_of(cfg: dict, entry: dict, signatures: dict[tuple[str, str], dict], kinds: dict[str, dict]) -> dict[str, float]:
    """Returns:
        footprint() of entry, else budget_percent of the config, the share
        booked for a kind not learned yet, its RAM the SEED of hold's
        --seed-gb for an unlearned review kind (requirement 337), never above
        the kind's history.RAM_CAP of the config nor CAP_RAM (bounded()),
        under the overrides (ridden()).
    """
    share = footprint(entry, signatures, kinds)
    if share is not None:
        return share
    unlearned = dict(cfg["budget_percent"])
    if entry["kind"] == REVIEW_KIND and SEED in entry:
        unlearned["ram"] = entry[SEED]
    limit = {"ram_cap": cfg.get(history.RAM_CAP, {}).get(entry["kind"])}
    return ridden(bounded(history.capped(limit, unlearned), entry), entry, kinds)


def held_back(cfg: dict, entries: list[dict], signatures: dict[str, dict], kinds: dict[str, dict], live: Live) -> dict[str, str]:
    """Returns:
        {waiting entry id: load_reason()} for the waiting entries the host
        load keeps out, an Outside reason (`<reason>; NEVER_FITS`) when the
        load would keep the entry out alone with every queue job gone: CPU
        less the active jobs' CPU shares, RAM less the ramped ones' RAM
        shares (queue_shares()).
    """
    busy, ramped = queue_shares([e for e in entries if e["status"] == "active"], signatures, kinds, live)
    loaded = {}
    for entry in entries:
        if entry["status"] == "waiting":
            pending = pending_ram(entries, entry["id"], signatures, kinds, live)
            if (reason := load_reason(cfg["load_limits"], live.cpu, live.mem, pending)) is not None:
                alone = load_reason(cfg["load_limits"], live.cpu - busy, live.mem - ramped, ram_share(entry, signatures, kinds))
                loaded[entry["id"]] = reason if alone is None else Outside(f"{reason}; {NEVER_FITS}")
    return loaded


def ease_margins(cfg: dict, entries: list[dict], learned: tuple[dict, dict], live: Live, after: float) -> None:
    """Args:
        cfg: the config; load_limits.mem_percent bounds the RAM.
        entries: the queue's entries, changed in place: a waiting one whose
            RAM share at its full margin never fits even with every queue
            job gone (RAM used less queue_ram()) gets OUTSIDE_SINCE, when
            that began, MARGIN_LEFT, falling from 1 to 0 over after seconds,
            and FULL_RAM, that share, which the review floor and the swap
            line keep booking; every other one loses all three.
        learned: (signatures, kinds) of history.learn().
        live: the poll's sample.
        after: policy.drain_after_minutes in seconds.
    """
    signatures, kinds = learned
    held = queue_ram([e for e in entries if e["status"] == "active"], signatures, kinds)
    for entry in entries:
        full = ram_share({k: v for k, v in entry.items() if k != MARGIN_LEFT}, signatures, kinds)
        if entry["status"] != "waiting" or load_reason(cfg["load_limits"], 0, live.mem - held, full) is None:
            unmark(entry)
            continue
        since = entry.setdefault(OUTSIDE_SINCE, live.now)
        entry[MARGIN_LEFT] = min(1.0, max(0.0, 1 - (live.now - since) / after))
        entry[FULL_RAM] = full


def queue_ram(active: list[dict], signatures: dict[tuple[str, str], dict], kinds: dict[str, dict]) -> float:
    """Returns:
        the RAM the active jobs hold, in percent of the host's: per job the
        larger of its booked share and its tree's resident size
        (tree_memory()), so a job still ramping or past its booking counts
        as queue load, never as load from outside.
    """
    total = host_ram()
    return sum(max(ram_share(e, signatures, kinds), 100 * tree_memory(e.get("child") or e.get("pid"))[0] / total) for e in active)


def host_ram() -> int:
    return watch.meminfo_kb(watch.MEMINFO.read_text(encoding="utf-8"))["MemTotal"] * 1024


def eased(signatures: dict[tuple[str, str], dict], entry: dict) -> dict[tuple[str, str], dict]:
    """Args:
        signatures: the signature map of history.learn().
        entry: a waiting entry with MARGIN_LEFT.

    Returns:
        signatures with the margin of each alias of entry under its kind,
        the only margins history.footprint() books it with, keeping the
        MARGIN_LEFT part (within 0 and 1) of what lies above
        history.MARGIN[0], so its p95 stays booked.
    """
    low, left = history.MARGIN[0], min(1.0, max(0.0, entry[MARGIN_LEFT]))
    keys = [(entry["kind"], name) for name in aliases_of(entry) if (entry["kind"], name) in signatures]
    return {**signatures, **{key: {**signatures[key], "margin": low + (history.booked_margin("ram", signatures[key]) - low) * left} for key in keys}}


def queue_shares(active: list[dict], signatures: dict[str, dict], kinds: dict[str, dict], live: Live) -> tuple[float, float]:
    """Returns:
        (the CPU shares of the active jobs, the RAM shares of the ones that
        no longer ramp within live.ramp seconds (ramps())).
    """
    ramped = sum(ram_share(e, signatures, kinds) for e in active if not ramps(e, live.now, live.ramp))
    busy = sum((footprint(e, signatures, kinds) or {"cpu": 0})["cpu"] for e in active)
    return busy, ramped


def swap_held(loaded: dict[str, str], entries: list[dict], reading: swapgate.Reading, signatures: dict[str, dict],
              kinds: dict[str, dict]) -> dict[str, str]:
    """Returns:
        loaded with swapgate.held() for each waiting entry it does not name
        yet (requirement 327): an Outside reason where the line holds with
        every queue job gone; an entry's cost is its learned RAM share of
        MemTotal at its full margin (FULL_RAM while eased), a granted job's
        resident size its child's tree_memory().
    """
    total = host_ram()
    found = swapgate.held(entries, reading, lambda e: unease(e, signatures, kinds) / 100 * total / swapgate.GB,
                          lambda e: tree_memory(e.get("child") or e["pid"])[0])
    return {**{entry_id: Outside(text) if alone else text for entry_id, (text, alone) in found.items()}, **loaded}


def damped(loaded: dict[str, str], entries: list[dict], now: float) -> dict[str, str]:
    """Args:
        loaded: swap_held() of the pass.
        entries: the queue's entries; a waiting one loaded holds with an
            Outside reason gets NEVER_FITS_AT, now, in place.
        now: epoch seconds.

    Returns:
        loaded with the plain reason of each waiting entry that was Outside
        less than DAMP_SECONDS ago kept Outside (`<reason>; NEVER_FITS <n> s
        ago`): a head flipping between the two is never drained for
        (startable()), so the jobs behind it pass it.
    """
    kept = dict(loaded)
    for entry in entries:
        reason = loaded.get(entry["id"])
        if entry["status"] != "waiting" or reason is None:
            continue
        if isinstance(reason, Outside):
            entry[NEVER_FITS_AT] = now
        elif NEVER_FITS_AT in entry and now - entry[NEVER_FITS_AT] < DAMP_SECONDS:
            kept[entry["id"]] = Outside(f"{reason}; {NEVER_FITS} {now - entry[NEVER_FITS_AT]:.0f} s ago")
    return kept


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


def unease(entry: dict, signatures: dict[str, dict], kinds: dict[str, dict]) -> float:
    """Returns:
        the RAM share of entry at its full margin: FULL_RAM while
        ease_margins() eases it, else ram_share().
    """
    return entry[FULL_RAM] if FULL_RAM in entry else ram_share(entry, signatures, kinds)


def ramping_ram(entries: list[dict], now: float, signatures: dict[str, dict], kinds: dict[str, dict],
                mem: float, ramp: float = RAMP_SECONDS) -> float:
    """Returns:
        What the active jobs granted less than ramp seconds ago
        (policy.ramp_seconds, RAMP_SECONDS by default) (or without a
        grant time) and not SETTLED (settles()) may still add: the shares of
        those whose grant recorded
        the RAM used (GRANTED_MEM) minus what RAM used gained since the
        earliest of these grants, between 0 and those shares (a RAM used
        that fell since counts as no gain), plus the whole share of the
        others. An older job counts as ramped, its RAM inside the RAM used;
        one that peaks later is bounded by the memory stage only.
    """
    young = [e for e in entries if e["status"] == "active" and ramps(e, now, ramp)]
    return ramping(young, mem, GRANTED_MEM, lambda e: ram_share(e, signatures, kinds))


def ramping_cpu(entries: list[dict], now: float, signatures: dict[str, dict], kinds: dict[str, dict],
                cpu: float, ramp: float = RAMP_SECONDS) -> float:
    """Returns:
        ramping_ram() for CPU busy cpu over every job granted less than ramp
        seconds ago, SETTLED or not (that is a RAM plateau, not CPU): each
        books its learned CPU share, a kind not learned yet one core of the
        host's, never its whole pin (granted at its max, it would hold back
        every grant while it idles), less what CPU busy gained since the
        earliest grant that recorded it (GRANTED_CPU).
    """
    host = max(1, len(watch.core_times()))
    young = [e for e in entries if e["status"] == "active" and now - (e.get("granted") or now) < ramp]
    return ramping(young, cpu, GRANTED_CPU, lambda e: cpu_booking(footprint(e, signatures, kinds), host))


def cpu_booking(share: dict[str, float] | None, host: int) -> float:
    """Args:
        share: footprint() of a young job, None for a kind not learned yet.
        host: the host's online cores.

    Returns:
        The CPU percent ramping_cpu() books for it: its learned share, else
        one core of the host's.
    """
    return 100 / host if share is None else share["cpu"]


def core_shares(entries: list[dict], signatures: dict[tuple[str, str], dict], host: int) -> dict[str, float | None]:
    """Args:
        entries: every queue entry; active ones hold their cores.
        signatures: the signature map of history.learn().
        host: the host's online cores.

    Returns:
        {active entry id: the cpu_share its signature learned
        (history.learned_value(), percent of the host) per held core, in
        percent of one core and at most 100; None while the signature has
        fewer than history.MIN_RUNS rows or the entry holds no core}, the
        input of cores.committed().
    """
    found: dict[str, float | None] = {}
    for entry in entries:
        if entry["status"] != "active":
            continue
        share = history.learned_value(signatures, entry["kind"], aliases_of(entry), "cpu_share")
        held = len(entry.get(cores.CORES) or ())
        found[entry["id"]] = None if share is None or not held else min(100.0, share * host / held)
    return found


def ramps(entry: dict, now: float, ramp: float = RAMP_SECONDS) -> bool:
    """Returns:
        Whether an active entry may still add load: granted less than ramp
        seconds ago (or without a grant time) and not SETTLED.
    """
    return now - (entry.get("granted") or now) < ramp and not entry.get(SETTLED)


def ramping(young: list[dict], measured: float, mark: str, share: Callable[[dict], float]) -> float:
    """Args:
        young: the active jobs that may still add load.
        measured: the load measured now.
        mark: the entry key of the load measured at its grant.
        share: what a job adds once ramped.

    Returns:
        The shares of the young jobs with a mark less what measured gained
        since the earliest mark, between 0 and those shares, plus the whole
        share of the others.
    """
    dated = [e for e in young if mark in e]
    gained = max(0.0, measured - min((e[mark] for e in dated), default=measured))
    ramp = max(0.0, sum(share(e) for e in dated) - gained)
    return ramp + sum(share(e) for e in young if mark not in e)


def live_load(entries: list[dict], signatures: dict[str, dict], kinds: dict[str, dict], live: Live) -> dict[str, float]:
    """Returns:
        {ram, cpu}, the load the band starts from: RAM used live.mem plus
        live.admitted (admitted_ram()) and ramping_ram(), CPU busy live.cpu
        plus ramping_cpu(), both over live.ramp seconds.
    """
    return {
        "ram": live.mem + live.admitted + ramping_ram(entries, live.now, signatures, kinds, live.mem, live.ramp),
        "cpu": live.cpu + ramping_cpu(entries, live.now, signatures, kinds, live.cpu, live.ramp),
    }


def pending_ram(entries: list[dict], entry_id: str, signatures: dict[str, dict], kinds: dict[str, dict], live: Live) -> float:
    """Returns:
        The RAM share of entry_id plus live.admitted (admitted_ram()) plus
        ramping_ram() at RAM used live.mem over live.ramp seconds.
    """
    mine = [e for e in entries if e["id"] == entry_id]
    return ram_share(mine[0], signatures, kinds) + live.admitted + ramping_ram(entries, live.now, signatures, kinds, live.mem, live.ramp)


def admitted_ram(data: dict, now: float) -> float:
    return sum(record["ram"] for record in data.get(ADMITS, []) if record["expires"] > now)


def tree_ticks(pid: int) -> int:
    processes = standstill.table() or {}
    return sum(process.ticks for process in standstill.tree(processes, pid)) if pid in processes else 0


def resident(pid: int) -> int:
    try:
        return int((standstill.PROC / str(pid) / "statm").read_bytes().split()[1]) * PAGE_BYTES
    except (OSError, ValueError, IndexError):
        return 0


def tree_memory(pid: int) -> tuple[int, bool]:
    """Returns:
        (the resident bytes of the child's process tree (standstill.tree()),
        whether a member hands its work to a daemon (standstill.ELSEWHERE),
        whose RAM the tree does not hold).
    """
    processes = standstill.table() or {}
    members = standstill.tree(processes, pid) if pid in processes else []
    return sum(resident(p.pid) for p in members), any(p.comm in standstill.ELSEWHERE for p in members)
