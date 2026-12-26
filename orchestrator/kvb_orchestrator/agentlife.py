from __future__ import annotations

from collections.abc import Iterable
from typing import NamedTuple

from .council import agent
from .names import Directory
from .records import epoch, iso_epoch

SUBAGENT = "subagent"


class Signs(NamedTuple):
    """Args:
        beats: presence.beats(), the newest heartbeat per agent name.
        news: the council's news.jsonl rows, radio posts and calls.
        asks: every ask record, with session and created_ts.
        decisions: every decision record, with agent and created_ts.
        reviews: every review card, with agent, agent_session and created.
        queue: crons.queue_entries(), each (entry, enqueue time).
        changes: events.Watch.listed(), the register changes, with agent
            and ts.
    """

    beats: dict[str, float]
    news: list[dict]
    asks: list[dict]
    decisions: list[dict]
    reviews: list[dict]
    queue: list[tuple[dict, float]]
    changes: list[dict]

    def named(self) -> Iterable[tuple[str, float | None]]:
        yield from self.beats.items()
        yield from ((agent(row.get("from")), epoch(row.get("ts"))) for row in self.news)
        yield from ((agent(record.get("agent")), epoch(record.get("created_ts"))) for record in self.decisions)
        yield from ((agent(record.get("agent")), iso_epoch(record.get("created"))) for record in self.reviews if not record.get("agent_session"))
        yield from ((agent(entry.get("name")), created) for entry, created in self.queue if not entry.get("session"))
        yield from ((agent(row.get("agent")), epoch(row.get("ts"))) for row in self.changes)

    def sessions(self) -> Iterable[tuple[str, float | None]]:
        yield from ((record.get("session"), epoch(record.get("created_ts"))) for record in self.asks)
        yield from ((record.get("agent_session"), iso_epoch(record.get("created"))) for record in self.reviews if record.get("agent_session"))
        yield from ((entry.get("session"), created) for entry, created in self.queue if entry.get("session"))


def newest(signs: Signs, directory: Directory) -> dict[str, float]:
    """Returns:
        Per node key (Directory.key() of a name at its time, or a session
        id) the newest sign of life (requirement 262): heartbeat, radio post
        or call, ask, decision or review card, queue job or register change.
    """
    found: dict[str, float] = {}

    def see(key: object, ts: float | None) -> None:
        if isinstance(key, str) and key and ts is not None:
            found[key] = max(ts, found.get(key, ts))

    for name, ts in signs.named():
        if name and ts is not None:
            see(directory.key(name, ts), ts)
    for session, ts in signs.sessions():
        see(session, ts)
    return found


def lived(nodes: list[dict], seen: dict[str, float], directory: Directory, end: float) -> list[dict]:
    """Args:
        nodes: graph.graph() nodes.
        seen: newest() of the hub's records.
        end: the window's end, the time a subagent's worker name is keyed at.

    Returns:
        The nodes, each with "seen", its newest sign of life in epoch
        seconds or None, and "subagent", whether it is a subagent, whose
        "parent" names the node it folds into; a subagent counts the signs of
        its worker name and of its parent, the session it runs and beats in.
    """
    def sign_of(node: dict) -> float | None:
        keys = [node["id"], directory.key(node["label"], end), node["parent"]] if node["kind"] == SUBAGENT else [node["id"]]
        stamps = [seen[key] for key in keys if key in seen]
        return max(stamps) if stamps else None

    return [{**node, "seen": sign_of(node), "subagent": node["kind"] == SUBAGENT} for node in nodes]
