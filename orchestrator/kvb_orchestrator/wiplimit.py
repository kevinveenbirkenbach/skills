from __future__ import annotations

import json
import math
import re
from pathlib import Path

from .errors import ToolError

WIP_ROUTE = "/api/wip"
DEFAULTS = {"per_session": 4, "hub": 12}
UNITS = {"opus": 1.0, "sonnet": 0.5, "haiku": 0.25}
BOUNDS = {"per_session": (1, 64), "hub": (1, 256)}
LEDGERS = "subagents"
SESSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
LEDGER_BYTES = 1 << 20
SESSIONS_SHOWN = 64


def wip_setting(raw: object) -> dict:
    """Args:
        raw: {per_session, hub}: the live subagents one session may hold and
            all sessions together, in model units (UNITS), each a whole
            number within BOUNDS.

    Returns:
        The setting; ToolError unless both are whole numbers within BOUNDS
        and per_session does not exceed hub.
    """
    if not isinstance(raw, dict) or set(raw) != set(DEFAULTS):
        raise ToolError("wip must hold exactly per_session and hub")
    for key, (low, high) in BOUNDS.items():
        value = raw[key]
        if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
            raise ToolError(f"wip.{key} takes a whole number of units from {low} to {high}")
    if raw["per_session"] > raw["hub"]:
        raise ToolError("wip.per_session must not exceed wip.hub")
    return {key: raw[key] for key in DEFAULTS}


def ledger_units(path: Path) -> tuple[int, float]:
    """Returns:
        (live subagents, their units) of one spawnguard.py ledger; (0, 0.0)
        for a link, a file above LEDGER_BYTES or one that does not read as
        {live: [{units}]}, where a row without finite units of 0 or more
        counts nothing.
    """
    try:
        if path.is_symlink() or path.stat().st_size > LEDGER_BYTES:
            return 0, 0.0
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return 0, 0.0
    rows = data.get("live") if isinstance(data, dict) and isinstance(data.get("live"), list) else []
    units = [row["units"] for row in rows if isinstance(row, dict) and isinstance(row.get("units"), (int, float)) and not isinstance(row["units"], bool)
             and math.isfinite(row["units"]) and row["units"] >= 0]
    return len(units), float(sum(units))


def live_sessions(council: Path) -> dict:
    """Args:
        council: the council root whose subagents/<session>.json ledgers the
            spawn gate keeps (requirement 326).

    Returns:
        {sessions: [{session, live, units}], units}: every session holding a
        live subagent, most units first, at most SESSIONS_SHOWN, and the
        units of all of them, for the board's "n of limit" (329 decision 4).
    """
    try:
        paths = sorted((council / LEDGERS).glob("*.json"))
    except OSError:
        paths = []
    found = []
    for path in paths:
        if SESSION.fullmatch(path.stem):
            live, units = ledger_units(path)
            if live:
                found.append({"session": path.stem, "live": live, "units": units})
    found.sort(key=lambda row: (-row["units"], row["session"]))
    return {"sessions": found[:SESSIONS_SHOWN], "units": sum(row["units"] for row in found)}


class WipLimit:
    council: Path

    def wip_view(self) -> dict:
        """Returns:
            {setting, units, defaults, live}: the signed WIP setting of
            requirement 329 the spawn gate reads (DEFAULTS until the operator
            signs one), the units each model counts, the defaults and
            live_sessions() of the council.
        """
        return {"setting": self.settings.get()["wip"], "units": dict(UNITS), "defaults": dict(DEFAULTS), "live": live_sessions(self.council)}
