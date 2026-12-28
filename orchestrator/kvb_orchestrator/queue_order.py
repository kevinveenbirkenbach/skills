from __future__ import annotations

import json
import math
import re
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .crons import outcome_of
from .records import shown
from .skill_scripts import script_env
from .tasks import QUEUE_SHOWN, TEXT_SHOWN, job_title, prio_of, row_title

QUEUE_SCRIPT = "kvb-org-queue/scripts/queue.py"
ORDER_ARGS = ("list", "--json")
ORDER_SECONDS = 180
LEARNED_SECONDS = 60
ORDER_TIMEOUT = 10
ORDER_LIMIT = 1 << 20
LEARNED_LIMIT = 16 << 20
TRACE_SHOWN = 20
POSITION_SHOWN = 32
CLASSES = ("hotfix", "fix", "feature", "main")
STATUSES = ("waiting", "active")
RESOURCES = ("cpu_percent", "ram_bytes", "disk_bytes")
LEARNED_ARGS = ("learned", "--json")
LEARNED_KEYS = {"kinds": dict, "signatures": list, "budget_percent": dict, "ram_cap_percent": dict, "load_limits": dict, "slot_limits": dict, "history": list}
LEARNED_LAYER_KEYS = {"table": list, "overrides": list}
LEARNED_CONTROL_KEYS = {"strategy": dict, "policy": dict, "policy_bounds": dict, "priority_profiles": list, "priority_ladder": list, "pause": dict, "paused": dict, "swap": dict, "thermal_gate": dict, "late_waits": dict}
PROFILE_MODE = re.compile(r"(?![- ])[A-Za-z0-9 _-]{1,32}(?<! )")
RING_KEYS = {"colour": str, "style": str, "width": int}
SPREAD_KEYS = ("p85_s", "p95_s")
VALUE_FIELDS = ("cpu", "ram", "disk", "slots", "cores_min", "cores_max")
CORE_COUNTS = ("granted", "online")
OVERRIDE_KEYS = ("id", "scope", "repository", "job", "field", "by")
LAYER_NAMES = ("branch", "repository", "subkind", "kind")
ETA_SOURCES = ("own", "own-few", "kind", "all")
TIMING_AMOUNTS = ("enqueued", "granted", "start_eta_s", "run_s")
PRIORITY_ARGS = ("priority", "list", "--json")
PRIORITY_MODES = ("absolute", "flexible", "normal")
RULE_SCOPES = ("agent", "kind", "subkind")


def amount(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value) or value < 0:
        return None
    return float(value)


def text(value: object) -> str:
    return value[:TEXT_SHOWN] if isinstance(value, str) else ""


def position_of(value: object) -> int | str | None:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return value[:POSITION_SHOWN] if isinstance(value, str) and value else None


def steps_of(value: object) -> list[str]:
    return [step[:TEXT_SHOWN] for step in value[:TRACE_SHOWN] if isinstance(step, str)] if isinstance(value, list) else []


def bounded(value: object) -> str | None:
    return value if isinstance(value, str) and len(value) <= TEXT_SHOWN else None


def score_of(value: object) -> float | None:
    return amount(value.get("score") if isinstance(value, dict) else value)


def resources_of(value: dict) -> dict:
    """Returns:
        {cpu_percent, ram_bytes, disk_bytes} of value, each amount() or
        None.
    """
    return {key: amount(value.get(key)) for key in RESOURCES}


def override_of(raw: object) -> dict | None:
    """Returns:
        An override record of queue.py (requirement 270) as the board shows
        it: OVERRIDE_KEYS as bounded texts or None, value an amount(),
        expires an amount() or None for a permanent one; None for anything
        else.
    """
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or amount(raw.get("value")) is None:
        return None
    return {**{key: bounded(raw.get(key)) for key in OVERRIDE_KEYS}, "value": amount(raw["value"]), "expires": amount(raw.get("expires"))}


