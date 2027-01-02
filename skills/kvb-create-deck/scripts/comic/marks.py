"""The marks of a change as its commits, the review and GitHub hold them, never typed."""

from __future__ import annotations

import re
import sys
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[3]
sys.path.append(str(SKILLS / "kvb-check-score" / "scripts"))

import backfill
from comic.content import Stop

KEYS = ("fix", "break", "tokens", "velocity", "security", "legal", "architecture", "ux", "branch", "history", "autonomy", "score", "gate")
NOTHING = ("–", "-")
RED, YELLOW, GREEN, STOPPED, SKIPPED = "red", "yellow", "green", "stopped", "skipped"
CLEAN, UNREVIEWED = "clean", "unreviewed"
ASKING = (YELLOW, STOPPED)
GATE = "Gate"
AUTONOMY = re.compile(r"^[ \t]*🔌 autonomy (\d+ %)", re.MULTILINE)
GATES = {"✅": GREEN, "⚠️": YELLOW, "⛔": RED}
REVIEWS = {CLEAN: GREEN, "blocked": RED, "waived": YELLOW}
ENDS = {"success": GREEN, "failure": RED, "timed_out": RED, "startup_failure": RED, "action_required": YELLOW,
        "cancelled": STOPPED, "stale": STOPPED, "skipped": SKIPPED, "neutral": SKIPPED}


def lines_of(text: str) -> dict[str, str]:
    """Returns:
        Per label of a score block in the text its value.
    """
    return {match[2]: match[3].strip() for match in map(backfill.LINE.fullmatch, map(str.strip, text.split("\n"))) if match}


def marks_of(message: str) -> dict[str, str]:
    """Args:
        message: a commit message.

    Returns:
        Per key of KEYS what the score block of the message says, as it
        stands there; a value nobody measured is left out.
    """
    named, extras = backfill.aliases(backfill.load_labels(backfill.LABELS))
    found = backfill.parse(message, named, extras, set())
    if found is None:
        return {}
    gates = {label: value for label, value in lines_of(message).items() if label == GATE}
    alone = AUTONOMY.search(message)
    told = {} if alone is None else {"autonomy": alone[1]}
    told |= {named[label] if label in named else label.lower(): value for label, value in {**lines_of(found[1]), **gates}.items()}
    return {key: told[key] for key in KEYS if key in told and told[key] not in NOTHING}


def gate(marks: dict[str, str]) -> str | None:
    """Returns:
        The light of the gate line, YELLOW for a sign nobody knows, None
        without a gate line.
    """
    if "gate" not in marks:
        return None
    return next((state for sign, state in GATES.items() if marks["gate"].startswith(sign)), YELLOW)


def run_state(status: str, conclusion: str | None) -> str:
    if status != "completed":
        return YELLOW
    if conclusion not in ENDS:
        raise Stop(f"a run on GitHub ended with {conclusion}, which nobody gave a light yet: add it to ENDS of marks.py")
    return ENDS[conclusion]


def head_marks(facts: dict) -> dict[str, str]:
    """Returns:
        The marks of the head, none when its message has no score block: what
        an earlier commit measured tells nothing about it.
    """
    return next((commit["marks"] for commit in facts["commits"] if commit["sha"] == facts["head"]), {})


def light(facts: dict) -> str | None:
    """Args:
        facts: with the head, every commit that carries a score block, the
            verdict of the review stamp, None without one, and the runs on
            GitHub with their state.

    Returns:
        RED when the gate of the head, the review or a run is, YELLOW when
        one of them is or a run was stopped; GREEN when none is, the head has
        a gate and its review stamp is clean, as anybody can type a gate into
        a message; UNREVIEWED when only a green run stands beside that gate;
        else None: nobody measured.
    """
    checks = {*(run["state"] for run in facts["runs"]), *([REVIEWS[facts["review"]]] if facts["review"] in REVIEWS else [])}
    said = gate(head_marks(facts))
    if RED in (*checks, said):
        return RED
    if checks.union([said]).intersection(ASKING):
        return YELLOW
    if said is None or GREEN not in checks:
        return None
    return GREEN if facts["review"] == CLEAN else UNREVIEWED
