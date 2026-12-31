from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time

from kvbq_bond import session_process
from kvbq_common import (
    ALONE,
    CALLER,
    ENDED,
    ENDED_KEPT,
    ENDED_SECONDS,
    LOG,
    LOG_NAME,
    PARENT,
    SPEAKER,
    STAYS,
    STORE,
    sibling,
)
from kvbq_escalation import sent
from kvbq_store import alive, living, log_path, read_store, store

JOB_ID = re.compile(r"[a-z0-9_-]{1,64}-[0-9]{1,12}")
WAS = ("waiting", "active")
SAID = {"waiting": "was waiting", "active": "was running"}


def result_of(entry: dict, code: int | None, log: str | None, now: float) -> dict:
    """Args:
        entry: a queue entry that left the queue while its session was gone.
        code: the exit code of its command, None for one that ended without
            a result.
        log: the name of its job log, None without one.
        now: epoch seconds.
    """
    return {**{key: entry.get(key) for key in ("id", "session", "title", "cmd", "status")}, "code": code, LOG: log, "at": now}


def matches(shape: re.Pattern[str], value: object) -> bool:
    return isinstance(value, str) and shape.fullmatch(value) is not None


def well_formed(row: object) -> bool:
    return (
        isinstance(row, dict) and matches(JOB_ID, row.get("id")) and isinstance(row.get("session"), str) and row.get("status") in WAS
        and type(row.get("code")) in (int, type(None)) and type(row.get("at")) in (int, float)
        and (row.get(LOG) is None or matches(LOG_NAME, row[LOG])) and isinstance(row.get("cmd"), str) and type(row.get("title")) in (str, type(None))
    )


def results(data: dict, now: float) -> list[dict]:
    """Returns:
        The results the store keeps for sessions that are gone, without any
        row another hand broke and without those older than ENDED_SECONDS.
    """
    kept = data.get(ENDED)
    return [row for row in (kept if isinstance(kept, list) else []) if well_formed(row) and now - row["at"] < ENDED_SECONDS]


def filed(data: dict, rows: list[dict], now: float) -> None:
    if rows:
        data[ENDED] = [*results(data, now), *rows][-ENDED_KEPT:]


def buried(data: dict, gone: list[dict], now: float) -> None:
    """Args:
        data: the store data, changed in place.
        gone: the entries of dead holders that left it: a job that waited or
            ran when its holder died, as at a restart of the computer, ended
            without a result. Nothing starts it again.
        now: epoch seconds.
    """
    filed(data, [result_of(entry, None, None, now) for entry in gone if STAYS in entry and entry.get("status") in WAS], now)


def concluded(entry: dict, code: int, log: str | None) -> None:
    """Args:
        entry: the entry as its hold enqueued it, so a row another hand
            changed since then names neither its session nor its command.
        code: the exit code of the hold.
        log: the name of its job log, None without one.

    Returns:
        None. The entry leaves the queue; its result waits for the next
        start of its session, unless `queue.py cancel` took it before. A
        session that was resumed meanwhile hears of the end at once.
    """
    with store() as data:
        left = [other for other in data["entries"] if other["id"] != entry["id"]]
        found = [other for other in data["entries"] if other["id"] == entry["id"]]
        data["entries"] = left
        now = time.time()
        filed(data, [result_of({**entry, "status": other["status"]}, code, log, now) for other in found], now)
    if found and session_process(entry["session"]) is not None:
        called(entry, code)


def called(entry: dict, code: int) -> None:
    """Args:
        entry: a job that outlived the process of its session, which lives
            again as another process.
        code: the exit code of the job.

    Returns:
        None. The session gets one radio call, sent by the queue: a session
        does not hear a call of its own name. The result stays in the store
        until the session reads it, so a call that fails loses nothing.
    """
    name = sibling("council").live_sessions().get(entry["session"]) or entry["session"]
    text = f"your queue job {entry['id']} ended with exit code {code}; `queue.py ended` prints its result and its log"
    sent(["send", "call", text, "--to", name, "--sid", entry["session"]], SPEAKER, {key: value for key, value in os.environ.items() if key != CALLER})