def learning_of(raw: object) -> dict | None:
    """Returns:
        The learning of a `queue.py list --json` row (requirement 270):
        source one of LAYER_NAMES or None, subkind a bounded text or None,
        cores {granted, online: amount() or None}, values {cpu, ram, disk,
        slots, cores_min, cores_max: {learned, effective: amount() or None,
        override: override_of()}}; None for a row without one.
    """
    if not isinstance(raw, dict) or not isinstance(raw.get("values"), dict):
        return None
    values = {field: raw["values"].get(field) if isinstance(raw["values"].get(field), dict) else {} for field in VALUE_FIELDS}
    counts = raw.get("cores") if isinstance(raw.get("cores"), dict) else {}
    return {
        "source": raw.get("source") if raw.get("source") in LAYER_NAMES else None,
        "subkind": bounded(raw.get("subkind")),
        "cores": {key: amount(counts.get(key)) for key in CORE_COUNTS},
        "values": {field: {"learned": amount(value.get("learned")), "effective": amount(value.get("effective")), "override": override_of(value.get("override"))}
                   for field, value in values.items()},
    }


def timing_of(raw: dict) -> dict:
    """Returns:
        The times of a `queue.py list --json` row (requirement 248): each
        of TIMING_AMOUNTS an amount() or None, eta_source one of
        ETA_SOURCES or None.
    """
    source = raw.get("eta_source")
    return {**{key: amount(raw.get(key)) for key in TIMING_AMOUNTS}, "eta_source": source if source in ETA_SOURCES else None}


def mode_name(raw: object) -> bool:
    return isinstance(raw, str) and (raw in PRIORITY_MODES or bool(PROFILE_MODE.fullmatch(raw)))


def ring_of(raw: object) -> dict | None:
    """Returns:
        A profile's ring {colour, style, width} with each field of its type
        in RING_KEYS, None for anything else (requirement 285 decision 11).
    """
    if not isinstance(raw, dict) or not all(isinstance(raw.get(key), kind) and not isinstance(raw.get(key), bool) for key, kind in RING_KEYS.items()):
        return None
    return {key: raw[key] if kind is int else raw[key][:TEXT_SHOWN] for key, kind in RING_KEYS.items()}


def priority_of(raw: object) -> dict | None:
    """Returns:
        The priority of a `queue.py list --json` row (requirement 285):
        {mode, rule, ring?}, mode a profile name (mode_name()), rule the
        deciding rule as a bounded text ("job" for the job's own mode) or
        None, ring the profile's ring_of() when it names one; None for
        anything else.
    """
    if not isinstance(raw, dict) or not mode_name(raw.get("mode")):
        return None
    ring = ring_of(raw.get("ring"))
    return {"mode": raw["mode"], "rule": bounded(raw.get("rule")), **({"ring": ring} if ring else {})}


def rule_of(raw: object) -> dict | None:
    """Returns:
        One rule of `queue.py priority list --json` (requirement 285):
        {agent, kind, subkind, mode}, each scope a bounded text or None, at
        least one of them a text, mode a profile name (mode_name()); None
        for anything else.
    """
    if not isinstance(raw, dict) or not mode_name(raw.get("mode")):
        return None
    scopes = {scope: bounded(raw.get(scope)) or None for scope in RULE_SCOPES}
    return {**scopes, "mode": raw["mode"]} if any(scopes.values()) else None


def rules_of(stdout: str | None) -> list[dict] | None:
    """Returns:
        rule_of() of every rule `queue.py priority list --json` printed, a
        list or an object holding it under rules, malformed ones dropped;
        None while it printed no such list.
    """
    data = None if stdout is None else parsed(stdout)
    rows = data.get("rules") if isinstance(data, dict) else data
    return [rule for rule in map(rule_of, rows) if rule is not None] if isinstance(rows, list) else None


