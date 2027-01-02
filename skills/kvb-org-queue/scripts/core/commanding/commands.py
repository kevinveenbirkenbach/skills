from __future__ import annotations

import argparse
import json
import time
from collections.abc import Callable

from kvbq_common import (
    ALIASES,
    ALONE,
    BARRIER,
    CLAIM_SECONDS,
    CODE,
    DRAIN,
    GRANTED,
    HOST_SKILLS,
    JUMP,
    LOG,
    MOVED,
    OVERRIDE,
    OVERRIDE_FIELDS,
    OVERRIDES,
    PARKED,
    READINGS,
    SAMPLE,
    SHARE_FIELDS,
    STALL,
    STAYS,
    SYS,
    THERMAL,
    code_of,
    cores,
    corespan,
    failsafe,
    history,
    hubrows,
    ladders,
    limit_file,
    pausing,
    priorities,
    shortlane,
    sibling,
    standstill,
    starving,
    strategies,
    swapgate,
    watch,
)
from kvbq_decision import Poll, decide, labelled, stored_target
from kvbq_heat import gate_heat, heat_line, shipped
from kvbq_learning import (
    durations_of,
    learned,
    limits,
    run_spread,
    taught,
    timing_of,
)
from kvbq_load import need_of
from kvbq_order import (
    ladder_steps_of,
    moved_before,
    register_view,
    remembered,
    row_modes,
)
from kvbq_overrides import (
    core_span,
    disk_need,
    entry_repository,
    kept_overrides,
    layer_of,
    override_for,
    slot_caps,
    steered,
)
from kvbq_reasons import fate, silent
from kvbq_results import buried
from kvbq_settings import band, config, profile_knobs, rules_of, sizing
from kvbq_signatures import aliases_of, key_of
from kvbq_store import prune, store


def cmd_list(args: argparse.Namespace) -> int:
    cfg = config()
    free, _ = watch.disk(cfg)
    now = time.time()
    steps: dict[str, list[str]] = {}
    found = ranked(cfg, free, now, steps)
    entries, verdicts, signatures = found["entries"], found["verdicts"], found["signatures"]
    rows = active_rows(entries, signatures, now) + waiting_rows(entries, verdicts, steps, signatures, now)
    host = code_of(HOST_SKILLS) or CODE
    rows = [(position, e, eta, stamped(e, reason, host), trace) for position, e, eta, reason, trace in rows]
    span = CLAIM_SECONDS + cfg["load_limits"]["sample_seconds"]
    sample = found["sample"]
    outside = outside_of(entries, sample if sample and now - sample["at"] <= span else None, cores.recent(watch.ROOT, now - span))
    if args.json:
        print(json.dumps(json_rows(cfg, found, rows, (free, outside, now)), indent=1))
        return 0
    if args.trace:
        for entry_id, step in found["ladder"].items():
            print(tab_line([entry_id, step, ladders.MEANINGS[step]]))
        return 0
    if found["halt"] is not None:
        print(pausing.headline(found["halt"]))
    if (swapping := swapgate.headline(swapgate.read(watch.ROOT, cfg, now))) is not None:
        print(swapping)
    shown = "-" if outside is None else f"{outside} %"
    print_rows(rows, f"{targets(cfg, found["aim"])}; strategy {strategies.label(cfg, shipped())}{found['heat']}; outside {shown}", now,
               failsafe.banner(found["failed"], found["arrival"]))
    return 0


