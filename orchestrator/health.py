#!/usr/bin/env python3
"""Args:
    STATE: the hub's state folder.
    SCRATCH: the folder the hub names its process and port in.

Returns:
    0 when the hub answers GET /api/match/closed, with whatever status, else
    1. After PATIENCE seconds without an answer it ends the hub, so the
    container's restart policy brings it back, unless the hub started less
    than STARTING or was ended less than REST seconds ago: then it only
    leaves a notice (requirement 431).
"""

from __future__ import annotations

import contextlib
import http.client
import json
import os
import sys
import time
from pathlib import Path

from kvb_orchestrator import lastrun

QUESTION = "/api/match/closed"
ANSWER_SECONDS = 10
PATIENCE = 300
STARTING = 900
REST = 3600
GRACE = 1


def answers(port: int, host: str) -> bool:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=ANSWER_SECONDS)
    try:
        connection.request("GET", QUESTION, headers={"Host": host})
        connection.getresponse()
        return True
    except (OSError, http.client.HTTPException):
        return False
    finally:
        connection.close()


def silence_of(path: Path, now: float) -> dict:
    """Exception: written before the question, not after a missing answer, so
    a check Docker cuts off at its own timeout still counts as unanswered.

    Args:
        path: the file holding the running silence.
        now: seconds of the clock that stands still while the computer
            sleeps, so a night with the lid closed is no silence.

    Returns:
        {since, at}: its start on that clock and as an epoch.
    """
    found = lastrun.read(path)
    if "since" not in found:
        found = {"since": now, "at": time.time()}
        path.write_text(json.dumps(found), encoding="utf-8")
    return found


def spared(run: dict, ended: Path, now: float) -> str:
    """Args:
        run: what the hub wrote about itself at its start.
        ended: the file touched whenever this check ends the hub.
        now: seconds of the clock run["began"] is on.

    Returns:
        Why a silent hub is left alone, "" when it may be ended.
    """
    if now - run["began"] < STARTING:
        return lastrun.STARTED_LATELY.format(STARTING // 60)
    if ended.exists() and time.time() - ended.stat().st_mtime < REST:
        return lastrun.ENDED_LATELY.format(REST // 60)
    return ""


def act(state: Path, run: dict, silence: dict, now: float) -> None:
    """Exception: ENDED is touched before the hub is ended and a failure
    there stops the check, so a full disk never leads to one restart after
    another.
    """
    why = spared(run, state / lastrun.ENDED, now)
    if why:
        lastrun.notify(state, {"title": lastrun.SILENCE, "at": silence["at"], "cause": why})
        return
    (state / lastrun.ENDED).touch()
    with contextlib.suppress(OSError):
        (state / lastrun.RUNNING).write_text(json.dumps({"cause": lastrun.UNANSWERED.format(PATIENCE // 60), "at": silence["at"]}), encoding="utf-8")
    lastrun.ended(run["pid"], GRACE)


def main(state: Path, scratch: Path) -> int:
    run = lastrun.read(scratch / lastrun.RUN)
    if not run:
        return 1
    silent, now = scratch / lastrun.SILENT, time.monotonic()
    silence = silence_of(silent, now)
    if answers(run["port"], run["host"]):
        silent.unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            os.utime(state / lastrun.RUNNING)
        return 0
    if now - silence["since"] >= PATIENCE:
        act(state, run, silence, now)
    return 1


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1]), Path(sys.argv[2])))
