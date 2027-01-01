from __future__ import annotations

import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from hub_case import HubCase
from kvb_orchestrator import cloudagents, github, wiplimit

VIEW = (Path(__file__).resolve().parent / "board_view.js").read_text(encoding="utf-8")
BACKLOG = (Path(__file__).resolve().parent / "backlog_view.js").read_text(encoding="utf-8")
RUNNING, WAITING, DONE, REMOTE = 110, 70, 80, 40
AGENTS = ("Main", "Skills", "Core", "Shop", "Quality")
SESSIONS = {f"s-{name.lower()}-0001": name for name in AGENTS}
TITLES = ("Repair the login of the shop behind the proxy", "Read the logs of the nightly installation", "Split the module of the settings", "Write the test for the broken pin",
          "Compare the two ways to store a session", "Draw the page of the accounts again")
NOW = datetime.now(UTC).replace(microsecond=0)


def moment(minutes: int) -> str:
    return (NOW - timedelta(minutes=minutes)).isoformat().replace("+00:00", "Z")


def task(index: int, status: str) -> dict:
    worker = AGENTS[index % len(AGENTS)]
    row = {"roles": {worker: "RA"}, "status": status, "title": f"{TITLES[index % len(TITLES)]}, part {index}", "worker": worker, "start": moment(600 - index), "branch": f"feature/{status}-{index}"}
    return {**row, **({"prio": index % 5 + 1} if index % 6 == 0 else {}), **({"end": moment(index)} if status == "done" else {})}


def register() -> dict[str, dict]:
    counts = {"running": RUNNING, "queued": WAITING, "done": DONE}
    return {f"{status}/task-{index:03d}": task(index, status) for status, count in counts.items() for index in range(count)}


def lane(index: int, fields: dict) -> dict:
    """Args:
        index: its place in the list.
        fields: the fields that set its board column.

    Returns:
        A lane of cloud-agents.json as client/cloud_agents.py writes it.
    """
    topic = f"remote-topic-{index:02d}"
    plain = {"topic": topic, "state": "working", "repository": "o/r", "account": "account-1", "url": f"https://claude.ai/code/session_{index:08d}", "owner": AGENTS[index % len(AGENTS)], "model": "opus",
             "goal": f"{TITLES[index % len(TITLES)]}, sent out", "branch": f"claude/{topic}", "start": (NOW - timedelta(hours=3)).timestamp(), "beat": (NOW - timedelta(minutes=index + 1)).timestamp(),
             "subagents": [], "questions": [], "messages": [], "package": {}, "pull": None}
    return {**plain, **fields}


def pull(number: int, draft: bool) -> dict:
    return {"number": number, "url": f"https://github.com/o/r/pull/{number}", "draft": draft, "checks": "success"}


STATES = (
    {"state": "needs you", "questions": [{"id": "q1", "to": "operator", "kind": "access", "text": "May I read the second repository?", "way": "I go on without it"}]},
    {"state": "handed over", "package": {"state": "checked"}},
    {"state": "working", "pull": pull(901, False)},
    {"state": "merged", "pull": pull(902, False)},
    {"state": "not started"},
    {"state": "working", "subagents": [{"state": "running", "text": "reads the tests"}, {"state": "done", "text": "wrote the notes"}]},
)


def remote_agents(count: int) -> dict:
    lanes = [lane(index, STATES[index] if index < len(STATES) else {}) for index in range(count)]
    return {"version": cloudagents.VERSION, "t": NOW.timestamp(), "checked": NOW.timestamp(), "error": "", "lanes": lanes, "more": 0, "accounts": []}


LEDGERS = {"s-main-0001": [{"units": 1.0, "family": "opus", "name": "reads the page styles"}, {"units": 0.5, "family": "sonnet", "name": "runs the tests"}],
           "s-core-0001": [{"units": 0.25, "family": "haiku", "name": "lists the pins"}]}


def fill(case: HubCase, rows: dict[str, dict], lanes: int) -> None:
    """Args:
        case: a hub test before its page loads.
        rows: the register rows.
        lanes: how many remote agents its list holds.
    """
    claims = {f"skills/{name.lower()}/claim.json": {"name": name, "session": session, "since": moment(60), "beat": NOW.timestamp()} for session, name in SESSIONS.items()}
    case.write_council({"rasci.json": rows, **claims})
    folder = case.council / wiplimit.LEDGERS
    folder.mkdir(parents=True, exist_ok=True)
    for session, live in LEDGERS.items():
        (folder / f"{session}.json").write_text(json.dumps({"live": live, "stopped": []}), encoding="utf-8")
    listed = case.kept / github.GITHUB
    listed.mkdir(parents=True, exist_ok=True)
    (listed / cloudagents.CLOUD_FILE).write_text(json.dumps(remote_agents(lanes)), encoding="utf-8")


def queue(case: HubCase) -> None:
    """Args:
        case: gets a waiting list that starts nothing, with every place
            taken and one account near its limit.
    """
    now = time.time()
    warned = "account-2 has used 86 percent of its week; from 85 percent on the Regular lane starts nothing new"
    accounts = [
        {"label": "account-1", "week": 41.0, "measured": now, "resets": now + 300000, "out": None, "level": "open", "reason": ""},
        {"label": "account-2", "week": 86.0, "measured": now, "resets": now + 300000, "out": now + 36000, "level": "warning", "reason": warned},
    ]
    reason = "25 places are free to use below the limit 25 of Remote, and 25 open already"
    (case.kept / github.GITHUB / cloudagents.QUEUE_FILE).write_text(json.dumps({"v": 1, "at": now, "limit": 25, "places": 25, "reason": reason, "tasks": [], "accounts": accounts, "lanes": {}, "starts": {}, "working": []}), encoding="utf-8")
