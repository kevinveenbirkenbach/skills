from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from cloud_support import listed, stamp
from test_cloud_round import DOOR, PATIENCE, REPO_ROOT, TOKEN, CloudRoundCase

WAITING = REPO_ROOT / "skills" / "kvb-org-parallel" / "scripts" / "cloud_waiting.py"
OLD = "https://claude.ai/code/session_finished01"
WEEK = 7 * 86400


def number_of(topic: str) -> str:
    """Returns:
        The number of the order of topic.
    """
    return hashlib.sha256(topic.encode()).hexdigest()[:32]


def ran(command: dict) -> subprocess.CompletedProcess:
    return subprocess.run(**command, capture_output=True, check=False)


class CloudWaitingCase(CloudRoundCase):
    """A host whose timer list, packages and hub's board the test writes, and whose clock it moves."""

    def setUp(self):
        super().setUp()
        self.council = self.home / "council"
        self.folder = self.council / "rows" / "cloud-first"
        self.folder.mkdir(parents=True)
        self.chair_claim = self.council / "chair" / "claim.json"
        self.chair_claim.parent.mkdir()
        self.chair_claim.write_text(json.dumps({"session": "s9", "name": "Cosmos"}), encoding="utf-8")
        self.agents: dict[str, dict] = {}
        self.packages: dict[str, dict] = {}
        self.over: dict[str, float] = {}
        self.accounts = {"account-1": 10.0}
        self.limit: object = 25
        self.lanes: dict[str, str] = {}
        self.board = self.home / "hub" / "board-limits.json"
        self.board.parent.mkdir()

    def pins(self, pins: dict[str, int], **status: str) -> None:
        """Args:
            pins: the pin the operator or the chairman gave each task on the
                board, each one a row of the register.
        """
        self.lanes = {task: f"P{pin}" for task, pin in pins.items()}
        self.register({task: "queued" for task in pins} | status)

    def register(self, rows: dict[str, str]) -> None:
        """Args:
            rows: the status of each task the register holds from now on.
        """
        (self.council / "rasci.json").write_text(json.dumps({task: {"title": task, "status": status} for task, status in rows.items()}), encoding="utf-8")

    def task(self, topic: str, **fields: str) -> dict[str, str]:
        """Returns:
            A lane of the waiting list for a new session, its brief written.
        """
        return {**self.said(topic, "Do it."), "task": "", "session": "", "why": "Nobody worked on this before.", **fields}

    def said(self, topic: str, words: str) -> dict[str, str]:
        """Returns:
            The lane of a brief that holds its order.
        """
        order = json.dumps({"topic": topic, "number": number_of(topic)})
        (self.folder / f"{topic}.json").write_text(order, encoding="utf-8")
        return self.lane(topic, f"{order}\n{words}")

    def program(self, *argv: str, said: str, **env: str) -> dict:
        whole = {
            "PATH": f"{self.home / 'bin'}{os.pathsep}{os.environ['PATH']}", "HOME": str(self.home), "AGENTS_COUNCIL_ROOT": str(self.council),
            "FAKE_CLOUD_CALLS": str(self.calls), "FAKE_TOKEN": TOKEN, **env,
        }
        return {"args": [sys.executable, str(WAITING), *argv], "env": whole, "cwd": self.home, "input": said, "text": True, "timeout": PATIENCE}

    def ask(self, *argv: str, **env: str) -> subprocess.CompletedProcess:
        self.sample()
        return ran(self.program(*argv, said="", **env))

    def planned(self, *tasks: dict) -> Path:
        plan = self.home / "list.json"
        plan.write_text(json.dumps({"folder": str(self.folder), "account": "account-1", "lanes": list(tasks)}), encoding="utf-8")
        return plan

    def approve(self, *tasks: dict, **env: str) -> subprocess.CompletedProcess:
        return self.ask("approve", str(self.planned(*tasks)), "--claude", str(self.claude), **env)

    def approved(self, *tasks: dict) -> None:
        done = self.approve(*tasks)
        self.assertEqual((done.returncode, done.stderr), (0, ""))

    def filling(self) -> dict:
        self.board.write_text(json.dumps({"limits": {"laptop": None, "remote": self.limit}, "lanes": self.lanes, "history": []}), encoding="utf-8")
        return self.reading(self.board)

    def reading(self, board: Path) -> dict:
        return self.program("fill", "--board", str(board), "--claude-seconds", "20", "--within", "30", said="")

    def fill(self) -> subprocess.CompletedProcess:
        self.sample()
        return ran(self.filling())

    def sample(self) -> None:
        """Writes what the host's timer would: the agents, their use and the packages."""
        now = time.time()
        use = [{"label": label, "agents": 1, "use": None if week is None else {"week": week, "resets": stamp(-3 * 24 * 60), "measured": stamp(0)}, "by": "", "limit_until": None, "asked": None} for label, week in self.accounts.items()]
        self.keep("cloud-agents.json", {"version": 2, "t": now, "checked": now, "error": "", "lanes": list(self.agents.values()), "over": self.over, "accounts": use})
        self.keep("cloud-store.json", {"v": 1, "t": now, "packages": self.packages})

    def works(self, topic: str) -> None:
        """The agent of topic is on the list and gave a sign of life just now."""
        now = time.time()
        self.agents[topic] = listed(topic, start=now, pushed=now, told=None, spoke=None)

    def silent(self, topic: str) -> None:
        """The agent of topic is on the list by its start alone."""
        self.agents[topic] = listed(topic, start=time.time(), pushed=None, told=None, spoke=None, state="silent", silent=True)

    def hands_in(self, topic: str) -> None:
        self.packages[topic] = {"order": "", "version": 1, "finished": True, "state": "ready", "at": time.time(), "paths": []}

    def later(self, minutes: float) -> None:
        """Args:
            minutes: how much time passes, on both clocks: what the program
                and the timer wrote lies that much further back.
        """
        self.jumps(minutes)
        self.restarts(minutes)

    def restarts(self, minutes: float) -> None:
        """Args:
            minutes: how much less every start of the ledger holds of the
                clock of the machine; below 0 as after a restart.
        """
        file = self.home / DOOR / "cloud-queue.json"
        if file.exists():
            ledger = json.loads(file.read_text(encoding="utf-8"))
            for start in ledger["starts"].values():
                start["clock"] = start["clock"] and start["clock"] - minutes * 60
            file.write_text(json.dumps(ledger), encoding="utf-8")

    def jumps(self, minutes: float) -> None:
        """Args:
            minutes: how far the wall clock alone moves, as a wrong time
                server moves it.
        """
        back = minutes * 60
        for name in ("cloud-limit.json", "cloud-queue.json", "cloud-starts.json", "cloud-waiting.json"):
            file = self.home / DOOR / name
            if file.exists():
                file.write_text(json.dumps(aged(json.loads(file.read_text(encoding="utf-8")), back)), encoding="utf-8")
        self.agents, self.packages, self.over = aged(self.agents, back), aged(self.packages, back), aged(self.over, back)

    def starts(self) -> list[str]:
        """Returns:
            The topic of every start so far, in its order.
        """
        return [call["options"]["--cloud"].split()[1].removeprefix("feature/") for call in self.recorded("claude")]

    def rows(self) -> dict[str, dict]:
        return {row["topic"]: row for row in self.ledger()["tasks"]}

    def ledger(self) -> dict:
        return json.loads((self.home / DOOR / "cloud-queue.json").read_text(encoding="utf-8"))


def aged(value: object, back: float) -> object:
    """Returns:
        value with every epoch in it moved back.
    """
    if isinstance(value, dict):
        return {key: aged(held, back) for key, held in value.items()}
    if isinstance(value, list):
        return [aged(held, back) for held in value]
    return value - back if isinstance(value, float | int) and not isinstance(value, bool) and value > 1_000_000_000 else value