def taken(session: str) -> list[dict]:
    """Returns:
        The results of the jobs of session, which leave the store, so each
        is told once; the entries of dead holders are buried() before.
    """
    now = time.time()
    with store() as data:
        gone = [entry for entry in data["entries"] if not living(entry)]
        data["entries"] = [entry for entry in data["entries"] if entry not in gone]
        buried(data, gone, now)
        kept = results(data, now)
        mine = [row for row in kept if row["session"] == session]
        if mine:
            data[ENDED] = [row for row in kept if row not in mine]
    return mine


def told_line(row: dict) -> str:
    """Returns:
        What the agent reads of one result: its id, its exit code or that it
        has none, its title or command as untrusted text, and its log while
        the file is there.
    """
    untrusted = sibling("untrusted")
    how = f"ended without a result: it {SAID[row['status']]} when its process ended, and nothing started it again" if row["code"] is None else f"ended with exit code {row['code']}"
    path = None if row[LOG] is None else log_path(row[LOG])
    return f"{row['id']} {how}: {untrusted.text(row['title'] or row['cmd'])}" + (f"; log {path}" if path is not None and path.is_file() else "")


def orphaned(entry: dict) -> bool:
    """Returns:
        Whether the process that handed the job in is gone and the job goes
        on; its hold marks it ALONE only at its next poll. Without the mark
        False for a reader that does not see the hold, as in another PID
        namespace, where the parent looks gone too.
    """
    parent = entry.get(PARENT)
    known = isinstance(parent, list) and len(parent) == 2 and type(parent[0]) is int and isinstance(parent[1], str)
    return ALONE in entry or (known and entry.get(STAYS) is None and not alive(*parent) and alive(entry.get("pid"), entry.get("pid_start")))


def going(session: str) -> list[dict]:
    """Returns:
        The entries of the jobs of session that wait or run without the
        process that handed them in.
    """
    return [entry for entry in read_store()["entries"] if entry.get("session") == session and orphaned(entry) and matches(JOB_ID, entry.get("id"))]


def going_line(entry: dict) -> str:
    return f"{entry['id']} {'waits' if entry.get('status') == 'waiting' else 'runs'}: {sibling('untrusted').text(entry.get('title') or entry.get('cmd'))}"


def told(session: str) -> str:
    """Returns:
        What session reads of its jobs that ended while it was gone, which
        leave the store, and of those that go on without the process that
        handed them in; "" without either.
    """
    if not STORE.is_file():
        return ""
    rows, left, lines = taken(session), going(session), []
    framed = sibling("untrusted").framed
    if rows:
        lines += [f"{len(rows)} of your queue jobs ended while your session was gone. Read the exit code and the log before you hand one in again.", *framed([told_line(row) for row in rows])]
    if left:
        lines += [f"{len(left)} of your queue jobs go on from before your session came back. Hand none of them in again: a radio call names each one at its end.", *framed([going_line(entry) for entry in left])]
    return "\n".join(lines)


def cmd_ended(args: argparse.Namespace) -> int:
    """Args:
        args: session, for a runtime council.caller() reads none of.

    Returns:
        0; the caller reads told() of its own session, and of no other one.
    """
    session, _ = sibling("council").caller(args.session)
    if text := told(session):
        print(text)
    return 0


def event_session() -> str:
    """Returns:
        The session the SessionStart event on stdin names; "" without one,
        and when the environment names another, as for a command an agent
        runs, so no agent reads the results of another session here.
    """
    raw = sys.stdin.read()
    event = json.loads(raw) if raw.strip() else {}
    session = str(event.get("session_id") or "") if isinstance(event, dict) else ""
    return session if os.environ.get(CALLER) in (None, "", session) else ""


def cmd_session_start(_args: argparse.Namespace) -> int:
    """Returns:
        0; the SessionStart hook (hooks.py session-start) answers with
        told() of the session its event names.
    """
    session = event_session()
    if session and (text := told(session)):
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}))
    return 0
