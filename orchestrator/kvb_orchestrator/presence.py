from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .council import HUMAN, MODES, agent
from .frozen import derived
from .records import epoch, read_json
from .sharedrows import timed

STATES = ("sleeping", "suspending", "alive", "working", "dead", "unreachable")
STALE = 15 * 60
UNANSWERED = 10 * 60
SNAPSHOT = "agent-sessions.json"
SNAPSHOT_STALE = 5 * 60
BUSY = "busy"
IDLE = "idle"


@dataclass(frozen=True, slots=True)
class Reading:
    """Args:
        sessions: the session records of read_snapshot; running says
            whether a record's process still runs.
        parts: night_parts, a session's own part over the mode.
        mode: night_mode, drain, suspend or day.
        claims: the council claims; a session without a record shows alive
            or dead by its freshest beat.
        news: the radio rows, for calls without a receipt.
        now: the moment to judge at.
    """

    sessions: dict[str, dict]
    parts: dict[str, str]
    mode: str
    claims: list[dict]
    news: list[dict]
    now: float


def fresh_snapshot(path: Path, now: float) -> dict[str, dict] | None:
    """Args:
        path: the snapshot client/sessions.py writes on the host.
        now: the moment to judge at.

    Returns:
        Its session records by session id; None when it is missing,
        malformed, written more than SNAPSHOT_STALE ago or dated in the
        future.
    """
    data = read_json(path)
    if not isinstance(data, dict) or not isinstance(data.get("sessions"), dict):
        return None
    written = data.get("written")
    if isinstance(written, bool) or not isinstance(written, int | float) or not 0 <= now - written <= SNAPSHOT_STALE:
        return None
    return {sid: record for sid, record in data["sessions"].items() if isinstance(record, dict)}


def read_snapshot(path: Path, now: float) -> dict[str, dict]:
    """Returns:
        fresh_snapshot(), empty in place of None.
    """
    return fresh_snapshot(path, now) or {}


def status_time(record: dict) -> float | None:
    """Returns:
        The record's statusUpdatedAt, which the host stores in
        milliseconds, in epoch seconds; None when it is no valid time.
    """
    stamp = record.get("statusUpdatedAt")
    return epoch(stamp / 1000) if isinstance(stamp, int | float) and not isinstance(stamp, bool) else None


def beats(sessions: dict[str, dict], claims: list[dict]) -> dict[str, float]:
    """Args:
        sessions: the session records of read_snapshot.
        claims: the council claims.

    Returns:
        The latest heartbeat per agent name as agent() reads it, in epoch
        seconds: the status_time of each running busy session record and
        the beat of each claim an agent other than the Operator holds.
        Kanban.marks judges how fresh a beat must be.
    """
    stamps = [(agent(record.get("name")), status_time(record)) for record in sessions.values() if record.get("running") is True and record.get("status") == BUSY]
    stamps += [(claim["agent"], claim["beat"]) for claim in claims if claim["agent"] != HUMAN]
    found: dict[str, float] = {}
    for name, beat in stamps:
        if name and beat is not None:
            found[name] = max(beat, found.get(name, beat))
    return found


def answered_calls(news: list[dict]) -> frozenset[tuple[str, float]]:
    """Returns:
        (agent, call time) of every receipt.
    """
    return frozenset((agent(row.get("from")), round(epoch(row.get("call")) or 0, 3)) for row in news if row.get("class") == "receipt")


def named_calls(news: list[dict]) -> list[tuple[float, dict]]:
    """Returns:
        (ts, row) of every call with a valid ts and a list of callees.
    """
    return [(ts, row) for ts, row in timed(news) if row.get("class") == "call" and isinstance(row.get("to"), list)]


def waiting(row: dict, call: float, receipts: frozenset[tuple[str, float]], answered: set[float]) -> list[str]:
    """Args:
        row: a call of the radio.
        call: its time as receipts name it.
        receipts: answered_calls() of the news.
        answered: the calls any receipt names.

    Returns:
        The callees that sent no receipt: each session id in `to_sessions`,
        which any receipt of the call answers; else each name in `to`.
    """
    sessions = [sid for sid in row["to_sessions"] if isinstance(sid, str)] if isinstance(row.get("to_sessions"), list) else []
    if sessions:
        return [] if call in answered else sessions
    return [name for name in map(agent, row["to"]) if name and (name, call) not in receipts]


def unanswered(news: list[dict], now: float) -> list[tuple[str, float]]:
    """Returns:
        (callee, call time) of every call older than UNANSWERED without a
        receipt, one per callee waiting() names.
    """
    receipts = derived(news, answered_calls)
    answered = {call for _, call in receipts}
    late = []
    for ts, row in derived(news, named_calls):
        if now - ts < UNANSWERED:
            continue
        late += [(callee, ts) for callee in waiting(row, round(ts, 3), receipts, answered)]
    return late


def silent(record: dict, called: set[str], late: list[tuple[str, float]], now: float) -> bool:
    """Returns:
        Whether a running session is busy without a new status for longer
        than STALE, or its status is older than a call of late to one of
        called.
    """
    updated = status_time(record) or 0
    return (record.get("status") == BUSY and now - updated > STALE) or any(name in called and ts > updated for name, ts in late)


def session_state(sid: str, read: Reading, offices: list[dict], late: list[tuple[str, float]]) -> str:
    """Args:
        sid: a session of read.sessions.
        read: what the hub read.
        offices: the claims sid holds.
        late: unanswered() of the radio rows.
    """
    record = read.sessions[sid]
    if record.get("running") is not True:
        return "dead"
    if silent(record, {claim["agent"] for claim in offices} | {agent(record.get("name")), sid}, late, read.now):
        return "unreachable"
    busy = record.get("status") == BUSY
    if read.parts.get(sid, read.mode) in MODES:
        return "suspending" if busy else "sleeping"
    return "working" if busy else "alive"


def presence(read: Reading) -> dict[str, str]:
    """Returns:
        One of STATES per session id (decision 61).
    """
    late = unanswered(read.news, read.now)
    held: dict[str, list[dict]] = {}
    for claim in read.claims:
        if claim["session"] != "-" and claim["agent"] != HUMAN:
            held.setdefault(claim["session"], []).append(claim)
    states = {sid: "alive" if read.now - max(claim["beat"] or 0 for claim in own) < STALE else "dead" for sid, own in held.items() if sid not in read.sessions}
    return {**states, **{sid: session_state(sid, read, held.get(sid, []), late) for sid in read.sessions}}
