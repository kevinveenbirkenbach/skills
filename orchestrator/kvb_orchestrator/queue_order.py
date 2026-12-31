from __future__ import annotations

import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .crons import outcome_of
from .queuelist.kept import KeptRows
from .queuelist.rows import parsed, queue_jobs, rules_of
from .records import shown
from .skill_scripts import script_env

QUEUE_SCRIPT = "kvb-org-queue/scripts/queue.py"
ORDER_ARGS = ("list", "--json")
ORDER_SECONDS = 180
LEARNED_SECONDS = 60
ORDER_TIMEOUT = 10
ORDER_LIMIT = 1 << 20
LEARNED_LIMIT = 16 << 20
LEARNED_ARGS = ("learned", "--json")
LEARNED_KEYS = {"kinds": dict, "signatures": list, "budget_percent": dict, "ram_cap_percent": dict, "load_limits": dict, "slot_limits": dict, "history": list}
LEARNED_LAYER_KEYS = {"table": list, "overrides": list}
LEARNED_CONTROL_KEYS = {"strategy": dict, "policy": dict, "policy_bounds": dict, "priority_profiles": list, "priority_ladder": list, "pause": dict, "paused": dict, "swap": dict, "thermal_gate": dict, "late_waits": dict}
PRIORITY_ARGS = ("priority", "list", "--json")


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
    kept: KeptRows = field(default_factory=KeptRows)
    live: frozenset[str] | None = None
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
            A run that lists no JSON, fails or overruns ORDER_TIMEOUT is
            tried again after ORDER_AGAIN; until one lists rows again, those
            of the rows read before whose job is still live come, and
            kept.since() says how old they are. None without any, so the
            board keeps the hub's own order and the page says why.
        """
        if not live:
            return []
        if self.live is not None and not self.dirty:
            self.revalidate(live, now)
            return self.kept.of(live)
        if not self.lock.acquire(blocking=False):
            return self.kept.of(live)
        try:
            if self.dirty or live != self.live or self.kept.due(now, ORDER_SECONDS):
                self.dirty = False
                self.kept.take(self.script, self.run(), now)
                self.live = live
            return self.kept.of(live)
        finally:
            self.lock.release()

    def revalidate(self, live: frozenset[str], now: float) -> None:
        """Args:
            live: live_ids() of the queue entries the hub reads.
            now: epoch seconds.
        """
        if (live != self.live or self.kept.due(now, ORDER_SECONDS)) and self.lock.acquire(blocking=False):
            self.order_refresh = refresh(self.lock, self.get_again, live, now)

    def get_again(self, live: frozenset[str], now: float) -> None:
        """Args:
            live: the live ids the run reads for.
            now: the epoch seconds the run is stamped with.
        """
        try:
            self.kept.take(self.script, self.run(), now)
            self.live = live
        finally:
            self.lock.release()
