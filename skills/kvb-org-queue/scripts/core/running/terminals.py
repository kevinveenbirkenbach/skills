from __future__ import annotations

import contextlib
import fcntl
import os
import termios


def pty_pair() -> tuple[int, int]:
    """Returns:
        (master, slave) of a new pty, the slave opened with O_NOCTTY, both
        closed on exec.
    """
    if not hasattr(os, "posix_openpt"):
        return os.openpty()
    master = os.posix_openpt(os.O_RDWR | os.O_NOCTTY | os.O_CLOEXEC)
    try:
        os.grantpt(master)
        os.unlockpt(master)
        return master, os.open(os.ptsname(master), os.O_RDWR | os.O_NOCTTY | os.O_CLOEXEC)
    except OSError:
        os.close(master)
        raise


def terminal(sink: int) -> tuple[int, int]:
    """Returns:
        (master, slave) of a new pty (pty_pair()) for a stream whose
        destination sink is a terminal, sized like it and translating no
        newline on output, so its bytes reach sink and the log as the
        command wrote them; a pipe when no pty can be opened.
    """
    try:
        master, slave = pty_pair()
    except OSError:
        return os.pipe()
    with contextlib.suppress(OSError, termios.error):
        fcntl.ioctl(slave, termios.TIOCSWINSZ, fcntl.ioctl(sink, termios.TIOCGWINSZ, bytes(8)))
    with contextlib.suppress(OSError, termios.error):
        mode = termios.tcgetattr(slave)
        mode[1] &= ~termios.ONLCR
        termios.tcsetattr(slave, termios.TCSANOW, mode)
    return master, slave
