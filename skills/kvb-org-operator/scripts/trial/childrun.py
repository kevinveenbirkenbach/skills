"""Args:
    argv: a program and its arguments.
    directory: the folder it starts in.
    env: its whole environment.
    seconds: how long it may take.

Returns:
    ended(): the exit code of argv and what it printed on both streams,
    started without input in a session of its own, so it finds no terminal to
    ask on; None and nothing for a run over seconds, which is killed with all
    it started.
"""

from __future__ import annotations

import os
import signal
import subprocess


def ended(argv: list[str], directory: str, env: dict[str, str], seconds: float) -> tuple[int | None, str]:
    with subprocess.Popen(argv, cwd=directory, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True) as process:
        try:
            output, _ = process.communicate(timeout=seconds)
            return process.returncode, output.decode(errors="replace")
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            return None, ""