def ranked(cfg: dict, free: float, now: float, steps: dict[str, list[str]], arriving: dict | None = None) -> dict:
    """Args:
        cfg: the config.
        free: free disk in GB.
        now: epoch seconds.
        steps: the trace decide() fills.
        arriving: the fields of a job about to be queued, ranked last to
            arrive with the id it will get and never stored; None for none.

    Returns:
        {entries, verdicts (labelled()), signatures, kinds, register, ladder
        (ladder_steps_of()), competing (the ids of the entries this pass
        ranked, none that is parked, waits for another task or whose holder
        polls no more), failed, arrival, halt, sample, aim
        (stored_target()), heat (heat_line() of the values the next poll
        decides on)} of one pass over the pruned
        entries, the quarantine sounded; the store lock holds only the store
        read, prune and write, the learning and register read before it and
        the ranking after it; a pass that raises falls back to arrival order
        (failsafe.unranked()), failed naming its error.
    """
    sibling("rasci")
    found = {"failed": None, "arrival": False, "heat": "", "aim": stored_target(cfg)}
    with remembered():
        maps, register = failsafe.attempted(lambda: learned(cfg, now, 0)), failsafe.attempted(register_view)
        with store() as data:
            sibling("quarantine").sound(data, now, ALIASES)
            found["halt"] = pausing.record(data, now)
            overrides = failsafe.attempted(lambda: pruned(data, now))
            entries = data["entries"]
            if arriving is not None:
                seq = data["seq"] + 1
                entries = [*entries, {"id": f"{arriving['kind']}-{seq}", "seq": seq, **arriving}]
        try:
            signatures, kinds = maps()
            kinds = steered(kinds, overrides(), cfg["load_limits"])
            hot, _ = gate_heat(cfg, data.get(READINGS, []), SYS, now)
            found["heat"] = heat_line(hot, data.get(THERMAL))
            poll = Poll(free_gb=free, now=now, signatures=signatures, kinds=kinds, loaded={}, load=None, drain=data.get(DRAIN),
                        target=found["aim"], memory=None, granted=data.get(GRANTED), hot=hot, pause=found["halt"], step=data.get(THERMAL),
                        since=data.get(shortlane.SINCE))
            verdicts, _, polled = decide(cfg, entries, poll, trace=steps)
            found.update(ladder=ladder_steps_of(cfg, polled), register=register(), competing=[e["id"] for e in polled])
        except (Exception, SystemExit) as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; a failed ranking falls back to arrival order
            signatures, kinds, verdicts = {}, {}, failsafe.unranked(entries, error, steps)
            found.update(failed=error, arrival=True, register={}, ladder={}, competing=list(verdicts))
        found.update(entries=entries, signatures=signatures, kinds=kinds, sample=data.get(SAMPLE),
                     verdicts=labelled(verdicts, (data.get(STALL) or {}).get("fired", [])))
    return found


def pruned(data: dict, now: float) -> list[dict]:
    """Args:
        data: the store data, changed in place.
        now: epoch seconds.

    Returns:
        kept_overrides() of data after prune() of its entries, the pruned
        ones buried().
    """
    entries = data["entries"]
    data["entries"] = prune(list(entries))
    buried(data, [entry for entry in entries if entry not in data["entries"]], now)
    return kept_overrides(data, now)


def register_marks(cfg: dict, found: dict, now: float) -> dict[str, dict]:
    """Args:
        cfg: the config.
        found: ranked() of the pass.
        now: epoch seconds.

    Returns:
        By id of an entry what requirement 380 says of it: the place of its
        task in the register, and starving.KEY once it waits too long.
    """
    register, limit = found["register"], strategies.policy(cfg)[starving.NAME]
    layers = sibling("rasci").order_of(register).layers(register) if register else {}
    return {entry["id"]: {**({"place": layers[entry["task"]]} if entry["task"] in layers else {}),
                          **({starving.KEY: limit} if starving.starved(entry, found["competing"], limit, now) else {})} for entry in found["entries"]}


