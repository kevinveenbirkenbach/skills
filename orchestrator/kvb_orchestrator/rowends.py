from __future__ import annotations

from pathlib import Path

from .skill_scripts import script_module

FAILURES = "kvb-org-operator/scripts/failures.py"
WEEKS_SHOWN = 4


def word_args(skills: Path, why: str, output: str) -> list[str]:
    """Args:
        skills: the installed skills directory.

    Returns:
        The --word of operator.py failed when the output, which never leaves
        the hub, tells another word than why alone; none while the installed
        skill has no failures.py.
    """
    module = script_module(skills / FAILURES)
    word = module.word_of(why, output) if module else ""
    return [f"--word={word}"] if module and word != module.word_of(why, "") else []


def weekly(skills: Path, register: dict[str, dict]) -> list[dict]:
    """Args:
        skills: the installed skills directory.
        register: the tasks of the agents' register.

    Returns:
        The failed rows per week, agent and word as failures.py counts them,
        of the newest WEEKS_SHOWN weeks that had any; none while the
        installed skill has no failures.py.
    """
    module = script_module(skills / FAILURES)
    rows = module.weekly(register) if module else []
    shown = list(dict.fromkeys(row["week"] for row in rows))[:WEEKS_SHOWN]
    return [row for row in rows if row["week"] in shown]
