from __future__ import annotations

import contextlib
import json
import os
import stat
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass

from kvbq_common import (
    CLEANUP,
    ESCALATION,
    EXE,
    GRANTED,
    IDLE_SECONDS,
    PREFIX,
    RADIO,
    RADIO_SECONDS,
    STALL,
    STEPS,
    TEXT,
    Disk,
    nofollow,
    shortlane,
    watch,
)
from kvbq_disk import floor_reason

STALL_KEYS = frozenset({"grant", "since", "seen", "fired"})


def idled(stall: dict, grant: float | None, since: float, idle: float) -> bool:
    """Args:
        stall: the stored STALL, {} for none.
        grant: epoch seconds of the last grant on the host, None for none.
        since: epoch seconds the oldest polling waiting entry was enqueued.
        idle: policy.idle_minutes in seconds.

    Returns:
        Whether stall, stored for this very grant, last advanced more than
        idle before since: the queue stood idle meanwhile, so it counts as
        none.
    """
    return stall.get("grant") == grant and STALL_KEYS <= stall.keys() and since - stall["seen"] > idle


def escalate(stall: dict, grant: float | None, since: float, hotfix: bool, now: float) -> tuple[dict, str | None]:
    """Args:
        stall: the stored STALL, {} for none or an idled() one; one stored
            for another grant counts as none, so a grant or an idle queue
            resets it, and nothing else: a restart, rejoin, cancel or new
            hold keeps its clock.
        grant: epoch seconds of the last grant on the host, None for none.
        since: epoch seconds the oldest polling waiting entry was enqueued;
            a new stall's clock starts at the later of grant and since.
        hotfix: whether a hotfix job runs ahead of the head outside the
            lane for short jobs; the clock stands still while one does.
        now: epoch seconds.

    Returns:
        (the stall to store, the ESCALATION step to fire now or None). Each
        step fires once per stall; steps the clock passed unseen are marked
        fired with the last of them, which alone fires.
    """
    if stall.get("grant") != grant or not STALL_KEYS <= stall.keys():
        stall = {"grant": grant, "since": since if grant is None else max(grant, since), "seen": now, "fired": []}
    start = now if hotfix else stall["since"]
    due = [step for minutes, step, _ in ESCALATION if now - start >= minutes * 60 and step not in stall["fired"]]
    return {**stall, "since": start, "seen": now, "fired": [*stall["fired"], *due]}, due[-1] if due else None


def cleanup_due(state: dict, head: str, disk: bool, now: float) -> tuple[dict, bool]:
    """Returns:
        (the CLEANUP to store: the stored one while head stays the head,
        whatever grants pass beside it, else a new one for head; whether to
        start the low-risk cleanup now, once per head, when disk alone
        blocks it).
    """
    if state.get("head") != head:
        state = {"head": head, "cleaned": False, "cleaned_at": None, "settled": False, "noticed": False}
    if disk and not state["cleaned"]:
        return {**state, "cleaned": True, "cleaned_at": now}, True
    return state, False


def settle(stall: dict, outcome: Callable[[], tuple[bool, list[tuple[float, str]]]],
           short: bool) -> tuple[dict, str | None, bool]:
    """Args:
        stall: the CLEANUP cleanup_due() returned.
        outcome: () -> (whether a cleanup holds the watch.py cleanup lock,
            the cleanup alerts as (epoch seconds, text)); called only while
            the head's cleanup has started and not yet settled.
        short: whether disk alone still blocks the head.

    Returns:
        (the CLEANUP to store, the line to log once the cleanup has ended
        (its newest report since it started, or that it left none), whether
        to send the notice now); both come once per head.
    """
    log = None
    if stall["cleaned"] and not stall["settled"]:
        cleaning, reports = outcome()
        if cleaning:
            return stall, None, False
        texts = [text for at, text in reports if at >= stall["cleaned_at"]]
        log = f"low-risk cleanup: {texts[-1]}" if texts else "low-risk cleanup ended without a report"
        stall = {**stall, "settled": True}
    notice = stall["settled"] and short and not stall["noticed"]
    return {**stall, "noticed": stall["noticed"] or notice}, log, notice


def cleanup_outcome(now: float) -> tuple[bool, list[tuple[float, str]]]:
    """Returns:
        (whether a watch.py cleanup holds its lock, younger than LOCK_TTL,
        at now; the cleanup alerts of watch.py as (epoch seconds, text),
        none while it does or when the file is unreadable).
    """
    if cleanup_locked(now):
        return True, []
    try:
        rows = [json.loads(line) for _, line in watch.history_rows(nofollow.read_text(watch.ROOT, watch.ALERTS))]
    except OSError:
        return False, []
    return False, [
        (row["id"] / 1e9, row["text"]) for row in rows
        if row.get("stage") == "cleanup" and isinstance(row["id"], int) and isinstance(row.get("text"), str)
    ]


def cleanup_locked(now: float) -> bool:
    try:
        held = os.lstat(watch.ROOT / watch.CLEANUP_LOCK)
    except OSError:
        return False
    return stat.S_ISDIR(held.st_mode) and now - held.st_mtime <= watch.LOCK_TTL


@dataclass(frozen=True)
class DiskState:
    """Args:
        floor: GB every grant must leave free.
        free_gb: free disk in GB.
        outcome: () -> cleanup_outcome() of now.
        now: epoch seconds.
    """

    floor: float
    free_gb: float
    outcome: Callable[[], tuple[bool, list[tuple[float, str]]]]
    now: float


@dataclass(frozen=True)
class StalledHead:
    """Args:
        entry: the entry stall_head() names.
        reason: its verdict, None never.
    """

    entry: dict
    reason: str