def json_rows(cfg: dict, found: dict, rows: list[tuple], seen: tuple[float, int | None, float]) -> list[dict]:
    """Args:
        cfg: the config.
        found: ranked() of the pass.
        rows: the stamped rows of the list.
        seen: (free disk in GB, outside_of() or None, epoch seconds).

    Returns:
        listed() of the rows with their needs, learning, timing, run
        spread, ladder step, register_marks() and the pause in force, marked
        by failsafe.marked(); a timing pass that raises lists them untimed.
    """
    free, outside, now = seen
    entries, signatures, kinds = found["entries"], found["signatures"], found["kinds"]
    by_id = {e["id"]: e for e in entries}
    meminfo = watch.MEMINFO.read_text(encoding="utf-8")
    total = watch.meminfo_kb(meminfo)["MemTotal"] * 1024
    failed = found["failed"]
    try:
        needs = {e["id"]: needs_of(need_of(cfg, e, signatures, kinds), disk_need(e, kinds), total) for e in entries}
        learning = {e["id"]: learning_of(cfg, e, signatures, kinds) for e in entries}
        timing = timing_of(entries, list(found["verdicts"]), durations_of(now), now)
        spreads = {e["id"]: run_spread(durations_of(now), e) for e in entries}
    except (Exception, SystemExit) as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; a failed timing pass lists the entries untimed
        failed, needs, learning, timing = failed or error, dict.fromkeys(by_id), dict.fromkeys(by_id), failsafe.untimed(entries)
        spreads = {}
    sample = found["sample"]
    spare = free_of(sample if sample and now - sample["at"] <= CLAIM_SECONDS else None, free, meminfo)
    rasci = sibling("rasci")
    shown_rows = listed(rows, found["register"], rasci.wsjf, now, (needs, learning), (spare, outside), timing, rules_of(cfg), profile_knobs(cfg))
    halt, ladder, marks = found["halt"], found["ladder"], register_marks(cfg, found, now)
    for row in shown_rows:
        row.update({**spreads.get(row["id"], {}), **({"ladder_step": ladder[row["id"]]} if row["id"] in ladder else {}),
                    **marks[row["id"]], **({pausing.KEY: halt} if halt is not None else {})})
    return failsafe.marked(shown_rows, failed, found["arrival"])


def active_rows(entries: list[dict], signatures: dict[tuple[str, str], dict], now: float) -> list[tuple]:
    return [
        (None, e, history.eta(signatures, [(key_of(e), e["granted"])], [], now), suspected(e, e.get("reason"), signatures, now) or "-",
         e.get("trace", []))
        for e in entries if e["status"] == "active"
    ]


def waiting_rows(entries: list[dict], verdicts: dict[str, str | None], steps: dict[str, list[str]],
                 signatures: dict[tuple[str, str], dict], now: float) -> list[tuple]:
    """Returns:
        (position, entry, ETA minutes or None, reason, trace) per entry of
        verdicts in its order: the reason and trace the last poll found for
        it, while its holder polls, else the pass's.
    """
    by_id = {e["id"]: e for e in entries}
    running = [(key_of(e), e["granted"]) for e in entries if e["status"] == "active"]
    rows = []
    ahead: list[tuple[str, str]] = []
    for n, (entry_id, reason) in enumerate(verdicts.items(), 1):
        e = by_id[entry_id]
        own = not silent(e, now) and bool(e.get("reason"))
        rows.append((n, e, history.eta(signatures, running, ahead, now), (e["reason"] if own else reason) or "granted on its next poll",
                     e.get("trace", steps[entry_id]) if own else steps[entry_id]))
        ahead.append(key_of(e))
    return rows


def print_rows(rows: list[tuple], header: str, now: float, banner: str = "") -> None:
    print(f"{banner}position\tid\tstatus\tkind\ttask\tneed_gb\twaited_min\teta_min\tworkdir\treason ({header})")
    for position, e, eta, reason, _ in rows:
        waited = ((e["granted"] or now) - e["enqueued"]) / 60
        print(tab_line(
            ["run" if position is None else position, e["id"], e["status"], e["kind"], e["task"], f"{e['need_gb']:g}", f"{waited:.0f}",
             "-" if eta is None else f"{eta:.0f}", e["workdir"], "; ".join(filter(None, (reason, fate(e))))]
        ))


