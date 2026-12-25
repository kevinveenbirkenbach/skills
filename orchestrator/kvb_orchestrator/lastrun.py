from __future__ import annotations

import datetime
import json
import os
import signal
import time
from collections.abc import Callable
from pathlib import Path

RUN = "hub-run.json"
SILENT = "hub-silent"
RUNNING = "running.json"
ENDED = "hub-ended"
NOTICE = "hub-notice.json"
BOOT_ID = Path("/proc/sys/kernel/random/boot_id")
STOPPED = "The hub stopped without a clean end and is back"
SILENCE = "The hub gave no answer for a while"
STARTED_LATELY = "it was left alone, because it had started less than {0} minutes before"
ENDED_LATELY = "it was left alone, because the health check had ended it less than {0} minutes before"
UNANSWERED = "the health check ended it after {0} minutes without an answer"
SWITCHED_OFF = "the computer went off or started again"
KILLED = "the system most likely ended it because the memory ran out"


def read(path: Path) -> dict:
    """Returns:
        The JSON object path holds, {} without a readable one.
    """
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def boot() -> str:
    try:
        return BOOT_ID.read_text(encoding="ascii").strip()
    except OSError:
        return ""


def cause_of(mark: dict) -> str:
    """Args:
        mark: the RUNNING mark a run left behind, since only a clean stop
            removes it.

    Returns:
        Why that run most likely ended: what the health check wrote before it
        ended the hub, else another boot of the computer, else the memory.
    """
    if isinstance(mark.get("cause"), str):
        return mark["cause"]
    return SWITCHED_OFF if mark.get("boot") != boot() else KILLED


def left_behind(state: Path) -> dict:
    """Args:
        state: the hub's state folder.

    Returns:
        {at, cause} of a run before this one that ended without a clean stop,
        at the epoch it last answered the health check; {} after a clean one.
    """
    mark = state / RUNNING
    if not mark.is_file():
        return {}
    found = read(mark)
    at = found.get("at")
    return {"at": at if isinstance(at, float) else mark.stat().st_mtime, "cause": cause_of(found)}


def notify(state: Path, notice: dict) -> None:
    """Args:
        state: the hub's state folder.
        notice: {title, at, cause}, which each browser shows once per at.
    """
    (state / NOTICE).write_text(json.dumps(notice), encoding="utf-8")


def begun(hub: object, state: Path, left: dict) -> None:
    """Args:
        hub: the started hub, whose log takes left.
        state: the hub's state folder, where this run leaves its RUNNING mark.
        left: left_behind(), read before the hub opened.
    """
    (state / RUNNING).write_text(json.dumps({"boot": boot()}), encoding="utf-8")
    if not left:
        return
    notify(state, {"title": STOPPED, **left})
    at = datetime.datetime.fromtimestamp(left["at"], datetime.UTC).strftime("%Y-%m-%d %H:%M UTC")
    hub.log.add({"kind": "run", "title": STOPPED,"text": f"last answer {at}: {left['cause']}", "ref": {}})


def clean_stop(state: Path) -> Callable[[int, object], None]:
    """Args:
        state: the hub's state folder.

    Returns:
        The signal handler of a stop someone asked for: it removes the RUNNING
        mark and ends the process, and leaves the mark of a run the health
        check ends (cause) for the next start.
    """

    def stop(_number: int, _frame: object) -> None:
        mark = state / RUNNING
        if "cause" not in read(mark):
            mark.unlink(missing_ok=True)
        os._exit(0)

    return stop


def watched(scratch: Path, port: int, host: str) -> None:
    """Args:
        scratch: the folder health.py reads, empty after each start of the
            container.
        port: the port the hub listens on.
        host: the Host header the hub answers to.
    """
    (scratch / SILENT).unlink(missing_ok=True)
    (scratch / RUN).write_text(json.dumps({"pid": os.getpid(), "port": port, "host": host, "began": time.monotonic()}),encoding="utf-8")


def ended(pid: int, grace: float) -> None:
    """Args:
        pid: the hub process.
        grace: seconds it gets to stop by itself.
    """
    os.kill(pid, signal.SIGTERM)
    until = time.monotonic() + grace
    while time.monotonic() < until:
        time.sleep(0.1)
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
    os.kill(pid, signal.SIGKILL)
