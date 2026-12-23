"""tend.py merge: one round of merge_routine.py, its card as a radio call (requirement 433)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import ModuleType

ROUTINE = Path(__file__).resolve().parents[2] / "kvb-git-pr-merge" / "scripts" / "merge_routine.py"
CARD = 10


def named(file: Path, owner: str, tend: ModuleType) -> int:
    if not tend.AGENT.fullmatch(owner):
        print("tend: merge takes an agent name", file=sys.stderr)
        return 2
    tend.write(file, {"owner": owner})
    print(f"merge cards go to {owner}")
    return 0


def turn(file: Path, owner: str | None, tend: ModuleType) -> int:
    """Args:
        file: names the agent the cards go to.
        owner: the agent to name from now on; None runs a round for the one
            named before, and nothing while there is none.
        tend: tend.py, which reads, writes and calls.

    Returns:
        0 once the round has no card or the radio took its text, 2 for a
        name that is none, else 1.
        merge_routine.py asks again every round until the card was sent.
    """
    if owner is not None:
        return named(file, owner, tend)
    receiver = tend.read(file).get("owner")
    if receiver is None:
        print("tend: no agent takes the merge cards; name one with merge --owner")
        return 0
    done = subprocess.run([sys.executable, str(ROUTINE), "round"], stdout=subprocess.PIPE, text=True, check=False)
    if done.returncode == 0:
        return 0
    if done.returncode != CARD:
        print(f"tend: the merge round failed, exit {done.returncode}", file=sys.stderr)
        return 1
    if tend.call(receiver, done.stdout.strip()):
        return 0
    print(f"tend: the call to {receiver} failed, the next round sends it again", file=sys.stderr)
    return 1
