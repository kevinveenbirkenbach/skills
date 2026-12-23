"""Once a day: is main still closed to the cloud agents, and is the stop on (requirement 436)."""

from __future__ import annotations

import json
import subprocess
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cloudparts import Turn

SCRIPT = "cloud_rules.py"
STOPS = ("on", "off", "partly")
DAY = 86400
AGAIN = 3600
SECONDS = 90


def checked(turn: Turn) -> dict:
    """Returns:
        What `cloud_rules.py check --json` prints; it exits with another code
        than 0 when a rule is open, which is an answer too.

    Raises:
        ValueError: it printed no state of the rules; the last line it said
            instead tells why.
    """
    done = subprocess.run([sys.executable, str(turn.scripts / SCRIPT), "check", "--json"], capture_output=True, text=True, timeout=SECONDS, check=False)
    try:
        found = json.loads(done.stdout)
        if found["stop"] in STOPS and isinstance(found["repositories"], list) and isinstance(found["at"], str):
            return found
    except (ValueError, KeyError, TypeError):
        pass
    lines = done.stderr.strip().splitlines()
    said = lines[-1][:300] if lines else "it named no reason"
    raise ValueError(f"{SCRIPT} check printed no state of the rules, exit {done.returncode}: {said}")


def run(turn: Turn) -> None:
    """Returns:
        Nothing; asks DAY after the last look, AGAIN after one that failed. A
        stop or go written while GitHub was asked is newer than the answer
        and stays.
    """
    before = turn.held()
    if "looked" in before and turn.now - before["looked"] < (AGAIN if before.get("error") else DAY):
        return
    try:
        found = {**checked(turn), "error": ""}
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        found = {"error": str(error)}
    latest = turn.held()
    if latest.get("at") == before.get("at"):
        turn.save({**latest, **found, "looked": turn.now})
