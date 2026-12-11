from __future__ import annotations

import argparse
import json
import os
import stat
import time
from collections.abc import Callable

from kvbq_common import (
    CODE,
    DRAIN,
    GRANTED,
    HISTORIES,
    HISTORY_SHOWN,
    HOST_SKILLS,
    KIND_SETTINGS,
    NUMBER,
    OVERRIDE,
    PERCENT_KEYS,
    SETTINGS,
    SLOT_LIMITS,
    STALL,
    band,
    caps,
    code_of,
    config,
    config_problem,
    fail,
    history,
    learned,
    limit_file,
    limits,
    nofollow,
    sibling,
    standstill,
    watch,
)
from kvbq_decision import Poll, decide, labelled, stored_target
from kvbq_reasons import silent
from kvbq_signatures import aliases_of, key_of
from kvbq_store import prune, store


def cmd_list(args: argparse.Namespace) -> int:
    cfg = config()
    free, _ = watch.disk(cfg)
    now = time.time()
    signatures, kinds = learned(cfg, now)
    steps: dict[str, list[str]] = {}
    aim = stored_target(cfg)
    with store() as data:
        data["entries"] = prune(data["entries"])
        entries = list(data["entries"])
        poll = Poll(free_gb=free, now=now, signatures=signatures, kinds=kinds, loaded={}, load=None, drain=data.get(DRAIN),
                    target=aim, memory=None, granted=data.get(GRANTED))
        verdicts, _, _ = decide(cfg, entries, poll, trace=steps)
        verdicts = labelled(verdicts, (data.get(STALL) or {}).get("fired", []))
    rows = active_rows(entries, signatures, now) + waiting_rows(entries, verdicts, steps, signatures, now)
    host = code_of(HOST_SKILLS) or CODE
    rows = [(position, e, eta, stamped(e, reason, host), trace) for position, e, eta, reason, trace in rows]
    if args.json:
        rasci = sibling("rasci")
        print(json.dumps(listed(rows, rasci.merged(False), rasci.wsjf, now), indent=1))
        return 0
    print_rows(rows, targets(cfg, aim), now)
    return 0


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
        verdicts in its order: the reason and trace the holder saw at its
        last poll, while it polls, else the pass's.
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


def print_rows(rows: list[tuple], header: str, now: float) -> None:
    print(f"position\tid\tstatus\tkind\ttask\tneed_gb\twaited_min\teta_min\tworkdir\treason ({header})")
    for position, e, eta, reason, _ in rows:
        waited = ((e["granted"] or now) - e["enqueued"]) / 60
        print(tab_line(
            ["run" if position is None else position, e["id"], e["status"], e["kind"], e["task"], f"{e['need_gb']:g}", f"{waited:.0f}",
             "-" if eta is None else f"{eta:.0f}", e["workdir"], reason]
        ))


def targets(cfg: dict, aim: dict[str, float]) -> str:
    """Returns:
        `target CPU <t> % RAM <t> % in band CPU <low>-<high> % RAM
        <low>-<high> %, limits <source>`: the source is the limits file
        under watch.ROOT in force, its last valid copy while the file is
        refused, else config; a refusal follows, naming why.
    """
    edges = band(cfg)
    shown = " ".join(f"{r.upper()} {aim[r]:.1f} %" for r in ("cpu", "ram"))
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


def listed(rows: list[tuple], register: dict[str, dict], score: Callable[[dict], tuple | None],
           now: float) -> list[dict]:
    """Args:
        rows: (position, None while active, entry, ETA minutes or None, the
            reason list shows, the trace steps) in list order.
        register: the merged kvb-org-rasci rows by task.
        score: rasci.wsjf, (value, complexity, WSJF) of a row or None.
        now: epoch seconds.

    Returns:
        One object per row: position, id, status, kind, task, session,
        agent, cmd, title (title_of() at the hold's start, or None), class (job_class()), prio (the task's pin or None), wsjf (or
        None), waited_s, eta_s (or None), reason, trace, the steps of
        evaluate() that decided the entry at the poll that set its reason,
        and override, whether `queue.py override` marked it.
    """
    shown = []
    for position, e, eta, reason, trace in rows:
        row = register.get(e["task"], {})
        wsjf = score(row)
        shown.append({
            "position": position, "id": e["id"], "status": e["status"], "kind": e["kind"], "task": e["task"],
            "session": e.get("session"), "agent": e["name"], "cmd": e.get("cmd"), "title": e.get("title"),
            "class": job_class(e, row.get("prio")), "prio": row.get("prio"),
            "wsjf": None if wsjf is None else wsjf[2], "waited_s": round((e["granted"] or now) - e["enqueued"]),
            "eta_s": None if eta is None else round(eta * 60), "reason": reason, "trace": trace, OVERRIDE: OVERRIDE in e,
        })
    return shown


def tab_line(fields: list[object]) -> str:
    return "\t".join("".join(c if c.isprintable() else c.encode("unicode_escape").decode() for c in str(f)) for f in fields)


def cmd_history(_: argparse.Namespace) -> int:
    cfg = config()
    signatures, kinds = learned(cfg, time.time())
    print(history.report(signatures, kinds, limits(cfg, kinds, [])), end="")
    return 0


