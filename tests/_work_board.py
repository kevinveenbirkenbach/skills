from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
import urllib.parse
from collections.abc import Iterable
from pathlib import Path

import workpackages
from hub_support import REPO_ROOT
from kvb_orchestrator.people import People
from kvb_orchestrator.settings import SETTINGS
from openproject_support import API, BASE, STATUSES, hal, link

SKILLS = REPO_ROOT / "skills"
RASCI = SKILLS / "kvb-org-rasci" / "scripts" / "rasci.py"
AGENTS_TOKEN = "agents-token-77c1"
ME = 40
ADA = 7
PRIVATE = "acme/hidden-vault"
REJECTED = {"_type": "Status", "id": 14, "name": "Rejected", "isClosed": True, "isDefault": False, "position": 10}
ROW_STATUSES = [{"id": row["id"], "name": row["name"], "closed": row["isClosed"], "default": row["isDefault"], "position": row["position"]} for row in [*STATUSES, REJECTED]]
FORM = {"_embedded": {"schema": {"subject": {"writable": True}, "storyPoints": {"writable": True}}}}


class Board:
    """Args:
        points: whether its projects know story points.

    Returns:
        Called as halclient.send_http is. calls holds (method, path, body) of
        each request, packages what stands on it. A request that fits failing
        is not taken; the answer to one that fits lost never arrives.
    """

    def __init__(self, points: bool) -> None:
        self.points, self.calls, self.packages, self.comments, self.relations, self.failing, self.lost = points, [], {}, {}, {}, "", ""

    def writes(self) -> list[tuple[str, str, dict]]:
        return [(method, path, body) for method, path, body in self.calls if method != "GET" and not path.endswith("/form")]

    def __call__(self, method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, bytes]:
        parts = urllib.parse.urlsplit(url)
        path, asked = parts.path.removeprefix(API), json.loads(body) if body else {}
        assert base64.b64decode(headers["Authorization"].removeprefix("Basic ")).decode() == f"apikey:{AGENTS_TOKEN}"
        self.calls.append((method, path, asked))
        if self.failing and re.search(self.failing, f"{method} {path}"):
            return 500, json.dumps({"message": "Internal error"}).encode()
        status, found = self.answer(method, path, asked, dict(urllib.parse.parse_qsl(parts.query)))
        if self.lost and re.search(self.lost, f"{method} {path}"):
            return 502, b""
        return status, json.dumps(found).encode() if found is not None else b""

    def answer(self, method: str, path: str, asked: dict, query: dict) -> tuple[int, dict | None]:
        if path == "/users/me":
            return 200, {"id": ME, "name": "Agents"}
        if path.endswith("/form"):
            return 200, FORM if self.points else {"_embedded": {"schema": {"subject": {"writable": True}}}}
        if found := re.fullmatch(r"/projects/(\d+)/work_packages", path):
            return (201, self.make(int(found[1]), asked)) if method == "POST" else (200, hal(self.listed(int(found[1]), json.loads(query["filters"]))))
        return self.below(method, path, int(re.match(r"/work_packages/(\d+)", path)[1]), asked)

    def below(self, method: str, path: str, number: int, asked: dict) -> tuple[int, dict | None]:
        if path.endswith("/activities"):
            return (201, self.say(number, ME, asked["comment"]["raw"])) if method == "POST" else (200, hal(self.comments[number]))
        if path.endswith("/relations"):
            return self.relate(number, asked) if method == "POST" else (200, hal(self.relations[number]))
        if method == "PATCH":
            return self.patch(number, asked)
        return (204, None) if method == "DELETE" else (201, {})

    def listed(self, project: int, filters: list[dict]) -> list[dict]:
        ids = next((entry["id"]["values"] for entry in filters if "id" in entry), None)
        return [row for row in self.packages.values() if row["_links"]["project"]["href"].endswith(f"/{project}") and (ids is None or str(row["id"]) in ids)]

    def make(self, project: int, asked: dict) -> dict:
        number = 501 + len(self.packages)
        links = {"project": link("projects", project, "Hub"), "priority": link("priorities", 8, "Normal"), **asked["_links"]}
        self.packages[number] = {"startDate": None, "dueDate": None, **asked, "id": number, "lockVersion": 0, "updatedAt": "u0", "_links": links}
        self.comments[number], self.relations[number] = [], []
        return self.packages[number]

    def relate(self, number: int, asked: dict) -> tuple[int, dict]:
        if asked["_links"]["to"] in [row["_links"]["to"] for row in self.relations[number]]:
            return 422, {"message": "Related work package has already been taken."}
        self.relations[number].append({"type": asked["type"], "_links": asked["_links"]})
        return 201, {}

    def patch(self, number: int, asked: dict) -> tuple[int, dict]:
        row = self.packages[number]
        if asked["lockVersion"] != row["lockVersion"]:
            return 409, {"message": "Couldn't update the resource because of conflicting modifications."}
        self.touch(number, **{key: value for key, value in asked.items() if key != "lockVersion"})
        return 200, row

    def touch(self, number: int, **fields: object) -> None:
        row = self.packages[number]
        links = {**row["_links"], **fields.pop("_links", {})}
        row.update({**fields, "_links": links, "lockVersion": row["lockVersion"] + 1, "updatedAt": f"u{row['lockVersion'] + 1}"})

    def say(self, number: int, user: int, text: str) -> dict:
        said = {"_type": "Activity::Comment", "id": 9000 + sum(map(len, self.comments.values())), "comment": {"raw": text}, "_links": {"user": {"href": f"{API}/users/{user}"}}}
        self.comments[number].append(said)
        self.packages[number]["updatedAt"] += "c"
        return said