def queue_job(raw: object) -> dict | None:
    """Args:
        raw: one row of `queue.py list --json`.

    Returns:
        The row as the board shows it, each field of one type and bounded:
        position an int or a word such as run, class one of CLASSES, prio an
        int, wsjf (a number or {"score"}), waited_s and eta_s non-negative
        numbers, status one of STATUSES, each else None; trace at most
        TRACE_SHOWN strings; agent falls back to name; title, job_title(),
        else tasks.row_title() of a hub row or Docker slot (279, 284), only
        when that leaves text, cmd only for a row naming its held
        command (queue.py before 130 names neither); override true only
        for a row queue.py marked overridden; workdir, need_gb and log
        (215) only for a row naming them; moved, the id a `queue.py move`
        placed it before, and needs and free (240), resources_of() each,
        only for a row naming them; jump and barrier, true, only for a row
        queue.py pinned so (265), lane, true, for one that runs in the lane
        for short jobs (454); need_stated, true, for a hub row that states
        its disk need (476); learning (270) only for a row naming it
        (learning_of()); outside_cpu (259), the host CPU outside the
        queue, only for a row naming it as an amount(); timing_of() (248)
        only for a row naming enqueued; priority (285) only for a row
        naming one (priority_of()); p85_s and p95_s (316) only as amount().
        None for a row without a string id.
    """
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not raw["id"]:
        return None
    klass = bounded(raw.get("class"))
    title = job_title(raw.get("title")) or row_title(text(raw.get("cmd")), text(raw.get("task")))
    return {
        "position": position_of(raw.get("position")),
        "id": raw["id"][:TEXT_SHOWN],
        "kind": text(raw.get("kind")),
        "task": bounded(raw.get("task")),
        "session": text(raw.get("session")),
        "agent": text(raw.get("agent", raw.get("name"))),
        **({"title": title} if title else {}),
        **({"cmd": text(raw["cmd"])} if isinstance(raw.get("cmd"), str) else {}),
        "class": klass if klass in CLASSES else None,
        "prio": prio_of(raw),
        "wsjf": score_of(raw.get("wsjf")),
        "waited_s": amount(raw.get("waited_s")),
        "eta_s": amount(raw.get("eta_s")),
        "reason": text(raw.get("reason")),
        "trace": steps_of(raw.get("trace")),
        "status": raw["status"] if raw.get("status") in STATUSES else None,
        "override": raw.get("override") is True,
        **({"workdir": text(raw["workdir"])} if isinstance(raw.get("workdir"), str) else {}),
        **({"need_gb": amount(raw["need_gb"])} if amount(raw.get("need_gb")) is not None else {}),
        **({"log": text(raw["log"])} if isinstance(raw.get("log"), str) and raw["log"] else {}),
        **({"moved": bounded(raw["moved"])} if isinstance(raw.get("moved"), str) else {}),
        **{key: resources_of(raw[key]) for key in ("needs", "free") if isinstance(raw.get(key), dict)},
        **{pin: True for pin in ("jump", "barrier", "lane", "need_stated") if raw.get(pin) is True},
        **({"learning": learning_of(raw["learning"])} if learning_of(raw.get("learning")) is not None else {}),
        **({"outside_cpu": amount(raw["outside_cpu"])} if amount(raw.get("outside_cpu")) is not None else {}),
        **(timing_of(raw) if "enqueued" in raw else {}),
        **({"priority": priority_of(raw["priority"])} if priority_of(raw.get("priority")) is not None else {}),
        **({"ladder_step": raw["ladder_step"]} if isinstance(raw.get("ladder_step"), str) and re.fullmatch(r"[a-z_]{1,16}", raw["ladder_step"]) else {}),
        **({"paused": True} if isinstance(raw.get("pause"), dict) else {}),
        **{key: amount(raw[key]) for key in SPREAD_KEYS if amount(raw.get(key)) is not None},
    }


def lines_of(stdout: str) -> list | None:
    try:
        return [json.loads(line) for line in stdout.splitlines() if line.strip()] or None
    except (ValueError, RecursionError):
        return None


def parsed(stdout: str) -> object:
    try:
        return json.loads(stdout)
    except (ValueError, RecursionError):
        return lines_of(stdout)


def rows_of(stdout: str) -> list | None:
    data = parsed(stdout)
    if isinstance(data, dict):
        data = data.get("entries") if "entries" in data else [data] if "id" in data else None
    return data if isinstance(data, list) else None