def stall_head(order: list[dict], verdicts: dict[str, str | None]) -> dict | None:
    """Returns:
        The first entry of order a Disk holds back while another fits, else
        the first of order while none fits; None for none.
    """
    if None in verdicts.values():
        return next((e for e in order if isinstance(verdicts[e["id"]], Disk)), None)
    return next(iter(order), None)


def stalled(data: dict, order: list[dict], verdicts: dict[str, str | None],
            disk: DiskState, idle: float = IDLE_SECONDS) -> tuple[list[tuple[str, list[str]]], bool, str | None]:
    """Args:
        idle: policy.idle_minutes in seconds (idled()).

    Returns:
        ([(label, radio.py argv)] to send: the ESCALATION step due, then
        the notice that the head cannot fit after the cleanup; whether to
        start the cleanup; the line to log about the cleanup, else None).
    """
    entry = stall_head(order, verdicts)
    if entry is None:
        return [], False, None
    head = StalledHead(entry, verdicts[entry["id"]])
    short = isinstance(head.reason, Disk)
    sends = [] if None in verdicts.values() else escalation_sends(data, order, head, disk.now, idle)
    state, clean = cleanup_due(data.get(CLEANUP) or {}, entry["id"], short, disk.now)
    log = None
    if not clean:
        state, log, notice = settle(state, disk.outcome, short)
        sends += notice_sends(head, disk) if notice else []
    data[CLEANUP] = state
    return sends, clean, log


def last_grant(data: dict, active: list[dict]) -> float | None:
    """Returns:
        Epoch seconds of the last grant on the host, the stored one or that
        of an active entry outside the lane for short jobs, whose starts end
        no stall; None for none.
    """
    grants = [*([data[GRANTED]] if GRANTED in data else []), *(e["granted"] for e in active if shortlane.LANE not in e)]
    return max(grants) if grants else None


def escalation_sends(data: dict, order: list[dict], head: StalledHead, now: float, idle: float) -> list[tuple[str, list[str]]]:
    """Returns:
        The radio send of the ESCALATION step escalate() fires now for the
        stalled head after idle seconds without a grant, else none; the
        stall lands in data.
    """
    active = [e for e in data["entries"] if e["status"] == "active"]
    grant, since = last_grant(data, active), min(e["enqueued"] for e in order)
    stall = data.get(STALL) or {}
    data[STALL], step = escalate(
        {} if idled(stall, grant, since, idle) else stall, grant, since, any(e["hotfix"] for e in active if shortlane.LANE not in e), now,
    )
    entry = head.entry
    return [] if step is None else [(f"escalated {step}", radio_words(step, (
        f"{PREFIX}no grant for {STEPS[step][0]} min; head {entry['id']} ({entry['kind']}, {entry['task']}) waits: {head.reason}"
    )))]


def notice_sends(head: StalledHead, disk: DiskState) -> list[tuple[str, list[str]]]:
    entry = head.entry
    reach = max(disk.free_gb - disk.floor, 0) if head.reason == floor_reason(entry["need_gb"], disk.floor) else 0
    return [("noticed that the head cannot fit", radio_words("post", (
        f"{PREFIX}head {entry['id']} needs {entry['need_gb']:g} GB, max reachable {reach:.0f} GB "
        f"after cleanup ({head.reason}); operator cleanup needed"
    )))]


def stall_logs(data: dict, order: list[dict], verdicts: dict[str, str | None], disk: DiskState,
               idle: float = IDLE_SECONDS) -> tuple[list, list[str], bool]:
    """Returns:
        (the radio sends of stalled() after idle seconds without a grant,
        the line to log about the cleanup, whether to start the cleanup);
        the caller starts it (cleaned()) once the pass is stored.
    """
    sends, clean, log = stalled(data, order, verdicts, disk, idle)
    return sends, [] if log is None else [log], clean


def radio_words(step: str, text: str) -> list[str]:
    return [text if word == TEXT else word for word in STEPS[step][1]]


def cleaned(state: dict) -> tuple[dict, str]:
    """Returns:
        (the CLEANUP state, settled when the cleanup did not start, so no
        report is awaited; the line to log).
    """
    try:
        watch.spawn_cleanup("--full")
    except OSError as error:
        return {**state, "settled": True}, f"low-risk cleanup did not start: {error}"
    return state, "disk alone blocks the head; low-risk cleanup started"


def sent(words: list[str], session: str, env: dict[str, str]) -> int | Exception:
    """Args:
        words: the radio.py argv of one send.
        session: the session that sends it.
        env: the environment of radio.py; its CLAUDE_CODE_SESSION_ID sends
            the row in place of session.

    Returns:
        The exit code of radio.py, or why it did not run to its end.
    """
    try:
        return subprocess.run(
            [EXE, str(RADIO), *words, "--session", session], stdin=subprocess.DEVNULL, capture_output=True,
            timeout=RADIO_SECONDS, check=False, env=env,
        ).returncode
    except (OSError, subprocess.TimeoutExpired) as error:
        return error


def act(sends: list[tuple[str, list[str]]], logs: list[str], session: str) -> list[str]:
    """Args:
        sends: [(label, radio.py argv)] to send over kvb-org-radio, each
            reported once by its label.
        logs: lines to log.
        session: the session that sends the radio rows.

    Returns:
        The labels whose send failed; every send goes out before any line prints.
    """
    failed, shown = [], []
    for label, words in sends:
        code = sent(words, session, dict(os.environ))
        shown.append(label if code == 0 else f"{label} failed: {code}")
        failed += [] if code == 0 else [label]
    with contextlib.suppress(OSError):
        print("".join(f"queue: {line}\n" for line in [*logs, *shown]), end="", file=sys.stderr, flush=True)
    return failed
