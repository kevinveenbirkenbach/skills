"""Makes each test session alike."""

import os
import shutil
import signal
import subprocess
from pathlib import Path

SIGNALS = (signal.SIGHUP, signal.SIGINT, signal.SIGQUIT)
AGENT = "CLAUDE"


def stays(_number: int, _frame: object) -> None:
    """Hears a signal, so a program started after it hears it too."""


def hears_signals() -> None:
    for number in SIGNALS:
        if signal.getsignal(number) is signal.SIG_IGN:
            signal.signal(number, stays)


def drops_variables() -> None:
    for name in [name for name in os.environ if name.startswith(AGENT)]:
        del os.environ[name]


def lacks(git: str) -> list[str]:
    """Args:
        git: the program the hub reads objects with.

    Returns:
        What the tests need and this machine does not have, one phrase each.
    """
    found = []
    if not Path(git).exists() or subprocess.run([git, "--no-lazy-fetch", "--version"], capture_output=True, check=False).returncode:
        found.append(f"git 2.44 or newer at {git}")
    if shutil.which("ssh-keygen") is None:
        found.append("ssh-keygen on the PATH")
    if os.geteuid() == 0:
        found.append("a user other than root, who may read and write what a test locks")
    return found
