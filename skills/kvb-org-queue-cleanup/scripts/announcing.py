from __future__ import annotations

from pathlib import Path
from types import ModuleType

NAMES_SHOWN = 6
NAME_WIDTH = 32
STATUS = f"python3 {Path(__file__).resolve().with_name('cleanup.py')} status"


def capped(radio: ModuleType, ids: list[str]) -> str:
    """Args:
        radio: radio.py of kvb-org-radio, here and in every function of this
            file.
        ids: job ids; those after NAMES_SHOWN are only counted.
    """
    hidden = len(ids) - NAMES_SHOWN
    shown = ", ".join(radio.council().short(radio.clip(i), NAME_WIDTH) for i in ids[:NAMES_SHOWN])
    return (shown or "none") + (f", +{hidden} more" if hidden > 0 else "")


def head(radio: ModuleType, state: dict) -> str:
    return f"queue cleanup {state['round']}, chair {radio.council().short(radio.clip(state['chair']), NAME_WIDTH)}"


def unclear(radio: ModuleType, state: dict) -> str:
    return f"; unclear, not deleted: {capped(radio, state['unclear'])}" if state["unclear"] else ""


def ask(radio: ModuleType, state: dict) -> str:
    odd = f", {state['malformed']} malformed entries" if state["malformed"] else ""
    return (
        f"{head(radio, state)}: no living process holds the lock of {len(state['jobs'])} queue jobs: {capped(radio, [job['id'] for job in state['jobs']])}. "
        f"A security at {radio.clock(state['deadline'])} names those still dead, deleted {state['window'] / 60:g} min after it; "
        f"nothing is signalled. {len(state['held'])} held and {len(state['unclear'])} unclear jobs{odd} stay; "
        f"{STATUS} lists them."
    )


def warn(radio: ModuleType, state: dict) -> str:
    return (
        f"{head(radio, state)}: still no living lock holder, deleted at {radio.clock(state['deadline'])}: {capped(radio, state['delete'])}; "
        f"held by a living process, not deleted: {capped(radio, state['held'])}{unclear(radio, state)}."
    )


ALARMS = {"need": ("pan-pan", ask), "warn": ("security", warn)}
