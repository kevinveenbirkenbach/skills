from __future__ import annotations

import json
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from . import datapages
from .artifacts import PUSH
from .council import agent
from .crons import outcome_of
from .previewing import MERGE
from .queue_order import live_ids
from .queuelist.rows import amount, text
from .tree import inside

KIND = "review"
STORE = "review.sqlite3"
WAITING, RUNNING, ENDED, STAMPED = "waiting", "running", "ended", "stamped"
OPEN = (WAITING, RUNNING)
LENS_STATES = (WAITING, RUNNING, "clean", "findings", "skipped")
WAIVED = "waived"
VERDICTS = ("clean", "blocked", WAIVED)
RECENT_SECONDS = 24 * 3600
RECORDS_READ = 200
TREE = re.compile(r"[0-9a-f]{40,64}")
RUN = re.compile(r"--run ([0-9a-f]{16})\Z")
OPENED = re.compile(r"\bgh pr create\b")
RUNS_QUERY = "SELECT key, value, at FROM records WHERE section = 'runs' ORDER BY at DESC LIMIT ?"
STAMPS_QUERY = "SELECT key, value, at FROM records WHERE section = 'stamps' AND key IN ({})"


def shaped(value: object) -> bool:
    """Returns:
        Whether a stored run is one review_progress.py writes, as far as the
        page needs it: its head, tree and lenses.
    """
    if not isinstance(value, dict) or not isinstance(value.get("lenses"), list) or amount(value.get("announced")) is None:
        return False
    tree = value.get("tree")
    if tree is not None and not (isinstance(tree, str) and TREE.fullmatch(tree)):
        return False
    return all(isinstance(lens, dict) and isinstance(lens.get("name"), str) and lens.get("state") in LENS_STATES for lens in value["lenses"])


def stamps_of(db: sqlite3.Connection, runs: dict[str, dict]) -> dict[str, dict]:
    """Returns:
        Per run id the stamp its tree got after the run was announced, a stamp
        being one with a verdict of VERDICTS.
    """
    trees = sorted({run["tree"] for run in runs.values() if isinstance(run.get("tree"), str)})
    rows = decoded(db.execute(STAMPS_QUERY.format(",".join("?" * len(trees))), trees))
    stamps = {key: (value, at) for key, value, at in rows if isinstance(value, dict) and value.get("verdict") in VERDICTS}
    return {key: stamps[run["tree"]][0] for key, run in runs.items() if run.get("tree") in stamps and stamps[run["tree"]][1] >= run["announced"]}


def selected(council: Path) -> tuple[dict[str, dict], dict[str, dict]]:
    """Args:
        council: the council directory that holds the review store.

    Returns:
        (runs, stamps): the RECORDS_READ newest run records by run id, newest
        first, and stamps_of() them; both {} without a store. The two selects
        read the primary key, never the lens results beside them.
    """
    if not (council / STORE).is_file():
        return {}, {}
    with closing(datapages.connect(council / STORE)) as db:
        runs = {key: {**value, "at": at} for key, value, at in decoded(db.execute(RUNS_QUERY, (RECORDS_READ,))) if shaped(value)}
        return runs, stamps_of(db, runs)


def decoded(rows: sqlite3.Cursor) -> list[tuple[str, object, float]]:
    """Returns:
        The rows whose key is a text, whose time is a number and whose value
        is JSON: every agent may write the store.
    """
    found = []
    for key, value, at in rows:
        if not isinstance(key, str) or amount(at) is None:
            continue
        try:
            found.append((key, json.loads(value), at))
        except (ValueError, TypeError, RecursionError):
            continue
    return found


def stored(council: Path) -> tuple[dict[str, dict], dict[str, dict]]:
    """Returns:
        selected(); both {} while the store cannot be read, so the hub's
        state builds without it and the runs show what the queue alone says.
    """
    try:
        return selected(council)
    except (sqlite3.Error, OSError):
        return {}, {}


