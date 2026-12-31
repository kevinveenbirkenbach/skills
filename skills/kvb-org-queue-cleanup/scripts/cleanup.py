#!/usr/bin/env python3
"""Delete the kvb-org-queue jobs whose hold lock no living process holds, announced by a pan-pan and a security.

Usage:
    cleanup.py run --window SECONDS
    cleanup.py status [--json]
    cleanup.py request

Environment:
    AGENTS_COUNCIL_ROOT, XDG_STATE_HOME, HOME: the council root the
        kvb-org-organize councilroot.py resolves. Agents append their
        requests to <root>/queue-cleanup.request, which
        kvb-org-queue-cleanup.path watches below %S/agents-shared only. The
        round lives in the host-only root (councilroot.py durable), which only
        the host can write, in queue-cleanup.json under queue-cleanup.lock,
        written by run alone.
    CLAUDE_CODE_SESSION_ID: run refuses to start while it is set.

Args:
    run: one round. It first drops the rows of both queue histories (the
        agents' and the host-only copy) that ended over the kvb-org-queue
        history.py WINDOW_SECONDS ago, then is accountable to the live holder
        of the council office chair; without one it deletes no job. --window: seconds of each
        window, at least WINDOW_FLOOR (the service passes 900). It refuses
        unless it can write the host state. A job is a waiting or active
        entry with a string id, status, kind and lock; every other entry
        stays and counts as malformed. A job is dead when no line of
        /proc/locks, whatever its type, pid or blocked state, names the
        device and inode of <root>/holds/<lock>.lock and a flock on it
        would not block, or when that file is gone. Nothing is dead while
        /proc/locks cannot be read, holds a line without exactly one device
        and inode, or misses the shared flock the round holds on
        <root>/holds while it reads them; nor is a job whose lock file
        cannot be opened, is no regular file with one link, or changed more
        than CREATED_SECONDS away from the time in its tag.
        Without a dead job it sends nothing. Else a pan-pan names the dead
        jobs and counts the others; the window starts once it is sent and
        ends once both the wall clock and the monotonic clock have run
        --window seconds. A security then names the round's jobs still dead
        and every job held by a living process, and a second window starts
        once it is sent. Each job of the round still queued under the same
        id and lock tag and still dead at the end, judged under the queue
        lock, leaves the queue; nothing is signalled and no stop is written.
        A refused alarm part, radio silence on any poll, a gap above DEAD_SECONDS between the
        round's own last beat and the end of a poll's sleep or the moment
        the delete holds the queue lock, a newer round in the host state, or
        radio silence or a vacant or stale chair before the delete ends the
        round at once without deleting; it is recorded stopped. Any other
        error after the claim, a queue store gone invalid included, records
        phase stopped, deletes nothing more, posts one line to the chair and
        exits FAILED. The result goes by post to the chair and into task
        queue-cleanup of the kvb-org-rasci register. Every row it sends comes from the station queue-cleanup, in
        the radio's untrusted.parts(); a part the radio refuses ends that row, its reason on stderr.
    status: the open round's phase and deadline, then one line per job it
        judged: id, status, kind and delete for a dead one, id and held or
        unclear for the others; without an open round the last result.
        --json prints timing.status() instead.
    request: append a line to the request file in place, so
        kvb-org-queue-cleanup.path starts a round outside the sandbox;
        refused while a round runs and for SPACING_SECONDS after one ended.

Exit codes:
    0 done, 1 run failed after its claim, 2 usage error, run inside an agent
    session, with a window below WINDOW_FLOOR or without write access to the
    host state, request without the installed path unit, during a round or
    within SPACING_SECONDS after one, a council root that watch.py refuses;
    run: 3 while another round runs.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import importlib.util
import json
import os
import sys
import time
from pathlib import Path
from types import ModuleType, TracebackType
from typing import NoReturn, Protocol

SKILLS = Path(__file__).resolve().parents[2]
SELF = Path(__file__).resolve()
STATION = "queue-cleanup"
TASK = "queue-cleanup"
WORKER = "systemd kvb-org-queue-cleanup"
OBJECTIVE = "Delete the queue jobs no living process holds"
WINDOW_FLOOR = 900
POLL_SECONDS = 5
OPEN = ("need", "warn")
RUNNING = 3
FAILED = 1
UNIT = Path.home() / ".config" / "systemd" / "user" / "kvb-org-queue-cleanup.path"


class Clock(Protocol):
    def time(self) -> float: ...

    def monotonic(self) -> float: ...

    def sleep(self, seconds: float) -> None: ...


class Superseded(Exception):
    pass


def script(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_queue_cleanup_{name}", path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


queue = script("queue", SKILLS / "kvb-org-queue" / "scripts" / "queue.py")
radio = script("radio", SKILLS / "kvb-org-radio" / "scripts" / "radio.py")
rasci = script("rasci", SKILLS / "kvb-org-rasci" / "scripts" / "rasci.py")
timing, locks, trimming, announcing = (script(name, SELF.with_name(f"{name}.py")) for name in ("timing", "locks", "trimming", "announcing"))
DEAD_SECONDS, SPACING_SECONDS, busy = timing.DEAD_SECONDS, timing.SPACING_SECONDS, timing.busy
DEAD, HELD, UNCLEAR = locks.DEAD, locks.HELD, locks.UNCLEAR
watch, nofollow = queue.watch, queue.nofollow
REQUEST = watch.ROOT / "queue-cleanup.request"
STATE = watch.KEPT / "queue-cleanup.json"
STATE_LOCK = watch.KEPT / "queue-cleanup.lock"


def fail(message: str) -> NoReturn:
    print(f"queue-cleanup: {message}", file=sys.stderr)
    sys.exit(2)


def host_state() -> dict:
    try:
        data = json.loads(nofollow.read_text(watch.KEPT, STATE))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save(state: dict) -> None:
    nofollow.replace(watch.KEPT, STATE, json.dumps(state, indent=1), 0o600)


def publish(state: dict) -> None:
    with nofollow.locked(watch.KEPT, STATE_LOCK, 0o600, None):
        if host_state().get("start") != state["start"]:
            raise Superseded
        save(state)


def alive(state: dict, now: float) -> bool:
    return state.get("phase") in OPEN and now - state["beat"] <= DEAD_SECONDS


def stalled(state: dict, now: float) -> str | None:
    gap = now - state["beat"]
    return f"the round stalled for {gap:.0f} s" if gap > DEAD_SECONDS else None


def top_chair() -> tuple[str | None, str]:
    """Returns:
        (session, name) of the live holder of the council office chair, else
        (None, why no one is accountable).
    """
    council = radio.council()
    claim = council.read_claim(council.ROOT / "chair")
    if claim is None:
        return None, "the council office chair is vacant"
    if council.is_stale(claim, council.live_sessions()):
        return None, f"the chair {radio.untrusted.name(claim.get('name') or claim['session'])} is stale"
    return claim["session"], radio.name_of(claim["session"])


def hushed() -> str | None:
    active = radio.silence()
    return None if active is None else f"radio silence by {radio.untrusted.name(active.get('by'))} holds"


def send(cls: str, to: list[str], text: str) -> str | None:
    for part in radio.untrusted.parts(text):
        try:
            radio.transmit(radio.Message(cls, to, part, []), STATION, True, None)
        except SystemExit:
            return f"the radio refused the {cls}"
    return None


def idents(entries: list[dict]) -> list[str]:
    return [entry["id"] for entry in entries]


def standing(state: dict) -> list[dict]:
    """Returns:
        The round's jobs still queued under their lock tag and dead; state
        takes the ids of the queue's held and unclear jobs.
    """
    groups, _ = locks.snapshot(queue)
    state.update(held=idents(groups[HELD]), unclear=idents(groups[UNCLEAR]))
    dead = pairs(groups[DEAD])
    return [job for job in state["jobs"] if (job["id"], job["lock"]) in dead]


def host_writable() -> bool:
    try:
        watch.KEPT.mkdir(mode=0o700, parents=True, exist_ok=True)
        with nofollow.locked(watch.KEPT, STATE_LOCK, 0o600, None):
            return True
    except OSError:
        return False


def pairs(jobs: list[dict]) -> set[tuple[str, str]]:
    return {(job["id"], job["lock"]) for job in jobs}


def cancel(state: dict, doomed: list[dict], clock: Clock) -> dict[str, list[str]] | str:
    """Returns:
        The stall found once the queue lock is held, and nothing deleted;
        else the ids of the round's jobs still queued under the same lock tag
        by outcome: deleted (dead and among doomed, out of the queue), else
        left alone.
    """
    named, chosen = pairs(state["jobs"]), pairs(doomed)
    with queue.store() as data:
        problem = stalled(state, clock.time())
        if problem is not None:
            return problem
        publish(state)
        mine = [entry for entry in data["entries"] if locks.sound(entry) and (entry["id"], entry["lock"]) in named]
        groups = locks.judge(queue, mine)
        gone = [entry for entry in groups[DEAD] if (entry["id"], entry["lock"]) in chosen]
        data["entries"] = [entry for entry in data["entries"] if entry not in gone]
        for entry in gone:
            queue.drop_log(entry)
    return outcome(groups, gone)


def outcome(groups: dict[str, list[dict]], gone: list[dict]) -> dict[str, list[str]]:
    found = {"deleted": idents(gone), "held by a living process, not deleted": idents(groups[HELD]),
             "unclear, not deleted": idents(groups[UNCLEAR]),
             "not deleted, alive at the security": [entry["id"] for entry in groups[DEAD] if entry not in gone]}
    return {word: ids for word, ids in found.items() if ids or word == "deleted"}


def alarm(state: dict, phase: str, clock: Clock) -> str | None:
    """Args:
        state: the round; its deadline moves to the window's end.
        phase: need (pan-pan) or warn (security).
        clock: time, monotonic and sleep.

    Returns:
        Why the round must stop (the radio refused the alarm, radio silence
        or a stall on a poll), else None once the window has run on both
        clocks.
    """
    cls, text = announcing.ALARMS[phase]
    window = state["window"]
    state.update(phase=phase, deadline=clock.time() + window, beat=clock.time())
    publish(state)
    refused = send(cls, [], text(radio, state))
    if refused is not None:
        return refused
    wall, mono = clock.time(), clock.monotonic()
    state.update(deadline=wall + window, beat=wall)
    publish(state)
    while True:
        problem = hushed()
        left = max(wall + window - clock.time(), mono + window - clock.monotonic())
        if problem is not None or left <= 0:
            return problem
        clock.sleep(min(POLL_SECONDS, left))
        problem = stalled(state, clock.time())
        if problem is not None:
            return problem
        state["beat"] = clock.time()
        publish(state)


def stamp(ts: float) -> str:
    return datetime.datetime.fromtimestamp(ts, datetime.UTC).isoformat(timespec="seconds")


def register(state: dict, status: str) -> None:
    try:
        with rasci.database() as tasks:
            entry = tasks.setdefault(TASK, {"roles": {}})
            entry.update(
                objective=OBJECTIVE, description=state["result"], worker=WORKER, status=status,
                roles={state["chair"]: "A", WORKER: "R"}, start=stamp(state["start"]), end=stamp(state["end"]),
            )
    except (OSError, SystemExit) as error:
        print(f"queue-cleanup: the round is missing from the rasci register ({error})", file=sys.stderr)


def finish(state: dict, named: dict[str, list[str]], status: str) -> int:
    handled = {job_id for ids in named.values() for job_id in ids}
    outcome = {**named, "left the queue": [job["id"] for job in state["jobs"] if job["id"] not in handled]}
    result = f"queue cleanup {state['round']}: " + "; ".join(f"{word} {', '.join(ids) or 'none'}" for word, ids in outcome.items())
    state.update(phase="done", result=result, end=time.time())
    publish(state)
    counts = "; ".join(f"{word} {len(ids)}" for word, ids in outcome.items())
    send("post", [state["chair"]], f"queue cleanup {state['round']}: {counts}; {announcing.STATUS} lists the ids")
    register(state, status)
    print(result)
    return 0


def halt(state: dict, problem: str) -> int:
    return finish(state, {f"not deleted, {problem}": idents(state["jobs"])}, "stopped")


class Lost(contextlib.AbstractContextManager):
    """Returns:
        A block whose Exception ends the block alone and is kept in errors.
    """

    def __init__(self) -> None:
        self.errors: list[str] = []

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None) -> bool:
        if isinstance(error, Exception):
            self.errors.append(repr(error))
        return isinstance(error, Exception)


def abort(state: dict, error: BaseException) -> int:
    why = f"queue cleanup {state['round']}: the round failed ({type(error).__name__}); nothing more is deleted"
    state.update(phase="stopped", result=why, end=time.time())
    lost = Lost()
    with lost:
        publish(state)
    with lost:
        send("post", [state["chair"]], why)
    with lost:
        register(state, "stopped")
    print(f"queue-cleanup: {why}: {error!r}" + "".join(f"; not told everywhere: {one}" for one in lost.errors), file=sys.stderr)
    return FAILED


def claim(state: dict) -> bool:
    with nofollow.locked(watch.KEPT, STATE_LOCK, 0o600, None):
        if busy(host_state(), state["start"]):
            return False
        save(state)
    return True


def run_round(window: float, clock: Clock) -> int:
    """Args:
        window: seconds each of the two windows lasts.
        clock: time, monotonic and sleep; the time module outside tests.

    Returns:
        The exit code.
    """
    trimming.trim_histories(queue, clock.time())
    trimming.trim_logs(queue, clock.time())
    session, chair = top_chair()
    if session is None:
        print(f"queue-cleanup: {chair}; no one is accountable, nothing is deleted")
        return 0
    groups, malformed = locks.snapshot(queue)
    if not groups[DEAD]:
        print(f"queue-cleanup: no queue job without a living lock holder ({len(groups[HELD])} held, "
              f"{len(groups[UNCLEAR])} unclear, {malformed} malformed); nothing sent")
        return 0
    now = clock.time()
    state = {
        "round": radio.clock(now), "start": now, "beat": now, "phase": "need", "deadline": now + window,
        "window": window, "chair": chair, "malformed": malformed, "held": idents(groups[HELD]),
        "unclear": idents(groups[UNCLEAR]),
        "jobs": [{field: job[field] for field in ("id", "lock", "status", "kind")} for job in groups[DEAD]],
    }
    if not claim(state):
        print("queue-cleanup: another round runs; status shows it", file=sys.stderr)
        return RUNNING
    try:
        return proceed(state, clock)
    except Superseded:
        print("queue-cleanup: a newer round took over this one; nothing more is deleted", file=sys.stderr)
        return 0
    except (Exception, SystemExit) as error:  # noqa: BLE001
        return abort(state, error)


def proceed(state: dict, clock: Clock) -> int:
    problem = hushed()
    if problem is None:
        problem = alarm(state, "need", clock)
    if problem is not None:
        return halt(state, problem)
    state.update(phase="warn", beat=clock.time())
    publish(state)
    doomed = standing(state)
    if not doomed:
        return close(state, doomed, clock)
    state["delete"] = idents(doomed)
    problem = alarm(state, "warn", clock)
    if problem is not None:
        return halt(state, problem)
    state.update(phase="closing", beat=clock.time())
    publish(state)
    return close(state, doomed, clock)


def close(state: dict, doomed: list[dict], clock: Clock) -> int:
    session, chair = top_chair()
    if session is not None:
        state["chair"] = chair
    problem = chair if session is None else hushed() or stalled(state, clock.time())
    if problem is not None and doomed:
        return halt(state, problem)
    found = cancel(state, doomed, clock)
    return halt(state, found) if isinstance(found, str) else finish(state, found, "done")


def cmd_status(args: argparse.Namespace) -> int:
    state = host_state()
    if args.json:
        print(json.dumps(timing.status(state, time.time())))
        return 0
    if not alive(state, time.time()):
        print(f"no open round; last: {state['result']}" if "result" in state else "no open round")
        return 0
    print(f"round {state['round']} {state['phase']} until {radio.clock(state['deadline'])}")
    for job in state["jobs"]:
        print(f"{job['id']} {job['status']} {job['kind']} delete")
    for verdict in (HELD, UNCLEAR):
        for job_id in state[verdict]:
            print(f"{job_id} {verdict}")
    return 0


def cmd_request(_: argparse.Namespace) -> int:
    if not UNIT.is_file():
        fail(f"{UNIT} is missing, so no round would start; make install enables it")
    state, now = host_state(), time.time()
    if busy(state, now):
        fail(f"round {state['round']} runs; status shows it")
    if (again := timing.next_request(state, now)) > now:
        fail(f"the last round ended at {radio.clock(state['end'])}; request again from {radio.clock(again)}")
    nofollow.append(watch.ROOT, REQUEST, f"{now}\n", 0o600)
    print(f"requested a queue-cleanup round through {REQUEST}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    if os.environ.get("CLAUDE_CODE_SESSION_ID"):
        fail("run starts from kvb-org-queue-cleanup.service, never in an agent session; agents use request")
    if args.window < WINDOW_FLOOR:
        fail(f"--window must be at least {WINDOW_FLOOR} seconds")
    if not host_writable():
        fail(f"cannot write {watch.KEPT}; run starts outside the sandbox only")
    return run_round(args.window, time)


def cli() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run")
    run.add_argument("--window", type=float, required=True)
    status = sub.add_parser("status")
    status.add_argument("--json", action="store_true")
    sub.add_parser("request")
    return parser


def main(argv: list[str]) -> int:
    args = cli().parse_args(argv)
    refused = watch.guard_root(hook=False)
    if refused is not None:
        return refused
    return {"run": cmd_run, "status": cmd_status, "request": cmd_request}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
