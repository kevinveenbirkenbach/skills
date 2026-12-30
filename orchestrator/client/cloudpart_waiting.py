"""Lets the approved waiting list fill the free places of the remote agents (requirement 480)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cloudparts import Turn

SCRIPT = "cloud_waiting.py"
BOARD = "board-limits.json"
STATE = "KVB_ORCHESTRATOR_STATE"
WITHIN = 60
START = 120
SECONDS = 300
TOLD = (0, 3)
ENDING = 45


def ran(argv: list[str], env: dict[str, str]) -> tuple[int, str]:
    """Returns:
        (exit code, stderr) of argv; one that runs over SECONDS is asked to
        end, so it takes its clones and trust entries back first, and one
        that does not end within ENDING, longer than a start and the lock of
        its trust entry take together, is killed.
    """
    with subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, env=env) as program:
        try:
            _, trouble = program.communicate(timeout=SECONDS)
        except subprocess.TimeoutExpired:
            program.terminate()
            try:
                _, trouble = program.communicate(timeout=ENDING)
            except subprocess.TimeoutExpired:
                program.kill()
                _, trouble = program.communicate()
        return program.returncode, trouble


def run(turn: Turn) -> None:
    """Returns:
        Nothing; the list writes itself what it did and why it did not,
        and the part's own file holds only its trouble: an exit that is none
        of TOLD, done or a start that failed. Limits and lanes come from the
        hub's own file, which only a signed change of the board writes, so no
        program on its port can name others.
    """
    script = turn.scripts / SCRIPT
    if not script.is_file():
        turn.save({"at": turn.now, "error": f"{SCRIPT} of kvb-org-parallel is not installed"})
        return
    if STATE not in os.environ:
        turn.save({"at": turn.now, "error": f"{STATE} is not set, so nobody knows the limits of the board"})
        return
    argv = [sys.executable, str(script), "fill", "--board", str(Path(os.environ[STATE]) / BOARD), "--claude-seconds", str(START), "--within", str(WITHIN)]
    code, said = ran(argv, {**os.environ, "AGENTS_COUNCIL_ROOT": str(turn.council)})
    turn.save({"at": turn.now, "error": "" if code in TOLD else f"{SCRIPT} exit {code}: {said.strip()[-300:]}"})