class WorkCase(unittest.TestCase):
    POINTS = True
    RIGHTS = ({"agent": "*", "project": 5, "create": "allow", "change": "allow"},)

    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.kept, self.state, self.council, home = (self.base / name for name in ("kept", "state", "council", "home"))
        self.out = self.kept / "openproject"
        for folder in (self.out, self.kept / "github", self.state, home):
            folder.mkdir(parents=True)
        self.council.mkdir(mode=0o700)
        self.board, self.posts, self.token, self.token_of = Board(self.POINTS), [], AGENTS_TOKEN, BASE
        self.config = self.base / "host.json"
        self.config.write_text(json.dumps({"url": BASE, "projects": [5], "boards": []}), encoding="utf-8")
        (self.out / "openproject.json").write_text(json.dumps({"version": 1, "statuses": ROW_STATUSES, "users": [{"id": ADA, "name": "Ada Lovelace"}]}), encoding="utf-8")
        (self.kept / "github" / "backlog.json").write_text(json.dumps({"public": ["acme/open-tool"]}), encoding="utf-8")
        (self.kept / "github" / "github.json").write_text(json.dumps({"repos": {"acme/open-tool": {}, PRIVATE: {}}}), encoding="utf-8")
        people = People(self.state / "people.db", self.state / "humans.json")
        people.add({"name": "Ada", "openproject": str(ADA), "scope": "internal", "roles": ["operator"]})
        self.setting(on=True, rights=self.RIGHTS)
        self.circled({"core": {"name": "Core and tests", "agents": ["Rocky"], "people": [], "circles": []}})
        for patch in (
            unittest.mock.patch.dict(os.environ, {"HOME": str(home), "AGENTS_COUNCIL_ROOT": str(self.council)}), unittest.mock.patch.object(workpackages, "send_http", self.board),
            unittest.mock.patch.object(workpackages.openproject, "looked_up", self.lookup), unittest.mock.patch.object(workpackages.cloud_agents, "posted", self.posted),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def lookup(self, argv: list[str]) -> str:
        return self.token if argv[3] == "kvb-orchestrator-openproject-agents" and argv[5] == self.token_of else ""

    def posted(self, _radio: Path, _council: Path, _sender: str, call: tuple[str, str]) -> str:
        self.posts.append(call)
        return ""

    def setting(self, on: bool, rights: Iterable[dict]) -> None:
        section = {"on": on, "size": 8, "boards": {"core": 5}, "rights": [*rights]}
        (self.state / "settings.json").write_text(json.dumps({**SETTINGS, "task_boards": section}), encoding="utf-8")

    def circled(self, circles: dict) -> None:
        ledger = workpackages.cloudshelf.script(SKILLS, workpackages.workboards.CIRCLES)
        history = workpackages.cloudshelf.script(SKILLS, workpackages.workboards.HISTORY).History(Path("/"), self.kept)
        for name, row in circles.items():
            ledger.Ledger(history).keep_circle(name, row["name"], {"agent": row["agents"], "person": row["people"], "circle": row["circles"]})

    def rasci(self, *argv: str) -> None:
        done = subprocess.run([sys.executable, str(RASCI), *argv], capture_output=True, text=True, check=False, env={**os.environ})
        self.assertEqual(done.returncode, 0, done.stderr)

    def task(self, task: str, size: int, *more: str) -> None:
        self.rasci("set", task, "--worker", "Rocky", "--title", f"Title of {task}", *more)
        self.rasci("estimate", task, "Rocky", "--value", "5", "--complexity", str(size))

    def paths(self) -> list[str]:
        return [f"--{name}={value}" for name, value in zip(workpackages.PATHS, (self.out, self.config, self.state, self.council, SKILLS), strict=True)]

    def turn(self) -> dict:
        self.assertEqual(workpackages.main(["turn", *self.paths()]), 0)
        book = self.book()
        self.assertEqual(book["error"] if book else "", "")
        return book

    def failed(self) -> str:
        """Returns:
            Why a run wrote nothing at all.
        """
        self.assertEqual(workpackages.main(["turn", *self.paths()]), 0)
        return self.book()["error"]

    def book(self) -> dict:
        file = self.out / "tasks.json"
        return json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}

    def card(self) -> tuple[str, dict]:
        """Returns:
            (its name, the row) of the only card that waits.
        """
        rows = json.loads((self.council / "rasci.json").read_text(encoding="utf-8"))
        cards = [(task, row) for task, row in rows.items() if task.startswith("operator/openproject-") and row["status"] not in ("done", "stopped")]
        self.assertEqual(len(cards), 1, self.book())
        return cards[0]

    def click(self) -> int:
        """Returns:
            The exit code of the signed row, run word by word as it stands on
            the card. The row ends as operator.py settles it.
        """
        task, row = self.card()
        words = shlex.split(row["title"])
        self.assertIn(hashlib.sha256(workpackages.SELF.read_bytes()).hexdigest(), row["title"])
        code = workpackages.main(words[words.index("write"):])
        self.rasci("set", task, "--status", "done" if code == 0 else "stopped")
        if code:
            register = self.council / "rasci.json"
            rows = json.loads(register.read_text(encoding="utf-8"))
            rows[task]["failed"] = {"why": f"exit {code}", "where": ""}
            register.write_text(json.dumps(rows), encoding="utf-8")
        return code
