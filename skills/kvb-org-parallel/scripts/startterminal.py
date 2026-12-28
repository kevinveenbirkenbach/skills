"""One claude program on a terminal of its own, watched while it starts (requirement 348)."""

from __future__ import annotations

import codecs
import contextlib
import fcntl
import os
import pty
import select
import signal
import struct
import termios
import time
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

import startlog

SCREEN = struct.pack("HHHH", 50, 200, 0, 0)
END_SECONDS = 10
ITSELF, KILLED, RUNS, WELL = "itself", "killed", "runs", "well"
SIGNALLED = range(129, 193)


def killed(status: int | None) -> bool:
    """Args:
        status: as stopped() returns it.

    Returns:
        Whether a signal ended the program, also one it caught and turned
        into its exit code, as a shell and Node do.
    """
    if status is None:
        return True
    code = os.waitstatus_to_exitcode(status)
    return code < 0 or code in SIGNALLED


def spawned(argv: list[str], clone: Path) -> tuple[int, int]:
    """Returns:
        (process, terminal) of argv, which runs in clone on a terminal of its own.
    """
    child, terminal = pty.fork()
    if not child:
        try:
            os.chdir(clone)
            os.execv(argv[0], argv)
        finally:
            os._exit(127)
    return child, terminal


def stopped(child: int) -> int | None:
    """Ends the child, if it still runs, and collects it.

    Returns:
        Its wait status, None for one nobody could end.
    """
    for number in (signal.SIGTERM, signal.SIGKILL):
        until = time.monotonic() + END_SECONDS
        while time.monotonic() < until:
            ended, status = os.waitpid(child, os.WNOHANG)
            if ended:
                return status
            with contextlib.suppress(ProcessLookupError):
                os.kill(child, number)
            time.sleep(0.1)
    return None


def shown(terminal: int, seconds: float, log: BinaryIO, asks: Callable[[str], bool]) -> tuple[str, bool]:
    """Args as watched() takes them.

    Returns:
        (what the terminal showed, whether its program let go of it).
    """
    said, decoder = "", codecs.getincrementaldecoder("utf-8")(errors="replace")
    until = time.monotonic() + seconds
    while (left := until - time.monotonic()) > 0 and not asks(said):
        if not select.select([terminal], [], [], min(left, 1))[0]:
            continue
        try:
            chunk = os.read(terminal, 65536)
        except OSError:
            return said, True
        startlog.kept(log, chunk)
        said += decoder.decode(chunk)
        if startlog.SESSION.search(said):
            until = min(until, time.monotonic() + END_SECONDS)
    return said, False


def watched(child: int, terminal: int, seconds: float, log: BinaryIO, asks: Callable[[str], bool]) -> tuple[str, str]:
    """Appends what a program of spawned() shows to log and ends it.

    Args:
        child: the program.
        terminal: its terminal.
        seconds: how long it may run; after a session address it gets
            END_SECONDS to end by itself.
        log: of startlog.opened().
        asks: whether what it showed holds a question, which ends the watch.

    Returns:
        (what it showed, how it ended): by ITSELF with a failure, WELL with
        exit code 0, KILLED by a signal of somebody else, or RUNS until
        this ended it.
    """
    try:
        fcntl.ioctl(terminal, termios.TIOCSWINSZ, SCREEN)
        said, over = shown(terminal, seconds, log, asks)
    finally:
        status = stopped(child)
        os.close(terminal)
    if not over:
        return said, RUNS
    if killed(status):
        return said, KILLED
    return said, ITSELF if status else WELL
