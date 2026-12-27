from __future__ import annotations

from pathlib import Path

from .council import agent
from .names import SESSION_ID
from .presence import IDLE, status_time
from .skill_scripts import script_module

LISTENERS_SCRIPT = "kvb-org-organize/scripts/listeners.py"


def deaf_agents(skills: Path, council: Path, sessions: dict[str, dict], now: float) -> list[dict]:
    """Args:
        skills: the installed skills directory, the hub's --skills mount.
        council: the council directory that holds the listeners' pid files.
        sessions: read_snapshot() of the agent sessions.
        now: epoch seconds.

    Returns:
        {"agent", "session"} per running idle session, sorted by agent, that
        has been idle for the installed listeners.py's DEAF_SECONDS and whose
        listener beat listeners.deaf() finds too old or missing: nothing wakes
        it for a radio call. A busy session takes its rows from its own tool
        hooks, and its listener ends when it wakes it, so only idle ones
        count. Only Claude Code sessions run a listener: a record with a
        runtime (another runtime registered it, e.g. codex) is never deaf.
        Empty while listeners.py is missing or lacks the rule.
    """
    module = script_module(skills / LISTENERS_SCRIPT)
    rule, folder, wait = (getattr(module, name, None) for name in ("deaf", "FOLDER", "DEAF_SECONDS"))
    if not callable(rule) or not isinstance(folder, str) or not isinstance(wait, int | float):
        return []
    deaf = [
        {"agent": agent(record.get("name")) or sid, "session": sid}
        for sid, record in sessions.items()
        if SESSION_ID.fullmatch(sid) and record.get("running") is True and record.get("status") == IDLE and record.get("runtime") is None
        and now - (status_time(record) or 0) > wait and rule(council / folder / f"{sid}.pid", now)
    ]
    return sorted(deaf, key=lambda entry: (entry["agent"], entry["session"]))