def queue_jobs(stdout: str) -> list[dict] | None:
    """Args:
        stdout: what `queue.py list --json` printed: a JSON list of rows,
            an object holding them under entries, or one row object per
            line.

    Returns:
        queue_job() of each row in grant order, each id once, at most
        QUEUE_SHOWN; None when the output holds no such rows.
    """
    rows = rows_of(stdout)
    if rows is None:
        return None
    found: dict[str, dict] = {}
    for job in map(queue_job, rows):
        if job is not None and job["id"] not in found:
            found[job["id"]] = job
    return list(found.values())[:QUEUE_SHOWN]


def live_ids(queue: list[tuple[dict, float]]) -> frozenset[str]:
    return frozenset(shown(entry.get("id")) for entry, _ in queue if outcome_of(entry) is None)


def grant_order(chain: list[tuple[str, bool]], jobs: list[dict] | None) -> list[tuple[str, bool]]:
    """Args:
        chain: queue_chain(), the hub's own grant order.
        jobs: queue_jobs() of the installed queue.py, None without them.

    Returns:
        The chain in queue.py's order: the ids jobs lists in its order, the
        others after them in the chain's; the chain itself without jobs.
    """
    if jobs is None:
        return chain
    place = {job["id"]: index for index, job in enumerate(jobs)}
    return sorted(chain, key=lambda pair: place.get(pair[0], len(place)))


