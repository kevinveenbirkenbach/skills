"""Args:
    <argv...>: a program and its arguments.

Environment:
    KVB_CHECK_GIVEN: the variables argv gets on top, as a JSON object. They
        take effect behind the sandbox alone: one of them may tell the loader
        to write a file or to load a program.
    Passed on to argv as it is otherwise.

Returns:
    The exit code of argv, run in this process's place with no right to
    write: Landlock, a sandbox of the Linux kernel any user may put around
    itself, refuses it and every program it starts to create, change or
    remove a file (DEVNULL excepted) and to open a TCP connection, and
    no_new_privs keeps sudo and every setuid program from raising its rights.
    It takes no file away from being read, a service that listens on a socket
    file still hears it, and it can still change the mode, times and extended
    attributes of a file, signal a process of the same user and send UDP.
    Nothing ran for a reason on stderr that starts with `readonly: `: then
    UNAVAILABLE, no sandbox, or what the shell says, NOT_FOUND or NOT_STARTED.
"""

from __future__ import annotations

import ctypes
import errno
import json
import os
import sys

CREATE, ADD_RULE, RESTRICT = 444, 445, 446
ASK_VERSION = 1
FLOOR = 4
WRITES = sum(1 << bit for bit in (1, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14))
TCP = 0b11
KEPT = 1 << 1 | 1 << 14
BENEATH = 1
NO_NEW_PRIVS = 38
UNAVAILABLE, NOT_STARTED, NOT_FOUND = 125, 126, 127
GIVEN = "KVB_CHECK_GIVEN"
DEVNULL = "/dev/null"


class Ruleset(ctypes.Structure):
    _fields_ = (("files", ctypes.c_uint64), ("network", ctypes.c_uint64))


class Beneath(ctypes.Structure):
    _fields_ = (("allowed", ctypes.c_uint64), ("folder", ctypes.c_int32))


def called(name: str, *args: object) -> int:
    """Args:
        name: syscall, whose number comes first in args, or prctl.

    Raises:
        OSError: the kernel refused the call.
    """
    found = getattr(ctypes.CDLL(None, use_errno=True), name)(*args)
    if found < 0:
        raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()))
    return found


def available() -> bool:
    """Returns:
        Whether this kernel has the sandbox with all it must refuse: Landlock
        from its version FLOOR on (Linux 6.7), the first to refuse TCP.
    """
    if sys.platform != "linux":
        return False
    try:
        return called("syscall", ctypes.c_long(CREATE), None, ctypes.c_size_t(0), ctypes.c_uint32(ASK_VERSION)) >= FLOOR
    except (OSError, AttributeError):
        return False


def closed() -> None:
    """Puts this process and all it starts into the sandbox.

    Raises:
        OSError: the kernel refused a step of it.
    """
    rights = Ruleset(WRITES, TCP)
    rules = called("syscall", ctypes.c_long(CREATE), ctypes.byref(rights), ctypes.c_size_t(ctypes.sizeof(rights)), ctypes.c_uint32(0))
    nothing = os.open(DEVNULL, os.O_PATH | os.O_CLOEXEC)
    called("syscall", ctypes.c_long(ADD_RULE), ctypes.c_int(rules), ctypes.c_int(BENEATH), ctypes.byref(Beneath(KEPT, nothing)), ctypes.c_uint32(0))
    called("prctl", NO_NEW_PRIVS, *(ctypes.c_ulong(value) for value in (1, 0, 0, 0)))
    called("syscall", ctypes.c_long(RESTRICT), ctypes.c_int(rules), ctypes.c_uint32(0))


def main(argv: list[str]) -> int:
    given = json.loads(os.environ.pop(GIVEN))
    try:
        closed()
    except OSError as error:
        print(f"readonly: the kernel closed no sandbox, run the check by hand: {error}", file=sys.stderr)
        return UNAVAILABLE
    try:
        os.execvpe(argv[0], argv, {**os.environ, **given})
    except OSError as error:
        print(f"readonly: {argv[0]} did not run: {error}", file=sys.stderr)
        return NOT_FOUND if error.errno == errno.ENOENT else NOT_STARTED


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