def cmd_cancel(args: argparse.Namespace) -> int:
    session, _ = sibling("council").caller(args.session)
    with store() as data:
        mine = [
            e for e in data["entries"]
            if e["id"] == args.id and e["status"] == "waiting" and e["session"] == session
        ]
        if not mine:
            fail(f"no waiting entry {args.id} of this session; `queue.py list` shows the ids")
        data["entries"].remove(mine[0])
    print(f"cancelled {args.id}")
    return 0


def cmd_override(args: argparse.Namespace) -> int:
    with store() as data:
        waiting = [e for e in data["entries"] if e["id"] == args.id and e["status"] == "waiting"]
        if not waiting:
            fail(f"no waiting entry {args.id}; `queue.py list` shows the ids")
        waiting[0].setdefault(OVERRIDE, {"ts": time.time()})
    print(f"override {args.id}: it starts at its next poll while the live guard and the disk allow")
    return 0


def learnings(cfg: dict, signatures: dict[tuple[str, str], dict], kinds: dict[str, dict], rows: list[dict]) -> dict:
    """Args:
        cfg: the config.
        signatures: the signature map of history.learn().
        kinds: the kind map of history.learn().
        rows: the history rows (history.read()).

    Returns:
        kinds: {kind: its learned values (history.kind_stats() with light
        and ram_cap, runs 0 for a kind without rows), slot_limit and
        slot_source (history.slot_limits())}; signatures: one object per
        learned kind and signature with its values; budget_percent,
        ram_cap_percent, load_limits and slot_limits of the config; history:
        the last HISTORY_SHOWN rows by end.
    """
    light, ram_caps = set(cfg.get("light_kinds", [])), cfg.get(history.RAM_CAP, {})
    unknown = history.kind_stats([], cfg["load_limits"])
    return {
        "kinds": {
            kind: {**(kinds.get(kind) or {**unknown, "light": kind in light, "ram_cap": ram_caps.get(kind)}), "slot_limit": limit, "slot_source": source}
            for kind, (limit, source) in limits(cfg, kinds, []).items()
        },
        "signatures": [
            {"kind": kind, "signature": name, **stats}
            for (kind, name), stats in sorted(signatures.items(), key=lambda item: item[0][::-1]) if kind != history.ANY_KIND
        ],
        "budget_percent": cfg["budget_percent"], history.RAM_CAP: ram_caps, "load_limits": cfg["load_limits"], SLOT_LIMITS: caps(cfg),
        "history": sorted(rows, key=lambda row: row["end"])[-HISTORY_SHOWN:],
    }


def cmd_learned(_: argparse.Namespace) -> int:
    cfg = config()
    signatures, kinds = learned(cfg, time.time())
    print(json.dumps(learnings(cfg, signatures, kinds, history.read(HISTORIES)), indent=1))
    return 0


def stored_config() -> dict:
    """Returns:
        The config file as it stands, checked like every reader checks it;
        fail() on a missing, linked, unusable or incomplete file, so a
        change never builds on the SHIPPED fallback.
    """
    if watch.CONFIG.is_symlink():
        fail(f"{watch.CONFIG} is a link; change its target by hand")
    try:
        cfg = watch.load_config()
        checked = None if cfg is None else watch.checked_config(cfg)
    except watch.UNUSABLE as error:
        fail(f"{watch.CONFIG} is unusable ({error}); fix it by hand first")
    if checked is None:
        fail(f"no config at {watch.CONFIG}")
    problem = config_problem(checked)
    if problem is not None:
        fail(problem)
    return checked


def setting_keys(cfg: dict) -> list[str]:
    return [*(f"{section}.{name}" for section, names in SETTINGS.items() for name in names),
            *(f"{section}.{kind}" for section in KIND_SETTINGS for kind in cfg["slot_need_gb"])]


def bound_problem(key: str, value: float) -> str | None:
    """Returns:
        Why value does not fit key beyond config_problem(): a slot limit is
        a whole number, every other setting lies above 0 and a load limit
        percentage at most 100; None when it fits.
    """
    if key.startswith(f"{SLOT_LIMITS}."):
        return None if isinstance(value, int) else f"{key} takes a whole number of slots"
    if value <= 0:
        return f"{key} must lie above 0"
    return f"{key} is a percentage up to 100" if key in PERCENT_KEYS and value > 100 else None


def changed_config(cfg: dict, key: str, text: str) -> dict:
    """Args:
        cfg: the config file's content.
        key: `<section>.<name>`, one of setting_keys().
        text: the new value, a plain decimal number.

    Returns:
        cfg with key set to the number; fail() on an unknown key, a value
        that is no number or one the config check refuses.
    """
    if key not in setting_keys(cfg):
        fail(f"{key} is no setting config set changes; one of {', '.join(setting_keys(cfg))}")
    if not NUMBER.fullmatch(text):
        fail(f"{text!r} is no plain decimal number")
    value = float(text) if "." in text else int(text)
    section, _, name = key.partition(".")
    changed = {**cfg, section: {**cfg.get(section, {}), name: value}}
    problem = config_problem(changed) or bound_problem(key, value)
    if problem is not None:
        fail(problem)
    return changed


def cmd_config(args: argparse.Namespace) -> int:
    cfg = stored_config()
    changed = changed_config(cfg, args.key, args.value)
    mode = stat.S_IMODE(os.lstat(watch.CONFIG).st_mode)
    nofollow.rewrite(watch.CONFIG.parent, watch.CONFIG, json.dumps(changed, indent=2) + "\n", mode)
    print(f"config {args.key} = {args.value}")
    return 0