def minutes(begun: object, over: object, now: float) -> int | None:
    start, end = amount(begun), amount(over)
    return None if start is None else max(0, int(((now if end is None else end) - start) // 60))


def lens_of(lens: dict, now: float) -> dict:
    return {"name": text(lens["name"]), "state": lens["state"], "minutes": minutes(lens.get("started"), lens.get("ended"), now), "reason": text(lens.get("reason"))}


def worktrees_of(tree: dict) -> list[tuple[str, str]]:
    """Returns:
        (repository name, path) of every worktree of the branch tree.
    """
    return [(repo["name"], worktree["path"]) for repo in tree.get("repos", []) for branch in repo["branches"] for worktree in branch["worktrees"]]


def repository(path: object, named: object, known: list[tuple[str, str]]) -> str:
    """Args:
        path: a directory of the reviewed work tree.
        named: the repository name the queue entry carries.
        known: worktrees_of() the branch tree.

    Returns:
        The tree's name of the repository whose worktree holds path, which
        the harbour's piers go by, else named.
    """
    held = [(len(place), name) for name, place in known if isinstance(path, str) and place and inside(path, place)]
    return max(held)[1] if held else text(named)


def described(run: str, record: dict, known: list[tuple[str, str]], now: float) -> dict:
    """Args:
        run: the run id, "" for a queue job of a review.py that keeps no
            record.
        record: its stored run, {} without one.

    Returns:
        What the record alone says of a run, the same fields for every run.
    """
    files = amount(record.get("files"))
    return {
        "id": run, "job": text(record.get("job")), "agent": agent(record.get("agent")), "session": text(record.get("session")),
        "repository": repository(record.get("repo"), record.get("repository"), known),
        "target": text(record.get("target")), "base": text(record.get("base")), "head": text(record.get("head")),
        "files": None if files is None else int(files), "tier": text(record.get("tier")), "state": ENDED, "place": None, "reason": "",
        "ram": {"booked": None, "peak": None}, "lenses": [lens_of(lens, now) for lens in record.get("lenses", [])], "verdict": "", "stamped": "",
    }


def places(entries: list[tuple[dict, float]], jobs: list[dict]) -> dict[str, int]:
    """Args:
        entries: the live queue entries with their enqueue time.
        jobs: queue_order's rows, none while queue.py lists none.

    Returns:
        Per waiting job its place counted from 1 over every waiting job of
        the queue: queue.py's own order, then the ones it has not listed yet
        by their enqueue time.
    """
    waiting = {entry["id"]: created for entry, created in entries if entry.get("status") != "active"}
    listed = [job["id"] for job in jobs if job["id"] in waiting]
    late = sorted(waiting.keys() - set(listed), key=lambda ident: (waiting[ident], ident))
    return {ident: place for place, ident in enumerate([*listed, *late], 1)}


def live(entry: dict, base: dict, place: int | None, booked: object) -> dict:
    """Args:
        entry: the queue entry of the run.
        base: described() of the run.
        place: its place in the line, None once it runs.
        booked: the RAM in bytes the queue books for it.

    Returns:
        The run as the queue holds it now: its peak is what its own hold
        measured in percent of this host's RAM, None until it settled.
    """
    waits, peak = entry.get("status") != "active", amount(entry.get("held_ram"))
    host = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    return {
        **base, "id": base["id"] or entry["id"], "job": entry["id"], "agent": agent(entry.get("name")), "session": text(entry.get("session")),
        "state": WAITING if waits else RUNNING, "place": place, "reason": text(entry.get("reason")) if waits else "",
        "ram": {"booked": amount(booked), "peak": None if peak is None else round(peak / 100 * host)},
    }


def over(run: dict, stamp: dict | None) -> dict:
    """Args:
        run: described() of a run the queue no longer holds.
        stamp: the stamp its tree got since, None without one.
    """
    if stamp is None:
        return run
    return {**run, "state": STAMPED, "verdict": stamp["verdict"], "stamped": text(stamp.get(WAIVED if stamp["verdict"] == WAIVED else STAMPED))}


def held(entries: list[tuple[dict, float]], jobs: list[dict], records: dict[str, dict], view: tuple[dict, float]) -> list[dict]:
    """Args:
        entries: the live queue entries with their enqueue time.
        jobs: queue_order's rows, none while queue.py lists none.
        records: the stored runs by run id.
        view: (worktrees_of() the branch tree, epoch seconds).

    Returns:
        The review runs the queue holds, the running ones first, then the
        waiting ones by their place.
    """
    line, booked, shown = places(entries, jobs), {job["id"]: job.get("needs", {}).get("ram_bytes") for job in jobs}, []
    for entry in (entry for entry, _ in entries if entry.get("kind") == KIND):
        named = RUN.search(str(entry.get("cmd")))
        run = named.group(1) if named else ""
        record = {"repo": entry.get("workdir"), **records.get(run, {}), "repository": entry.get("repository")}
        shown.append(live(entry, described(run, record, *view), line.get(entry["id"]), booked.get(entry["id"])))
    waiting = [run for run in shown if run["state"] == WAITING]
    return [run for run in shown if run["state"] == RUNNING] + sorted(waiting, key=lambda run: run["place"])


def past(records: dict[str, dict], stamps: dict[str, dict], shown: list[dict], view: tuple[dict, float]) -> list[dict]:
    """Args:
        records: the stored runs by run id, newest first.
        stamps: per run id the stamp its tree got since.
        shown: held() runs, whose heads are left out.
        view: (worktrees_of() the branch tree, epoch seconds).

    Returns:
        The runs that ended or got their stamp in the last RECENT_SECONDS,
        newest first and one per head. A run whose hold is gone before its
        lenses ended is left out, as nobody finishes it.
    """
    heads, found = {"", *(run["head"] for run in shown)}, []
    for key, record in ((key, record) for key, record in records.items() if view[1] - record["at"] < RECENT_SECONDS):
        run = described(key, record, *view)
        done = not any(lens["state"] in OPEN for lens in run["lenses"])
        if done and run["head"] not in heads:
            heads.add(run["head"])
            found.append(over(run, stamps.get(key)))
    return found


def listed(hub: object, queue: list[tuple[dict, float]], now: float) -> list[dict]:
    """Args:
        hub: the Hub.
        queue: crons.queue_entries() of its council.
        now: epoch seconds.

    Returns:
        Every review run (requirement 351), one dict of the same fields each:
        held(), then past(). The hub's state and /api/harbour both list
        these.
    """
    entries = [(entry, created) for entry, created in queue if outcome_of(entry) is None and isinstance(entry.get("id"), str)]
    records, stamps = stored(hub.council)
    view = (worktrees_of(hub.tree.get()), now)
    ordered = hub.queue_order.get(live=live_ids(queue), now=now)
    shown = held(entries, [] if ordered is None else ordered, records, view)
    return shown + past(records, stamps, shown, view)


def pushed(card: dict, scan: dict) -> list[str]:
    """Returns:
        The head of the worktree a push or a new pull request runs in, whose
        review the push hook asks for; [] for a card with another command.
    """
    command = card.get("command")
    if not isinstance(command, str) or not (PUSH.search(command) or OPENED.search(command)):
        return []
    trees = [tree for repo in scan.get("repos", []) for branch in repo["branches"] for tree in branch["worktrees"]]
    return [tree["head"] for tree in trees if tree["path"] and tree["path"] == card.get("worktree")]


def heads_of(card: dict, scan: dict) -> list[str]:
    """Args:
        card: a Match card.
        scan: the branch tree.

    Returns:
        The commits the card would send or merge: the one a merge preview
        brings in, the pinned or current head of every pull request it names,
        and pushed().
    """
    merge = card.get("merge")
    merged = [merge["target"]] if merge and merge.get("kind") == MERGE else []
    pulled = [diff["pinned"] or diff["head"] for diff in card.get("pr_diffs", [])]
    return [head for head in dict.fromkeys([*merged, *pulled, *pushed(card, scan)]) if head]


def with_heads(cards: list[dict], scan: dict) -> list[dict]:
    return [{**card, "heads": heads} if (heads := heads_of(card, scan)) else card for card in cards]
