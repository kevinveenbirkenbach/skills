from __future__ import annotations

import datetime
import hashlib
import importlib
import json
import os
import re
import tempfile
import unittest
import zipfile
from pathlib import Path

importlib.import_module("hub_support")

backlog = importlib.import_module("backlog")
documents = importlib.import_module("backlog_documents")
sampler = importlib.import_module("github")
NOW = 1_800_000_000
HALF_HOUR = 1800
SHOP = "example/shop"
SECRET = "example/secret"
FORK = "example/fork"


def iso(ts: float) -> str:
    return datetime.datetime.fromtimestamp(ts, datetime.UTC).isoformat().replace("+00:00", "Z")


def requirement(number: int, ticked: int, boxes: int) -> str:
    lines = ["- [x] done" for _ in range(ticked)] + ["- [ ] open" for _ in range(boxes - ticked)]
    return "\n".join([f"# {number} - Wish {number}", "", *lines, ""])


def issue(number: int, days: float, labels: list[str], **fields: object) -> dict:
    return {"kind": "issue", "repo": SHOP, "number": number, "title": f"Issue {number}", "url": f"https://github.com/{SHOP}/issues/{number}", "labels": labels, "created": iso(NOW - days * 86400), "prs": [], **fields}


class GitHub:
    """Stand in for GitHub.

    Args:
        repositories: {private, fork, notices, files} by name, files the text
            of each document by its name.
        pages: the code scanning answer per repository.
        error: fails every GraphQL question.
        errors: goes with every answer of GraphQL.
    """

    def __init__(self) -> None:
        self.repositories: dict[str, dict] = {}
        self.pages: dict[str, tuple[str | None, str]] = {}
        self.error = ""
        self.errors: list[dict] = []
        self.asked: list[dict] = []
        self.scanned: list[str] = []

    def add(self, name: str, files: dict[str, str], **fields: object) -> None:
        self.repositories[name] = {"private": False, "fork": False, "notices": 0, "files": files, **fields}

    def node(self, name: str, field: str) -> dict | None:
        row = self.repositories.get(name)
        if row is None:
            return None
        texts = {hashlib.sha1(text.encode()).hexdigest(): text for text in row["files"].values()}
        if "text" in field:
            return {alias: {"text": texts[oid]} for alias, oid in re.findall(r'(b[0-9]+): object\(oid: "([0-9a-f]{40})"\)', field)}
        entries = [{"name": name, "oid": hashlib.sha1(text.encode()).hexdigest()} for name, text in row["files"].items()]
        notices = None if row["notices"] is None else {"totalCount": row["notices"]}
        return {"isPrivate": row["private"], "isFork": row["fork"], "vulnerabilityAlerts": notices, "object": {"entries": entries}}

    def graph(self, body: dict) -> tuple[dict | None, str]:
        self.asked.append(body)
        if self.error:
            return None, self.error
        given = body["variables"]
        names = [f"{given[f'o{at}']}/{given[f'n{at}']}" for at in range(len(given) // 2)]
        data = {f"r{at}": self.node(name, body["query"]) for at, name in enumerate(names)}
        return {"data": {**data, "rateLimit": {"limit": 5000, "cost": 1, "resetAt": iso(NOW + 3600)}}, "errors": self.errors}, ""

    def page(self, argv: list[str]) -> tuple[str | None, str]:
        name = re.search(r"repos/([^/]+/[^/]+)/", argv[-1]).group(1)
        self.scanned.append(name)
        return {name: ("HTTP/2.0 200 OK\r\n\r\n[]", ""), **self.pages}[name]


class BacklogCase(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.places = backlog.Places(self.root / "github", self.root / "council")
        self.places.out.mkdir()
        self.github = GitHub()
        self.lanes: list[dict] = []
        self.over: dict[str, float] = {}
        self.packages: dict[str, dict] = {}
        self.issues: list[dict] = []
        self.pulls: list[dict] = []
        self.ci: dict[str, dict] = {}

    def sampled(self, at: float, error: str) -> None:
        """Args:
            at: the epoch of the sample.
            error: why the sampler's last run failed, "" for a good one.
        """
        sample = {"version": 1, "t": at, "error": error, "repos": dict.fromkeys(self.github.repositories, "ADMIN"), "ci": self.ci, "prs": self.pulls, "issues": self.issues}
        for name, data in (("github.json", sample), ("cloud-agents.json", {"lanes": self.lanes, "over": self.over}), ("cloud-store.json", {"packages": self.packages})):
            (self.places.out / name).write_text(json.dumps(data), encoding="utf-8")

    def look(self, now: float) -> dict:
        self.sampled(now, "")
        return self.run_look(now)

    def run_look(self, now: float) -> dict:
        backlog.sync(self.places, backlog.Asks(self.github.graph, self.github.page), now, sampler.read_json, sampler.replace)
        return json.loads((self.places.out / backlog.OUTPUT).read_text(encoding="utf-8"))

    def ids(self, found: dict) -> list[str]:
        return [point["id"] for point in found["points"]]

    def brief(self, topic: str, text: str, repository: str, **fields: object) -> Path:
        """Args:
            topic: the topic of the agent.
            text: the text of its brief.
            repository: what its order names, "" for a brief without an order.
            fields: turn, which names the folder of its round, and at, the
                epoch it was written, where they are not round-1 and NOW.

        Returns:
            Its order, there or not.
        """
        given = {"turn": "round-1", "at": NOW, **fields}
        folder = self.places.council / "rows" / f"cloud-{given['turn']}"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{topic}.txt").write_text(text, encoding="utf-8")
        order = folder / f"{topic}.json"
        if repository:
            order.write_text(json.dumps({"repository": repository}), encoding="utf-8")
        for file in folder.glob(f"{topic}.*"):
            os.utime(file, (given["at"], given["at"]))
        return order

    def package(self, topic: str, lane: str, pull: str, **fields: object) -> None:
        """Args:
            topic: the topic of the agent that handed it in.
            lane: the state of its agent.
            pull: the text of its pull request.
            fields: state, lenses, paths, at and home, the repository on the
                list of agents, where they differ from a finished package
                nobody read.
        """
        given = {"state": "ready", "lenses": "not run", "paths": [], "at": NOW - 60, "home": SHOP, **fields}
        file = self.root / f"{topic}-1.zip"
        with zipfile.ZipFile(file, "w") as held:
            held.writestr("package.json", json.dumps({"topic": topic, "checks": {"lenses": given["lenses"]}}))
            held.writestr("PULL_REQUEST.md", pull)
        self.packages[topic] = {"file": str(file), "state": given["state"], "paths": given["paths"], "at": given["at"]}
        self.lanes.append({"topic": topic, "state": lane, "repository": given["home"], "url": "https://claude.ai/code/session_12345678", "pull": None})
