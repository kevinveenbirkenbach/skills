from __future__ import annotations

import datetime
import json
from pathlib import Path

from queue_fake import FAKE_QUEUE
from review_support import store_module
from test_hub_queue_overlay import fake_queue

HEADS = {"running": "e7a0755c85d1c17bcdd24a7dc622681e2af5fc2a", "waiting": "5b1e6fd3a7c0e2d94f8a61b3c2d7e9f0a1b2c3d4", "stamped": "ff5731c77d13db964854912057ed09267431b6d9"}
PLACES = {"running": "worktrees/github.com/me/demo/feature", "waiting": "worktrees/github.com/me/demo/feature-done", "stamped": "worktrees/x/y/lone"}
RUNS = {"running": "a" * 16, "waiting": "b" * 16, "stamped": "c" * 16}
TREES = {name: head[::-1] for name, head in HEADS.items()}
BASE = "1" * 40
REASON = "waits for RAM: the review slot is taken"
GB = 1024**3
BOOKED = {"review-1": 12 * GB, "review-2": 3 * GB}
STATES = {
    "running": [("security", "clean", 540, 300), ("quality", "running", 300, None), ("secrets", "waiting", None, None), ("principles", "findings", 600, 540)],
    "waiting": [("security", "waiting", None, None), ("quality", "skipped", None, None)],
    "stamped": [("security", "clean", 1500, 1200), ("quality", "clean", 1200, 960)],
}


def record(name: str, root: Path, now: float) -> dict:
    """Args:
        name: a key of RUNS.
        root: the folder the branch tree fixture lies in.
        now: epoch seconds.

    Returns:
        The run as review_progress.py keeps it.
    """
    lenses = [{"name": lens, "state": state, "started": None if begun is None else now - begun, "ended": None if over is None else now - over, "reason": ""} for lens, state, begun, over in STATES[name]]
    owner = {"job": "review-0", "agent": "Cid", "session": "s-cid", "repository": "y"} if name == "stamped" else {"job": None, "agent": None, "session": None, "repository": None}
    return {"repo": str(root / PLACES[name]), "target": f"range {BASE}..HEAD", "base": BASE, "head": HEADS[name], "tree": TREES[name], "files": 12, "tier": "medium", "occasion": "push", "announced": now - 1800, "lenses": lenses, **owner}


def entries(root: Path, now: float) -> list[dict]:
    """Returns:
        The queue.json entries: a running and a waiting review and a waiting
        test that queue.py places before it.
    """
    shared = {"granted": None, "hotfix": None, "status": "waiting"}
    review = {**shared, "kind": "review", "repository": "demo", "cmd": "python3 -I review.py held-base --repo /x"}
    return [
        {**review, "id": "review-1", "seq": 1, "task": "work/a", "name": "Ann", "session": "s-ann", "status": "active", "enqueued": now - 700, "granted": now - 600, "held_ram": 1.5,
         "workdir": str(root / PLACES["running"]), "cmd": f"{review['cmd']} --run {RUNS['running']}"},
        {**review, "id": "review-2", "seq": 2, "task": "work/b", "name": "Bob", "session": "s-bob", "enqueued": now - 500, "reason": REASON,
         "workdir": str(root / PLACES["waiting"]), "cmd": f"{review['cmd']} --run {RUNS['waiting']}"},
        {**shared, "id": "test-3", "seq": 3, "kind": "test", "task": "work/c", "name": "Cid", "session": "s-cid", "enqueued": now - 400, "cmd": "make test", "workdir": "/repo"},
    ]


def rows() -> list[dict]:
    """Returns:
        What the fake `queue.py list --json` prints: test-3 before review-2.
    """
    shared = {"kind": "review", "trace": [], "class": "feature", "prio": None, "wsjf": None, "waited_s": 60, "eta_s": None, "override": False, "reason": ""}
    need = {"cpu_percent": 20.0, "disk_bytes": 0}
    return [
        {**shared, "position": "run", "id": "review-1", "task": "work/a", "agent": "Ann", "session": "s-ann", "status": "active", "needs": {**need, "ram_bytes": BOOKED["review-1"]}},
        {**shared, "position": 1, "id": "test-3", "kind": "test", "task": "work/c", "agent": "Cid", "session": "s-cid", "status": "waiting", "needs": {**need, "ram_bytes": GB}},
        {**shared, "position": 2, "id": "review-2", "task": "work/b", "agent": "Bob", "session": "s-bob", "status": "waiting", "reason": REASON, "needs": {**need, "ram_bytes": BOOKED["review-2"]}},
    ]


def stored(council: Path, section: str, values: dict[str, dict], at: float) -> None:
    store = store_module()
    with store.opened(council / store.NAME) as connection:
        store.written(connection, section, [(key, value, None) for key, value in values.items()], at=at)


def iso(at: float) -> str:
    return datetime.datetime.fromtimestamp(at, datetime.UTC).isoformat(timespec="seconds")


def stamp(council: Path, name: str, verdict: str, at: float) -> None:
    stored(council, "stamps", {TREES[name]: {"verdict": verdict, "stamped": iso(at)}}, at)


def install(case: object, now: float) -> Path:
    """Args:
        case: a HubCase; its hub gets the branch tree fixture, the queue of
            entries(), the fake queue.py and the review store of RUNS.
        now: epoch seconds of the fixture.

    Returns:
        The folder the branch tree fixture lies in.
    """
    root = case.write_tree()
    case.write_council({"rasci.json": {}, "queue.json": {"seq": 3, "entries": entries(root, now)}})
    script = fake_queue(case.state.parent / "fake-skills", FAKE_QUEUE, rows())
    for name in ("learned.json", "priority.json"):
        script.with_name(name).write_text(json.dumps([]), encoding="utf-8")
    case.httpd.hub.queue_order.script = script
    stored(case.council, "runs", {RUNS[name]: record(name, root, now) for name in RUNS}, now - 60)
    stamp(case.council, "stamped", "clean", now - 30)
    return root
