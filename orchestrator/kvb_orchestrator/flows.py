from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, deque
from dataclasses import dataclass
from pathlib import Path

from .sqlitedb import Database

FLOWS_DB = "flows.db"
FLOWS_SPOOL = "flows"
KIND = "flow"
ACTIONS = ("add", "remove", "run")
RESULTS = ("merged", "waiting", "conflict", "up-to-date")
ITEM_KEYS = ("kind", "action", "repo", "from", "to")
REPO = re.compile(r"/[^\x00-\x1f\x7f]{0,4095}")
BRANCH = re.compile(r"(?![-/])(?!.*\.\.)(?!.*@\{)(?!.*//)(?!.*\.lock(?:/|$))[^\x00-\x20\x7f~^:?*\[\\]{1,255}(?<![/.])")
COLUMNS = "id, repo, source, target, created_ts, added_by, mirrored, last_run, result, reason, files, behind, heads"
SCHEMA = (
    ("CREATE TABLE IF NOT EXISTS edges (id INTEGER PRIMARY KEY AUTOINCREMENT, repo TEXT NOT NULL, source TEXT NOT NULL, target TEXT NOT NULL, "
     "created_ts REAL NOT NULL, added_by TEXT NOT NULL, proof TEXT, mirrored INTEGER NOT NULL, last_run REAL, result TEXT, reason TEXT, files TEXT, "
     "behind INTEGER, heads TEXT, UNIQUE (repo, source, target))"),
)