def targets(cfg: dict, target: dict[str, float]) -> str:
    """Returns:
        `target CPU <t> % RAM <t> % in band CPU <low>-<high> % RAM
        <low>-<high> %, limits <source>`: the source is the limits file
        under watch.ROOT in force, its last valid copy while the file is
        refused, else config; a refusal follows, naming why.
    """
    edges = band(cfg)
    shown = " ".join(f"{r.upper()} {target[r]:.1f} %" for r in ("cpu", "ram"))
    span = " ".join(f"{r.upper()} {edges['low'][r]:g}-{edges['high'][r]:g} %" for r in ("cpu", "ram"))
    refused = limit_file.read(watch.ROOT, watch.limit_totals(cfg), True)[1]
    source = watch.ROOT / (limit_file.NAME if refused is None else limit_file.LAST) if limit_file.KEY in cfg else "config"
    return f"target {shown} in band {span}, limits {source}" + ("" if refused is None else f"; {refused}")


def suspected(entry: dict, reason: str | None, signatures: dict[tuple[str, str], dict], now: float) -> str | None:
    """Returns:
        reason led by `suspect hung (<runtime> min)` once the active entry
        runs past standstill.suspect_seconds() of the longest run its
        signature learned (history.learned_value()), else reason.
    """
    longest = history.learned_value(signatures, entry["kind"], aliases_of(entry), "longest")
    runtime = now - entry["granted"]
    if runtime < standstill.suspect_seconds(longest):
        return reason
    mark = f"suspect hung ({runtime / 60:.0f} min)"
    return mark if reason is None else f"{mark}; {reason}"


def stamped(entry: dict, reason: str, host: str) -> str:
    if entry.get("code") == host:
        return reason
    return f"queue code {entry.get('code') or 'without a stamp'}, the host runs {host}: {reason}"


def job_class(entry: dict, pin: int | None) -> str:
    """Returns:
        hotfix for a --hotfix job or a task pinned in the hotfix band (prio
        1), main for a job of the session named Main, fix for the fix band
        (prio 2), else feature.
    """
    if entry["hotfix"] or pin == 1:
        return "hotfix"
    if entry["name"] == "Main":
        return "main"
    return "fix" if pin == 2 else "feature"


def needs_of(share: dict[str, float], need_gb: float, total: int) -> dict[str, float | int]:
    """Args:
        share: need_of() of an entry, in percentage points.
        need_gb: the entry's disk need in GB.
        total: the host's RAM in bytes.

    Returns:
        {cpu_percent, ram_bytes, disk_bytes}: what the entry books.
    """
    return {"cpu_percent": round(share["cpu"], 1), "ram_bytes": round(share["ram"] / 100 * total), "disk_bytes": round(need_gb * watch.GB)}


def free_of(sample: dict | None, free_gb: float, meminfo: str) -> dict[str, float | int | None]:
    """Args:
        sample: {cpu, mem, at} the last poll of a hold measured (SAMPLE), None
            once it is older than CLAIM_SECONDS.
        free_gb: free disk in GB.
        meminfo: the text of /proc/meminfo.

    Returns:
        {cpu_percent, ram_bytes, disk_bytes}: what the host has free, CPU
        and RAM as that poll measured them; without a sample CPU None and
        RAM as meminfo gives it now.
    """
    total = watch.meminfo_kb(meminfo)["MemTotal"] * 1024
    used = watch.mem_used_percent(meminfo) if sample is None else sample["mem"]
    return {"cpu_percent": None if sample is None else round(100 - sample["cpu"], 1), "ram_bytes": round((100 - used) / 100 * total),
            "disk_bytes": round(free_gb * watch.GB)}


def outside_cpu(host: float | None, jobs: list[float | None]) -> int | None:
    """Args:
        host: the host CPU busy percent over the load window, None unknown.
        jobs: each active job tree's CPU over its load window in percent of
            the host, None for one not measured yet.

    Returns:
        The CPU outside the queue: host less the jobs' sum, in whole
        percent of the host, at least 0; None while host or a job is
        unknown.
    """
    if host is None or None in jobs:
        return None
    return round(max(host - sum(jobs), 0.0))


