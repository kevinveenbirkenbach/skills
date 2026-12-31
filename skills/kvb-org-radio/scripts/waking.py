from __future__ import annotations

import subprocess
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path
from types import ModuleType
from typing import IO

CONFIG = "wake"
SESSION, TEXT = "{session}", "{text}"
LIVE = "claude-code"
TURNS = "radio-woken"
SECONDS = 20


def way(config: dict, runtime: str | None) -> list[str] | None:
    """Args:
        config: the council's config file.
        runtime: the runtime of a session, as its claim names it.

    Returns:
        The words of the command config names under CONFIG for the runtime:
        an absolute path first, SESSION in one of the others.
    """
    ways = config.get(CONFIG)
    words = ways.get(runtime) if isinstance(ways, dict) else None
    if not isinstance(words, list) or not words or not all(isinstance(word, str) for word in words):
        return None
    return words if words[0].startswith("/") and any(SESSION in word for word in words[1:]) else None


def filled(words: list[str] | None, sid: str, text: str) -> list[str] | None:
    """Args:
        words: way() of the session.
        text: the fixed words it is woken with, never those of a call.
    """
    return words and [word.replace(SESSION, sid).replace(TEXT, text) for word in words]


def runtime_of(sid: object, live: dict, claims: list[dict]) -> str | None:
    """Args:
        live: by session id, the name of every live session of Claude Code.
        claims: acl.claims().
    """
    if sid in live:
        return LIVE
    return next((claim.get("runtime") for claim in claims if claim["session"] == sid), None)


def ended_well(process: subprocess.Popen | None, until: float) -> bool:
    """Returns:
        Whether the process ended with 0 or still runs at until: a turn it
        started may take longer than anybody waits here.
    """
    if process is None:
        return False
    try:
        return process.wait(max(0.0, until - time.monotonic())) == 0
    except subprocess.TimeoutExpired:
        return True


def started(argv: list[str], folder: Path, turn: AbstractContextManager[IO]) -> subprocess.Popen | None:
    """Args:
        turn: the lock of the session's turn. The command inherits it open,
            so it stays held as long as the command runs.
    """
    try:
        with turn as lock:
            return subprocess.Popen(argv, cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, pass_fds=[lock.fileno()])
    except OSError:
        return None


def still(turn: AbstractContextManager[IO]) -> bool:
    """Returns:
        Whether the command of an earlier wake still runs.
    """
    try:
        with turn:
            return False
    except TimeoutError:
        return True


def run(wake_list: Callable[[], AbstractContextManager[list[dict]]], wakelist: ModuleType, command: Callable[[str], list[str] | None], folder: Callable[[str], Path], turn: Callable[[str], AbstractContextManager[IO]]) -> dict[str, bool]:
    """Args:
        wake_list: radio.wake_list().
        wakelist: what an entry of it says.
        command: the filled() way() of a session.
        folder: where a session is found again.
        turn: the lock of a session's turn, taken at once or a TimeoutError.

    Returns:
        By session whether its command ran; the entries of the others wait
        for an agent from now on.
    """
    with wake_list() as entries:
        sessions = wakelist.picked(entries, time.time(), lambda sid: still(turn(sid)))
    until = time.monotonic() + SECONDS
    running = {}
    for sid in sessions:
        words = command(sid)
        running[sid] = started(words, folder(sid), turn(sid)) if words else None
    woken = {sid: ended_well(process, until) for sid, process in running.items()}
    if not all(woken.values()):
        with wake_list() as entries:
            wakelist.gave_up(entries, {sid for sid, reached in woken.items() if not reached})
    return woken
