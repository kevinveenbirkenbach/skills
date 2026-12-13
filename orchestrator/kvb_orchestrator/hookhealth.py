from __future__ import annotations

from dataclasses import dataclass, field

from .council import agent
from .presence import BUSY, status_time

HOOK_SILENCE = 600


@dataclass
class HookSeen:
    """Args:
        since: epoch seconds the hub started; no session is judged on a
            silence older than that, so a hub restart flags nobody.
        at: epoch seconds of the latest /api/asks/ran report per session id,
            which every tool call of a hooked session sends.
        modes: the latest {"mode", "probe"} a report carried per session id
            (requirement 283), agentmode.reported().
    """

    since: float
    at: dict[str, float]
    modes: dict[str, dict] = field(default_factory=dict)

    def see(self, session: str, now: float, mode: dict | None = None) -> None:
        """Exception: the maps are replaced, never changed in place, so a
        reader iterating the old one never sees it change.

        Args:
            session: the reporting session id.
            now: epoch seconds of the report.
            mode: the report's checked mode, None when it carried none; the
                session's last mode then stays.
        """
        self.at = {**{sid: at for sid, at in self.at.items() if now - at <= HOOK_SILENCE}, session: now}
        kept = {sid: held for sid, held in self.modes.items() if sid in self.at}
        self.modes = {**kept, session: mode} if mode is not None else kept


def hooks_down(sessions: dict[str, dict], seen: HookSeen, now: float) -> list[dict]:
    """Args:
        sessions: read_snapshot() of the agent sessions.
        seen: the hub's HookSeen.
        now: epoch seconds.

    Returns:
        {"agent", "session"} per running busy session, sorted by agent, whose
        latest hook report, the hub's start and its last status change all
        lie more than HOOK_SILENCE back: busy that long without a single hook
        report, its hooks are not loaded. Sessions in auto mode that raise no
        ask stay off the list while their hooks report.
    """
    down = [
        {"agent": agent(record.get("name")) or sid, "session": sid}
        for sid, record in sessions.items()
        if record.get("running") is True and record.get("status") == BUSY
        and now - max(seen.at.get(sid, seen.since), seen.since, status_time(record) or seen.since) > HOOK_SILENCE
    ]
    return sorted(down, key=lambda entry: (entry["agent"], entry["session"]))