def outside_of(entries: list[dict], sample: dict | None, rows: list[dict]) -> int | None:
    """Args:
        entries: the queue entries; the active ones are the jobs.
        sample: {cpu, mem, at} a waiting hold's last poll measured (SAMPLE)
            while fresh, else None.
        rows: cores.recent() of the fresh span, oldest first; each running
            hold leaves one per measurement.

    Returns:
        outside_cpu() of the newest host reading among sample and the
        active jobs' rows, less the newest cores.WINDOW of each active job.
    """
    active = [e["id"] for e in entries if e["status"] == "active"]
    latest = {row["job"]: row for row in rows if row.get("job") in active and isinstance(row.get(cores.WINDOW), int | float)
              and isinstance(row.get("cpu"), int | float)}
    readings = [(row["ts"], row["cpu"]) for row in latest.values()] + ([(sample["at"], sample["cpu"])] if sample else [])
    host = max(readings)[1] if readings else None
    return outside_cpu(host, [latest[i][cores.WINDOW] if i in latest else None for i in active])


def waiting_of(rows: list[tuple]) -> list[dict]:
    return [entry for position, entry, *_ in rows if position is not None]


def listed(rows: list[tuple], register: dict[str, dict], score: Callable[[dict], tuple | None],
           now: float, booked: tuple[dict[str, dict], dict[str, dict]], host: tuple[dict, int | None], timing: dict[str, dict],
           rules: list[dict] | None = None, knobs: dict[str, dict] | None = None) -> list[dict]:
    """Args:
        rows: (position, None while active, entry, ETA minutes or None, the
            reason list shows, the trace steps) in list order.
        knobs: profile_knobs() of the config, the presets when None; a
            row's priority carries its profile's ring.
        register: the merged kvb-org-rasci rows by task.
        score: rasci.wsjf, (value, complexity, WSJF) of a row or None.
        now: epoch seconds.
        booked: ({entry id: needs_of()}, {entry id: learning_of()}).
        host: (free_of() of the host, outside_of(), the CPU outside the
            queue).
        timing: timing_of() by entry id; its keys follow the others.
        rules: the config's priority_rules, None for none.

    Returns:
        One object per row: position, id, status, kind, task, session,
        agent, cmd, title (title_of() at the hold's start, or None), class (job_class()), prio (the task's pin or None), wsjf (or
        None), waited_s, eta_s (or None), reason, trace, the steps of
        evaluate() that decided the entry at the poll that set its reason,
        override, whether `queue.py override` marked it, priority {mode,
        rule}, its mode_of() under rules, workdir,
        need_gb and log, the path of its output once it runs (or None),
        moved, the id `queue.py move` placed it before until it starts (or
        None), parked, the reason `queue.py park` set it aside with (or
        None), lane, whether it runs in the lane for short jobs, jump and barrier, whether `queue.py jump` or `queue.py
        barrier` pinned it, needs, learning, free and outside_cpu, then
        enqueued, granted, start_eta_s, run_s and eta_source (timing_of()),
        then stays, why the job ends with its session (or None), and alone,
        whether that session is gone, both only for a hold that knows them.
    """
    free, outside = host
    needs, learning = booked
    named = priorities.by_name({}) if knobs is None else knobs
    shown = []
    waiting = waiting_of(rows)
    modes = row_modes(rows, rules, named)
    for position, e, eta, reason, trace in rows:
        row = register.get(e["task"], {})
        wsjf = score(row)
        mode, rule = modes[0][e["id"]]
        shown.append({
            "position": position, "id": e["id"], "status": e["status"], "kind": e["kind"], "task": e["task"],
            "session": e.get("session"), "agent": e["name"], "cmd": e.get("cmd"), "title": e.get("title"),
            "class": job_class(e, row.get("prio")), "prio": row.get("prio"),
            "wsjf": None if wsjf is None else wsjf[2], "waited_s": round((e["granted"] or now) - e["enqueued"]),
            "eta_s": None if eta is None else round(eta * 60), "reason": reason, "trace": trace, OVERRIDE: OVERRIDE in e,
            "priority": {"mode": mode, "rule": rule, **({"ring": named[mode]["ring"]} if mode in named else {})}, "workdir": e.get("workdir"), "need_gb": e.get("need_gb"), hubrows.STATED: hubrows.STATED in e, LOG: e.get(LOG),
            MOVED: moved_before(e, waiting, register, modes[2]) if MOVED in e else None, PARKED: e[PARKED]["reason"] if PARKED in e else None, shortlane.LANE: shortlane.LANE in e, JUMP: JUMP in e, BARRIER: BARRIER in e,
            "needs": needs[e["id"]], "learning": learning[e["id"]], "free": free, "outside_cpu": outside, **timing[e["id"]],
            **bonds_of(e),
        })
    return shown