def queue_output(script: Path, args: tuple[str, ...], home: Path, council: Path, limit: int) -> str | None:
    """Returns:
        What the installed queue.py printed for args, run read-only with
        script_env(); None when it fails, overruns ORDER_TIMEOUT or prints
        more than limit bytes (ORDER_LIMIT, LEARNED_LIMIT for the learned
        view, which carries every kind's and signature's history).
    """
    try:
        done = subprocess.run(
            [sys.executable, str(script), *args],
            capture_output=True,
            timeout=ORDER_TIMEOUT,
            env=script_env(home, council),
            stdin=subprocess.DEVNULL,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0 or len(done.stdout) > limit:
        return None
    return done.stdout.decode("utf-8", errors="replace")


def learned_of(stdout: str | None) -> dict | None:
    """Returns:
        What `queue.py learned --json` printed when it is an object holding
        every key of LEARNED_KEYS with its type, else None; with each key
        of LEARNED_LAYER_KEYS (requirement 270) and LEARNED_CONTROL_KEYS
        (the strategy, policy, profiles, ladder, pause, swap, thermal gate and
        late jobs of 334, 285, 335, 322, 327, 410 and 454) it holds with its type; paused is
        None while the queue runs.
    """
    data = None if stdout is None else parsed(stdout)
    if not isinstance(data, dict) or not all(isinstance(data.get(key), kind) for key, kind in LEARNED_KEYS.items()):
        return None
    extra = {**LEARNED_LAYER_KEYS, **LEARNED_CONTROL_KEYS}
    return ({key: data[key] for key in LEARNED_KEYS} | {key: data[key] for key, kind in extra.items() if isinstance(data.get(key), kind)}
            | ({"paused": None} if "paused" in data and data["paused"] is None else {}))


def refresh(lock: threading.Lock, run: Callable[..., None], *args: object) -> threading.Thread | None:
    """Args:
        lock: a lock the caller holds; run releases it.
        run: what a background thread runs with args.

    Returns:
        The started thread; None, with lock released, when none starts.
    """
    try:
        thread = threading.Thread(target=run, args=args, daemon=True)
        thread.start()
    except RuntimeError:
        lock.release()
        return None
    return thread


@dataclass
class QueueOrder:
    script: Path
    council: Path
    home: Path
    lock: threading.Lock = field(default_factory=threading.Lock)
    cached: list[dict] | None = None
    live: frozenset[str] | None = None
    at: float = 0.0
    dirty: bool = False
    learned_lock: threading.Lock = field(default_factory=threading.Lock)
    learned_read: tuple[Path, float, dict] | None = None
    learned_refresh: threading.Thread | None = None
    order_refresh: threading.Thread | None = None

    def stale(self) -> None:
        self.dirty = True
        self.learned_read = None

    def run(self) -> list[dict] | None:
        stdout = queue_output(self.script, ORDER_ARGS, self.home, self.council, ORDER_LIMIT)
        return None if stdout is None else queue_jobs(stdout)

    def learned(self, now: float) -> dict:
        """Args:
            now: epoch seconds.

        Returns:
            {"learned": learned_of() of a `queue.py learned --json` run,
            "priority": rules_of() of a `queue.py priority list --json` run
            (requirement 285)}, each None while the installed queue.py
            prints none; the hub never writes the queue config, the host
            runner does (`queue.py config set`, `queue.py priority set`).
            One pair of runs serves every caller for LEARNED_SECONDS, until
            stale() or another script; then callers meeting a run wait for
            it. Past LEARNED_SECONDS every caller gets the view read before
            at once while one background pair of runs reads the next.
        """
        read = self.learned_read
        if read is not None and read[0] == self.script:
            if not 0 <= now - read[1] < LEARNED_SECONDS and self.learned_lock.acquire(blocking=False):
                self.learned_refresh = refresh(self.learned_lock, self.learned_again, read, now)
            return read[2]
        with self.learned_lock:
            read = self.learned_read
            if read is not None and read[0] == self.script and 0 <= now - read[1] < LEARNED_SECONDS:
                return read[2]
            view = self.learned_view(self.script)
            self.learned_read = (self.script, now, view)
            return view

    def learned_view(self, script: Path) -> dict:
        return {"learned": learned_of(queue_output(script, LEARNED_ARGS, self.home, self.council, LEARNED_LIMIT)),
                "priority": rules_of(queue_output(script, PRIORITY_ARGS, self.home, self.council, ORDER_LIMIT))}

    def learned_again(self, read: tuple[Path, float, dict], now: float) -> None:
        """Args:
            read: the learned_read this run replaces; a stale() or another
                run that replaced it meanwhile keeps its own.
            now: the epoch seconds the run is stamped with.
        """
        try:
            view = self.learned_view(read[0])
            if self.learned_read is read:
                self.learned_read = (read[0], now, view)
        finally:
            self.learned_lock.release()

    def get(self, live: frozenset[str], now: float) -> list[dict] | None:
        """Args:
            live: live_ids() of the queue entries the hub reads.
            now: epoch seconds.

        Returns:
            [] while no entry is live, without a run. Else queue_jobs() of a
            `queue.py list --json` run, run again once ORDER_SECONDS passed,
            the live ids changed or stale() dropped the rows; while another
            request runs it, the rows
            read before. Past ORDER_SECONDS or for other live ids the rows
            read before come at once while a background run reads the next;
            only the first read and the one after stale() wait for their run.
            None while the installed queue.py lists no JSON,
            fails or overruns ORDER_TIMEOUT, so the board keeps the hub's own
            order and the page says why.
        """
        if not live:
            return []
        if self.live is not None and not self.dirty:
            self.revalidate(live, now)
            return self.cached
        if not self.lock.acquire(blocking=False):
            return self.cached
        try:
            if self.dirty or live != self.live or now - self.at >= ORDER_SECONDS:
                self.dirty = False
                self.cached, self.live, self.at = self.run(), live, now
            return self.cached
        finally:
            self.lock.release()

    def revalidate(self, live: frozenset[str], now: float) -> None:
        """Args:
            live: live_ids() of the queue entries the hub reads.
            now: epoch seconds.
        """
        if (live != self.live or now - self.at >= ORDER_SECONDS) and self.lock.acquire(blocking=False):
            self.order_refresh = refresh(self.lock, self.get_again, live, now)

    def get_again(self, live: frozenset[str], now: float) -> None:
        """Args:
            live: the live ids the run reads for.
            now: the epoch seconds the run is stamped with.
        """
        try:
            self.cached, self.live, self.at = self.run(), live, now
        finally:
            self.lock.release()
