from __future__ import annotations

from .council import HUMAN, ordered
from .errors import ToolError

NIGHTS = {
    "drain": (["drain"], "Operator ran kvb-org-drain in the Orchestrator: run kvb-agent-drain; verify with night.py status."),
    "suspend": (["suspend"], "Operator ran kvb-org-suspend in the Orchestrator: run kvb-agent-suspend; verify with night.py status."),
    "resume": (["resume"], "Operator ran kvb-org-resume: run kvb-agent-resume; verify with night.py status."),
}
ALONE = {action: f"Operator chose {action} for you alone in the Orchestrator: run kvb-agent-{action}; verify with night.py status." for action in NIGHTS}


def distinct_sessions(agents: object) -> list[str]:
    if not isinstance(agents, list) or not all(isinstance(sid, str) for sid in agents) or len(set(agents)) != len(agents):
        raise ToolError("agents must be a list of distinct session ids")
    return agents


def night_targets(action: str, payload: dict, claims: list[dict]) -> list[str]:
    """Args:
        action: the board action.
        payload: the request; its optional "agents" lists the session ids a
            night action is limited to.
        claims: the council's claims; only a claimed agent's session can be
            chosen.

    Returns:
        The chosen session ids, sorted; empty for every agent.
    """
    agents = distinct_sessions(payload.pop("agents", []))
    if agents and action not in NIGHTS:
        raise ToolError(f"agents apply only to {', '.join(NIGHTS)}")
    known = {claim["session"] for claim in claims if claim["agent"] != HUMAN and claim["session"] != "-"}
    unknown = [sid for sid in agents if sid not in known]
    if unknown:
        raise ToolError(f"no claimed agent has the session {', '.join(unknown)[:300]}")
    return sorted(agents)


def reached(agents: list[str], claims: list[dict]) -> list[str]:
    """Args:
        agents: the night_targets() of the action.
        claims: the council's claims.

    Returns:
        The radio addresses a night action is told to, the operator's own
        left out.
    """
    return ordered({claim["address"] for claim in claims if claim["address"] and claim["agent"] != HUMAN and (not agents or claim["session"] in agents)})