class Refused(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class NewEdge:
    """Args:
        repo: the absolute path of the repository's main worktree.
        source: the branch that flows.
        target: the branch it flows into.
        added_by: operator for a signed hub change, else the caller.
        proof: the passkey proof of a hub change, None from the host.
        now: the moment it is added at.
    """

    repo: str
    source: str
    target: str
    added_by: str
    proof: dict | None
    now: float


@dataclass(frozen=True, slots=True)
class Run:
    """Args:
        edge: the id of the edge that ran.
        result: one of RESULTS.
        reason: why the edge waits or conflicts, "" otherwise.
        files: the conflicting files, [] unless result is conflict.
        behind: the commits the target lacked, None when a branch is
            missing.
        heads: "<source sha> <target sha>" of a conflict, so the next run
            retries only once either side moved; None otherwise.
        now: the moment of the run.
    """

    edge: int
    result: str
    reason: str
    files: list[str]
    behind: int | None
    heads: str | None
    now: float


def shape_problem(repo: object, source: object, target: object) -> str | None:
    """Returns:
        Why repo is no absolute path or source or target no local branch
        name git accepts, None when all three fit.
    """
    if not isinstance(repo, str) or not REPO.fullmatch(repo):
        return "repo must be the absolute path of the repository's main worktree"
    for name, value in (("from", source), ("to", target)):
        if not isinstance(value, str) or not BRANCH.fullmatch(value):
            return f"{name} must be a local branch name"
    return None


def reaches(edges: list[dict], start: str, goal: str) -> bool:
    """Args:
        edges: the edges of one repository, each with from and to.

    Returns:
        Whether goal is start or follows from it along the edges, over any
        number of hops.
    """
    after: dict[str, list[str]] = {}
    for edge in edges:
        after.setdefault(edge["from"], []).append(edge["to"])
    seen, pending = {start}, deque([start])
    while pending:
        branch = pending.popleft()
        if branch == goal:
            return True
        for following in after.get(branch, []):
            if following not in seen:
                seen.add(following)
                pending.append(following)
    return False


def refusal(edges: list[dict], repo: str, source: str, target: str) -> str | None:
    """Args:
        edges: every stored edge, each with repo, from and to.

    Returns:
        Why the edge source -> target of repo may not be added: its shape,
        an edge onto itself, a second identical edge or one that closes a
        cycle, directly or over other edges; None when it may.
    """
    problem = shape_problem(repo, source, target)
    if problem:
        return problem
    if source == target:
        return f"{source} cannot flow into itself"
    mine = [edge for edge in edges if edge["repo"] == repo]
    if any(edge["from"] == source and edge["to"] == target for edge in mine):
        return f"{source} already flows into {target}"
    if reaches(mine, target, source):
        return f"{source} -> {target} closes a cycle: {target} already flows into {source}"
    return None


def branch_ranks(edges: list[dict]) -> dict[str, int]:
    """Args:
        edges: the edges of one repository by id.

    Returns:
        The place of each branch in topological order; the branches on a
        cycle and those behind it have none.
    """
    incoming = Counter(edge["to"] for edge in edges)
    ready = deque(node for node in sorted({branch for edge in edges for branch in (edge["from"], edge["to"])}) if incoming[node] == 0)
    rank: dict[str, int] = {}
    while ready:
        node = ready.popleft()
        rank[node] = len(rank)
        for edge in edges:
            if edge["from"] == node:
                incoming[edge["to"]] -= 1
                if incoming[edge["to"]] == 0:
                    ready.append(edge["to"])
    return rank


def ordered(edges: list[dict]) -> list[dict]:
    """Returns:
        The edges per repository in topological order of their branches, so
        an edge into a branch comes before every edge out of it; ties by id.

    Raises:
        Refused when the edges of a repository hold a cycle, which refusal()
        keeps out of the store.
    """
    result = []
    for repo in sorted({edge["repo"] for edge in edges}):
        mine = sorted((edge for edge in edges if edge["repo"] == repo), key=lambda edge: edge["id"])
        rank = branch_ranks(mine)
        if any(edge["to"] not in rank for edge in mine):
            raise Refused(f"the flows of {repo} hold a cycle")
        result += sorted(mine, key=lambda edge: (rank[edge["from"]], rank[edge["to"]], edge["id"]))
    return result


def item(action: object, repo: object, source: object, target: object) -> dict:
    """Returns:
        The item the operator's passkey signs for one flow change: add or
        remove the edge source -> target of repo, or run it now.
    """
    return {"kind": KIND, "action": action, "repo": repo, "from": source, "to": target}


def item_problem(change: object) -> str | None:
    if not isinstance(change, dict) or tuple(change) != ITEM_KEYS or change["kind"] != KIND:
        return f"a flow change holds exactly {', '.join(ITEM_KEYS)} with kind {KIND}"
    if change["action"] not in ACTIONS:
        return f"action must be one of {', '.join(ACTIONS)}"
    return shape_problem(change["repo"], change["from"], change["to"])


def edge_of(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"], "repo": row["repo"], "from": row["source"], "to": row["target"], "created_ts": row["created_ts"], "by": row["added_by"],
        "mirrored": bool(row["mirrored"]), "last_run": row["last_run"], "result": row["result"], "reason": row["reason"],
        "files": json.loads(row["files"]) if row["files"] is not None else [], "behind": row["behind"], "heads": row["heads"],
    }


class Flows(Database):
    """Args:
        file: the flows database beside the hub's other databases; the hub
            writes it after a passkey signature, flow.py of kvb-git-flow on
            the host.
    """

    def __init__(self, file: Path) -> None:
        super().__init__(file, SCHEMA)

    def listed(self) -> list[dict]:
        """Returns:
            Every edge by id: id, repo, from, to, created_ts, by, mirrored,
            last_run, result (one of RESULTS, None before the first run),
            reason, files (the conflicting ones), behind (the commits the
            target lacked at the last run) and heads (source and target
            sha of the last conflict).
        """
        with self.reading() as db:
            return [edge_of(row) for row in db.execute(f"SELECT {COLUMNS} FROM edges ORDER BY id")]

    def find(self, repo: str, source: str, target: str) -> dict | None:
        return next((edge for edge in self.listed() if (edge["repo"], edge["from"], edge["to"]) == (repo, source, target)), None)

    # Exception: quoted, as Python 3.10 cannot parse the star and flow.py of kvb-git-flow loads this file on the host.
    def add(self, *fields: "*tuple[str, str, str, str, dict | None, float]") -> dict:
        """Args:
            fields: the fields of NewEdge in their order, by position only.

        Returns:
            The stored edge; Refused with refusal()'s reason, decided under
            an immediate transaction so no other writer adds a closing edge
            meanwhile.
        """
        edge = NewEdge(*fields)
        with self.transaction() as db:
            db.execute("BEGIN IMMEDIATE")
            edges = [edge_of(row) for row in db.execute(f"SELECT {COLUMNS} FROM edges")]
            problem = refusal(edges, edge.repo, edge.source, edge.target)
            if problem:
                raise Refused(problem)
            cursor = db.execute(
                "INSERT INTO edges (repo, source, target, created_ts, added_by, proof, mirrored) VALUES (?, ?, ?, ?, ?, ?, 0)",
                (edge.repo, edge.source, edge.target, edge.now, edge.added_by, None if edge.proof is None else json.dumps(edge.proof)),
            )
            edge_id = cursor.lastrowid
        return self.get(edge_id)

    def get(self, edge_id: int) -> dict | None:
        return next((edge for edge in self.listed() if edge["id"] == edge_id), None)

    def remove(self, repo: str, source: str, target: str) -> dict:
        with self.transaction() as db:
            row = db.execute(f"SELECT {COLUMNS} FROM edges WHERE repo = ? AND source = ? AND target = ?", (repo, source, target)).fetchone()
            if row is None:
                raise Refused(f"{source} does not flow into {target} in {repo}")
            db.execute("DELETE FROM edges WHERE id = ?", (row["id"],))
        return edge_of(row)

    def mirror_done(self, edge_id: int) -> None:
        with self.transaction() as db:
            db.execute("UPDATE edges SET mirrored = 1 WHERE id = ?", (edge_id,))

    def record(self, *fields: "*tuple[int, str, str, list[str], int | None, str | None, float]") -> None:
        """Args:
            fields: the fields of Run in their order, by position only.
        """
        run = Run(*fields)
        if run.result not in RESULTS:
            raise Refused(f"result must be one of {', '.join(RESULTS)}")
        with self.transaction() as db:
            db.execute("UPDATE edges SET last_run = ?, result = ?, reason = ?, files = ?, behind = ?, heads = ? WHERE id = ?",
                       (run.now, run.result, run.reason, json.dumps(run.files), run.behind, run.heads, run.edge))