def bonds_of(entry: dict) -> dict:
    return {STAYS: entry[STAYS], ALONE: ALONE in entry} if STAYS in entry else {}


def learning_of(cfg: dict, entry: dict, signatures: dict[tuple[str, str], dict], kinds: dict[str, dict]) -> dict:
    """
    Args:
      cfg: the config.
      entry: a queue entry.
      signatures: the signature map of history.learn().
      kinds: steered() kinds.

    Returns:
      {source: the layer layer_of() picks or None, subkind, repository,
      branch, cores: {granted, online}, values: {cpu, ram, disk, slots,
      cores_min, cores_max: {learned, override, effective}}}: learned what
      the entry books without overrides (cpu and ram in percent, disk in
      GB, slots the learned limit of its subkind, else kind, layer,
      cores_min and cores_max the default core span of its kind), override
      the record of override_for() or None, effective what binds (for slots
      the override or config cap of its subkind, else kind, None while only
      the band binds; for the core span core_span()); granted the cores a
      running entry holds now, None while it waits, online the host's.
    """
    kind, sub = entry["kind"], entry.get(history.SUBKIND)
    records = kinds.get(kind, {}).get(OVERRIDES, [])
    plain = {**kinds, kind: {k: v for k, v in kinds[kind].items() if k != OVERRIDES}} if kind in kinds else kinds
    learned_share, share = need_of(cfg, entry, signatures, plain), need_of(cfg, entry, signatures, kinds)
    row = history.layer_for(kinds.get(kind, {}).get(history.LAYERS, []), kind, sub, None, None)
    capped = slot_caps(cfg, kinds)
    found = {field: override_for(records, entry, field) for field in OVERRIDE_FIELDS if field != "slots"}
    slot = next((r for scope in (sub, kind) if scope is not None for r in records if r["field"] == "slots" and r["scope"] == scope), None)
    values = {field: {"learned": round(learned_share[field], 2), "override": found[field], "effective": round(share[field], 2)} for field in SHARE_FIELDS}
    values["disk"] = {"learned": entry["need_gb"], "override": found["disk"], "effective": disk_need(entry, kinds)}
    values["slots"] = {"learned": None if row is None else row["limit"], "override": slot, "effective": capped.get(sub) if sub in capped else capped.get(kind)}
    online = cores.online()
    size = cores.capped(len(online), *sizing(cfg))
    spans = zip(core_span([], entry, size), core_span(records, entry, size), strict=True)
    values |= {field: {"learned": plain_value, "override": found[field], "effective": value} for field, (plain_value, value) in zip(corespan.FIELDS, spans, strict=True)}
    layer = layer_of(entry, kinds)
    return {"source": None if layer is None else layer["layer"], history.SUBKIND: sub, history.REPOSITORY: entry_repository(entry),
            history.BRANCH: entry.get(history.BRANCH), "values": values,
            "cores": {"granted": len(entry.get(cores.CORES) or []) if entry["status"] == "active" else None, "online": len(online)}}


def tab_line(fields: list[object]) -> str:
    return "\t".join("".join(c if c.isprintable() else c.encode("unicode_escape").decode() for c in str(f)) for f in fields)


def cmd_history(_: argparse.Namespace) -> int:
    cfg = config()
    signatures, kinds = taught(cfg, time.time())
    print(sibling("tables").report(signatures, kinds, limits(cfg, kinds, []), history), end="")
    return 0
