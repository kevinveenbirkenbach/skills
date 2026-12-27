from __future__ import annotations

from .council import agent
from .errors import ToolError
from .hookhealth import HOOK_SILENCE, HookSeen

GUARDED = "guarded"
PARTLY = "partly guarded"
FREE = "free"
UNKNOWN = "unknown"
REPORTED = (GUARDED, PARTLY, FREE, UNKNOWN)
PROBES = ("blocked", "writable", "pending")
TONES = {GUARDED: "green", PARTLY: "orange", UNKNOWN: "orange", FREE: "red"}
RANK = {"green": 0, "orange": 1, "red": 2}
NONE = "none"
SANDBOX = "sandbox"
VM = "vm"
PARTLY_ISOLATED = "partly"
ISOLATIONS = (NONE, SANDBOX, VM)
FIELDS = ({"mode", "probe"}, {"mode", "probe", "isolation"})


def reported(value: object) -> dict:
    """Args:
        value: the "mode" a hook beat carries: {"mode", "probe"} or
            {"mode", "probe", "isolation"}, mode one of REPORTED, probe one of
            PROBES and isolation one of ISOLATIONS (requirement 310); a hook
            older than 310 sends no isolation.

    Returns:
        The same fields, checked; ToolError for anything else.
    """
    if not isinstance(value, dict) or set(value) not in FIELDS:
        raise ToolError("mode must be {mode, probe} or {mode, probe, isolation}")
    mode, probe = value["mode"], value["probe"]
    if mode not in REPORTED:
        raise ToolError(f"mode.mode must be one of {', '.join(REPORTED)}")
    if not isinstance(probe, str) or probe not in PROBES:
        raise ToolError(f"mode.probe must be one of {', '.join(PROBES)}")
    if "isolation" in value and value["isolation"] not in ISOLATIONS:
        raise ToolError(f"mode.isolation must be one of {', '.join(ISOLATIONS)}")
    return dict(value)


def isolation_of(held: dict) -> str:
    """Args:
        held: mode_of() of a session.

    Returns:
        What its avatar's isolation ring shows (requirement 310): UNKNOWN
        until the probe answers, PARTLY_ISOLATED for a partly guarded session,
        else the reported isolation; a hook older than 310 reports none, and
        then guarded means SANDBOX and free NONE, the two its mode implies.
    """
    if held["mode"] == UNKNOWN:
        return UNKNOWN
    if held["mode"] == PARTLY:
        return PARTLY_ISOLATED
    if "isolation" in held:
        return held["isolation"]
    return SANDBOX if held["mode"] == GUARDED else NONE


def mode_of(seen: HookSeen, session: str, now: float) -> dict:
    """Returns:
        The session's latest reported {"mode", "probe"} while its beat lies
        within HOOK_SILENCE, else UNKNOWN with probe "none": a session
        without a report for 10 minutes, or whose hook never sent a mode,
        shows as unknown.
    """
    at = seen.at.get(session)
    held = seen.modes.get(session)
    if at is None or held is None or now - at > HOOK_SILENCE:
        return {"mode": UNKNOWN, "probe": NONE}
    return held


def agent_modes(sessions: dict[str, dict], seen: HookSeen, now: float) -> list[dict]:
    """Args:
        sessions: read_snapshot() of the agent sessions.
        seen: the hub's HookSeen.
        now: epoch seconds.

    Returns:
        {"agent", "session", "mode", "probe", "tone", "isolation"} per
        running session, sorted by agent and session; tone is TONES of the
        mode, isolation its isolation_of().
    """
    rows = []
    for sid, record in sessions.items():
        if record.get("running") is not True:
            continue
        held = mode_of(seen, sid, now)
        rows.append({"agent": agent(record.get("name")) or sid, "session": sid, "mode": held["mode"], "probe": held["probe"], "tone": TONES[held["mode"]], "isolation": isolation_of(held)})
    return sorted(rows, key=lambda row: (row["agent"], row["session"]))


def worst(rows: list[dict]) -> str:
    """Args:
        rows: agent_modes().

    Returns:
        The worst tone of rows: red as soon as one agent is free, orange when
        one is partly guarded or unknown, green only when every agent is
        guarded; NONE without any agent.
    """
    if not rows:
        return NONE
    return max((row["tone"] for row in rows), key=RANK.__getitem__)


def mode_view(sessions: dict[str, dict], seen: HookSeen, now: float) -> dict:
    """Returns:
        {"agents": agent_modes(), "worst": worst() of them}, the state's
        agent_modes key.
    """
    rows = agent_modes(sessions, seen, now)
    return {"agents": rows, "worst": worst(rows)}
