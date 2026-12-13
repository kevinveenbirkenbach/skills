#!/usr/bin/env python3
"""Args:
    --sessions: Claude Code's sessions directory, one <pid>.json per session,
        e.g. ~/.claude/sessions.
    --output: the snapshot the Orchestrator reads, e.g.
        ~/.local/state/kvb-orchestrator/agent-sessions.json.

Returns:
    Runs on the host, because the hub's container sees neither these files
    nor the host's processes: replaces --output with {"written": <epoch>,
    "sessions": {<session id>: {"name", "status", "statusUpdatedAt",
    "runtime", "running"}}}, runtime only on a record another runtime
    registered (e.g. "codex"), running being whether the record's pid still runs the
    process it started, unless it holds the same sessions written less than
    REFRESH seconds ago. The exit code is 0.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import stat
import tempfile
import time
from pathlib import Path

import sandbox_paths
import signing

PROC = Path("/proc")
KEPT = ("name", "status", "statusUpdatedAt", "runtime")
RECORD_BYTES = 65536
VALUE_CHARS = 200
REFRESH = 120
CLOSERS = "closers"
CLOSER = re.compile(r"[A-Za-z0-9_-]{32,128}")
CLOSER_BYTES = 32
MODE_ROOT = str(sandbox_paths.CLAUDE_TEMP / "kvb-mode")
MODES = ("guarded", "partly guarded", "free", "unknown")
PROBES = ("blocked", "writable", "pending")
ISOLATIONS = ("none", "sandbox", "vm")


def closer_path(replay: Path, session: str) -> Path | None:
    """Args:
        replay: the permission hook's --replay, its replay store; the closer
            tokens live beside it in CLOSERS, outside the hub's reach.
        session: the hook input's session_id.

    Returns:
        The file of the session's closer token, one per session id; None for
        a session id signing.SESSION refuses, so no id names a path outside
        CLOSERS.
    """
    return replay.parent / CLOSERS / f"{session}.token" if signing.SESSION.fullmatch(session) else None


def read_closer(path: Path) -> str | None:
    """Returns:
        The closer token the file at path holds, None when there is none.

    Raises:
        OSError when path is a link, ValueError when it holds no CLOSER.
    """
    try:
        handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return None
    with os.fdopen(handle, encoding="ascii", errors="replace") as file:
        token = file.read(256)
    if not CLOSER.fullmatch(token):
        raise ValueError(f"{path} holds no closer token")
    return token


def closer_token(replay: Path, session: str) -> str:
    """Args:
        replay: the permission hook's --replay (closer_path()).
        session: the hook input's session_id.

    Returns:
        The session's closer token, which every registration and every
        CLOSING report of the session sends as closer: on first use
        secrets.token_urlsafe(CLOSER_BYTES) written to a mode 0600 file and
        linked into place, so a file a concurrent hook linked first wins and
        no reader sees it half written; empty for a session id closer_path()
        refuses, whose cards only a PostToolUse closes.
    """
    path = closer_path(replay, session)
    if path is None:
        return ""
    found = read_closer(path)
    if found is not None:
        return found
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}")
    handle = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(handle, "w", encoding="ascii") as file:
            file.write(secrets.token_urlsafe(CLOSER_BYTES))
        os.link(temporary, path)
    except FileExistsError:
        pass
    finally:
        temporary.unlink(missing_ok=True)
    token = read_closer(path)
    if token is None:
        raise ValueError(f"{path} went away while it was made")
    return token


def session_mode(session: str) -> dict:
    """Args:
        session: the hook's session_id.

    Returns:
        {"mode": {"mode", "probe", "isolation"}} from the session's file
        that kvb-org-organize agent_mode.py observe writes in KVB_MODE_DIR,
        else MODE_ROOT (requirements 283, 310), isolation left out of a file
        written before 310; {} while it is missing or holds
        anything else, so the hub shows the session as unknown.
    """
    path = Path(os.environ.get("KVB_MODE_DIR") or MODE_ROOT) / f"{session}.json"
    try:
        seen = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(seen, dict) or seen.get("mode") not in MODES or seen.get("probe") not in PROBES:
        return {}
    isolated = {"isolation": seen["isolation"]} if seen.get("isolation") in ISOLATIONS else {}
    return {"mode": {"mode": seen["mode"], "probe": seen["probe"], **isolated}}


def read_record(path: Path) -> object:
    """Returns:
        The parsed JSON of path, read without following a symlink and only
        when it is a regular file of at most RECORD_BYTES.

    Raises:
        OSError: path is missing, a symlink, no regular file or too big.
        ValueError, RecursionError: its content is no JSON or nested too deep.
    """
    handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(handle, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > RECORD_BYTES:
            raise OSError(f"{path}: no regular file of at most {RECORD_BYTES} bytes")
        return json.loads(stream.read(RECORD_BYTES + 1).decode("utf-8"))


def kept(record: dict) -> dict:
    return {
        key: record[key]
        for key in KEPT
        if isinstance(record.get(key), str | int | float) and not isinstance(record[key], bool) and len(str(record[key])) <= VALUE_CHARS
    }


def read_sessions(folder: Path, proc: Path) -> dict[str, dict]:
    """Returns:
        The session records under folder by session id; unreadable files and
        records without a session id are left out. A resumed session leaves
        its old <pid>.json behind, so of several records of one id the one
        whose process runs wins, else the one updated last.
    """
    found: dict[str, dict] = {}
    for path in sorted(folder.glob("*.json")):
        try:
            data = read_record(path)
        except (OSError, ValueError, RecursionError):
            continue
        if isinstance(data, dict) and isinstance(data.get("sessionId"), str):
            held = found.get(data["sessionId"])
            if held is None or freshness(data, proc) > freshness(held, proc):
                found[data["sessionId"]] = data
    return found


def freshness(record: dict, proc: Path) -> tuple[bool, float]:
    stamp = record.get("statusUpdatedAt")
    return running(record, proc), stamp if isinstance(stamp, int | float) and not isinstance(stamp, bool) else 0.0


def running(record: dict, proc: Path) -> bool:
    """Returns:
        Whether the record's pid still runs the process it started: the
        start tick in /proc/<pid>/stat (field 22) equals procStart, so a
        reused pid counts as gone.
    """
    pid, start = record.get("pid"), record.get("procStart")
    if isinstance(pid, bool) or not isinstance(pid, int) or not isinstance(start, str):
        return False
    try:
        fields = (proc / str(pid) / "stat").read_text(encoding="utf-8").rpartition(")")[2].split()
    except OSError:
        return False
    return len(fields) > 19 and fields[19] == start


def snapshot(folder: Path, proc: Path, now: float) -> dict:
    return {
        "written": now,
        "sessions": {
            sid: {**kept(record), "running": running(record, proc)}
            for sid, record in read_sessions(folder, proc).items()
        },
    }


def unchanged(output: Path, data: dict) -> bool:
    """Returns:
        Whether output already holds data's sessions, written less than
        REFRESH seconds before it; the hub counts a snapshot older than five
        minutes as gone.
    """
    try:
        stored = json.loads(output.read_bytes())
    except (OSError, ValueError, RecursionError):
        return False
    written = stored.get("written") if isinstance(stored, dict) else None
    fresh = isinstance(written, int | float) and not isinstance(written, bool) and 0 <= data["written"] - written < REFRESH
    return fresh and stored.get("sessions") == data["sessions"]


def write(output: Path, data: dict) -> None:
    if unchanged(output, data):
        return
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=output.parent, prefix=f".{output.name}.", delete=False) as handle:
        try:
            json.dump(data, handle)
        except BaseException:
            os.unlink(handle.name)
            raise
    os.replace(handle.name, output)


def main() -> int:
    parser = argparse.ArgumentParser(description="Snapshot Claude Code's sessions for the Orchestrator.")
    parser.add_argument("--sessions", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    write(args.output, snapshot(args.sessions, PROC, time.time()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
