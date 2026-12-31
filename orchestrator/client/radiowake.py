"""Start the radio's waker for the calls that wait for a program (requirement 459)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from councilfolder import council_refusal

LIST = "radio-wake.json"
LIMIT = 1 << 20
WAITS = "waits"
LOST = "no program wakes the sleeping sessions"


def waiting(council: Path) -> bool:
    """Returns:
        Whether an entry of the radio's wake list waits for a program.
    """
    try:
        with (council / LIST).open("rb") as file:
            entries = json.loads(file.read(LIMIT)).get("entries")
    except (OSError, ValueError, AttributeError, RecursionError):
        return False
    return isinstance(entries, list) and any(isinstance(entry, dict) and entry.get("program") == WAITS for entry in entries)


class Waker:
    """The one running `radio.py wake` of this runner, which no cycle waits for."""

    def __init__(self) -> None:
        self.running: subprocess.Popen | None = None

    def step(self, council: Path, argv: list[str], env: dict[str, str]) -> None:
        """Args:
            council: the council directory.
            argv: the isolated call of `radio.py wake`.
            env: council_env() of the runner.
        """
        if self.running is not None and self.running.poll() is None:
            return
        if waiting(council) and council_refusal(council) is None:
            self.running = subprocess.Popen(argv, cwd="/", env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
