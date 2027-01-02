"""A made-up agent with something in every place the sign-off reads, beside a hub that answers."""

from __future__ import annotations

import contextlib
import functools
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import unittest.mock
from collections.abc import Iterator
from pathlib import Path

from hub_case import HubCase, mcp_proxy
from hub_support import REPO_ROOT, signing
from kvb_orchestrator import batches, callers

SKILL = "kvb-agent-signoff"
LEAVER, HEIR, OTHER = "Tools", "Skills", "Web"
SESSIONS = {LEAVER: "s-tools", HEIR: "s-skills", OTHER: "s-web"}
GIT = ["git", "-c", "user.name=x", "-c", "user.email=x@example.invalid", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", "-c", "init.defaultBranch=main", "-c", "protocol.file.allow=always"]
ORIGIN = "https://example.invalid/origin.git"
QUESTIONS = ("loops", "promises", "orders", "private")
NEWS = "news.jsonl"
CONFIRMED = "Standing orders the hub confirms as signed"
UNCONFIRMED = "No orders: copied from the radio, not confirmed by the hub"
ALTERED = REPO_ROOT / "tests" / "fixtures" / "signoff" / "altered.py"


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


class SignOffCase(HubCase):
    speaker = LEAVER

    def setUp(self):
        super().setUp()
        self.home = self.state.parent / "home"
        self.folders = self.state.parent / "work"
        self.folders.mkdir()
        self.signer = self.pin()
        self.skills = self.home / ".agents" / "skills"
        shutil.copytree(REPO_ROOT / "skills" / SKILL, self.skills / SKILL, ignore=shutil.ignore_patterns("__pycache__"))
        for skill in (REPO_ROOT / "skills").iterdir():
            if skill.name != SKILL:
                (self.skills / skill.name).symlink_to(skill)
        self.program = [str(self.skills / SKILL / "scripts" / "signoff.py")]
        for name, session in SESSIONS.items():
            write_json(self.home / ".claude" / "sessions" / f"{session}.json", {"sessionId": session, "name": f"{name} session"})
        self.github = self.home / ".local" / "state" / "agents-council" / "github"
        write_json(self.github / "github.json", {"prs": []})
        write_json(self.github / "cloud-shelf.json", {"packages": {}})
        self.tasks, self.runtime = {}, {}
        self.register({})

    def git(self, cwd: Path, *args: str) -> str:
        """Returns:
            What git prints; the address ORIGIN leads it to the folder
            origin.git of this test, and nothing in a clone says so.
        """
        return subprocess.run([*GIT, "-c", f"url.{self.folders / 'origin.git'}.insteadOf={ORIGIN}", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout

    def clone(self, name: str) -> Path:
        """Returns:
            A clone whose one commit is on its remote ORIGIN.
        """
        origin = self.folders / "origin.git"
        if not origin.is_dir():
            self.git(self.folders, "init", "-q", "--bare", str(origin))
            seed = self.folders / "seed"
            self.git(self.folders, "clone", "-q", str(origin), str(seed))
            (seed / "a.txt").write_text("a\n", encoding="utf-8")
            (seed / ".gitignore").write_text("*.log\n", encoding="utf-8")
            self.git(seed, "add", ".")
            self.git(seed, "commit", "-qm", "one")
            self.git(seed, "push", "-q", "origin", "HEAD:main")
        place = self.folders / name
        self.git(self.folders, "clone", "-q", ORIGIN, str(place))
        return place.resolve()

    def register(self, tasks: dict[str, dict]) -> None:
        self.tasks.update(tasks)
        write_json(self.council / "rasci.json", self.tasks)

    def task(self, holder: str, **fields: object) -> dict:
        return {"title": "a task", "status": "running", "worker": f"{holder} session", "roles": {holder: "RA"}, "created": "2026-12-31T00:00:00+00:00", **fields}

    def claim(self, office: str, holder: str) -> None:
        write_json(self.council / office / "claim.json", {"office": office, "session": SESSIONS[holder], "runtime": "claude-code", "name": f"{holder} session", "since": "2026-12-31T00:00:00+00:00", "beat": time.time(), "work": "x"})

    def job(self, holder: str) -> dict:
        return {"id": "test-1", "seq": 1, "session": SESSIONS[holder], "name": f"{holder} session", "status": "waiting", "cmd": "make test"}

    @contextlib.contextmanager
    def session(self, name: str) -> Iterator[None]:
        """Args:
            name: whose session runs the steps in this context, "" for one
                whose runtime names none; outside of it the leaver's does.
        """
        self.speaker = name
        try:
            yield
        finally:
            self.speaker = LEAVER

    def runs(self, session: str) -> None:
        """Args:
            session: one more session of the leaver's name; from now on the
                steps of the leaver come from it.
        """
        write_json(self.home / ".claude" / "sessions" / f"{session}.json", {"sessionId": session, "name": f"{LEAVER} session"})
        patch = unittest.mock.patch.dict(SESSIONS, {LEAVER: session})
        patch.start()
        self.addCleanup(patch.stop)

    def altered(self, what: str) -> None:
        """Args:
            what: a name in CHANGES of altered.py, which every later step runs
                with.
        """
        self.program = [str(ALTERED), str(self.skills / SKILL / "scripts"), what]

    def dies(self) -> None:
        """Returns:
            Nothing. The session of the leaver runs no more.
        """
        (self.home / ".claude" / "sessions" / f"{SESSIONS[LEAVER]}.json").unlink()

    def written(self) -> dict:
        """Returns:
            The record of the leaver's sign-off.
        """
        return json.loads((self.council / "signoff" / "tools.json").read_text(encoding="utf-8"))

    def step(self, name: str, *args: str) -> subprocess.CompletedProcess:
        """Args:
            name: the step of signoff.py and args what it takes.
        """
        env = {"PATH": os.environ["PATH"], "HOME": str(self.home), "AGENTS_COUNCIL_ROOT": str(self.council), "XDG_RUNTIME_DIR": str(self.state.parent / "run"), "PYTHONDONTWRITEBYTECODE": "1"}
        env.update({**({"CLAUDE_CODE_SESSION_ID": SESSIONS[self.speaker]} if self.speaker else {}), **self.runtime})
        command = [sys.executable, *self.program, name,"--agent", LEAVER, "--port", str(self.port), *args]
        return subprocess.run(command, env=env, capture_output=True, text=True, check=False)

    def done(self, name: str, *args: str) -> str:
        found = self.step(name, *args)
        self.assertEqual(found.returncode, 0, found.stderr)
        return found.stdout

    def refused(self, name: str, *args: str) -> str:
        found = self.step(name, *args)
        self.assertEqual(found.returncode, 1, found.stdout + found.stderr)
        self.assertNotIn("Traceback", found.stderr)
        return found.stderr

    def confirmed(self) -> None:
        with self.session(HEIR):
            self.done("confirm")

    def lines(self, *args: str) -> dict[str, dict]:
        return {f"{entry['source']}:{entry['id']}": entry for entry in json.loads(self.done("list", "--json", *args))}

    def asked(self, printed: str) -> str:
        """Returns:
            The id of the card once the agent made the printed call.
        """
        call = json.loads(printed)
        answer = self.tool(call["tool"], call["arguments"], LEAVER)
        self.assertFalse(answer["isError"], answer)
        self.assertNotIn("faults", answer["structuredContent"])
        return answer["structuredContent"]["id"]

    def answered(self, card: str, label: str) -> str:
        item = self.entry("decision", card, label, "")
        with unittest.mock.patch.object(batches, "UNDO", 0.05):
            status, _, body = self.approve([item], self.signed([item], self.signer))
            self.assertEqual(status, 202, body)
            self.drained()
        return card

    @functools.cached_property
    def own_proxy(self) -> object:
        """Returns:
            The proxy of the leaver's session, one key for as long as it runs.
        """
        return self.session_proxy(LEAVER)

    @contextlib.contextmanager
    def door(self) -> Iterator[None]:
        """Returns:
            A context in which the real door of the leaver's proxy is open to
            every process this test starts.
        """
        door = mcp_proxy.Door(self.own_proxy, os.getpid(), self.state.parent / "run" / mcp_proxy.DOOR_FOLDER)
        threading.Thread(target=door.serve, daemon=True).start()
        try:
            yield
        finally:
            door.close()

    def signed_jobs(self) -> list[str]:
        """Returns:
            The commands the hub handed to the runner with a signature.
        """
        return [job["command"] for job in self.httpd.hub.jobs.rows() if job.get("proof")]

    def answer_of(self, card: str) -> tuple[str, str]:
        """Returns:
            The id and the text of the operator's message, made up for a card
            without one.
        """
        record = self.httpd.hub.decisions.get(card)
        chosen = record["choice"] if record["choice"] else "Sign off"
        return record["message"] if record.get("message") else "0" * 16, signing.choice_text(card, record["question"], chosen)

    def unspent(self, card: str) -> subprocess.CompletedProcess:
        """Args:
            card: the card of the order, answered or not.

        Returns:
            What start gives in the session of the leaver, whose real door
            and proxy reach this hub, without its own call before.
        """
        message, answer = self.answer_of(card)
        with self.door():
            return self.step("start", "--successor", HEIR, "--message", message, "--answer", answer)

    def started(self, card: str) -> subprocess.CompletedProcess:
        message, answer = self.answer_of(card)
        self.tool("operator_message", {"id": message, "text": answer, "to": LEAVER, "purpose": "waive"}, LEAVER)
        return self.unspent(card)

    def begun(self) -> None:
        self.assertIsNotNone(self.own_proxy)
        done = self.started(self.answered(self.asked(self.done("propose", "--successor", HEIR)), "Sign off"))
        self.assertEqual(done.returncode, 0, done.stderr)

    def questions(self) -> None:
        for name in QUESTIONS:
            self.done("answer", name, "none")

    def ready(self) -> None:
        """Returns:
            Nothing. Nothing stops the sign-off of the leaver any more.
        """
        self.register({"work/a": self.task(LEAVER)})
        self.begun()
        self.questions()
        self.done("hand", *self.lines(), "--to", HEIR)
        self.confirmed()

    def radio_row(self, place: str, text: str, **row: object) -> None:
        """Args:
            place: the file of the radio below the council folder.
            row: what differs from a message of the operator to the leaver.
        """
        path = self.council / place
        path.parent.mkdir(exist_ok=True)
        with path.open("a", encoding="utf-8") as news:
            news.write(json.dumps({"ts": 1.0, "from": "Operator", "class": "status", "to": [LEAVER], "text": text, **row}) + "\n")

    def signed_order(self, place: str, text: str) -> str:
        """Args:
            place: the file of the radio the message of the operator stands in.

        Returns:
            The id of that message, signed for the leaver.
        """
        status, _, body = self.say({"to": LEAVER, "text": text, "class": "post"}, self.signer)
        self.assertEqual(status, 201, body)
        message = json.loads(body)["id"]
        self.radio_row(place, f"[kvb-orchestrator msg {message}] {text}")
        return message

    def page_rows(self, title: str) -> list[str]:
        """Returns:
            The rows of the page of the successors below the heading.
        """
        page = (self.council / "signoff" / "tools.md").read_text(encoding="utf-8")
        return page.partition(f"## {title}\n\n")[2].partition("\n\n")[0].splitlines()

    def takes_its_name_again(self) -> None:
        """Returns:
            Nothing. The session of the leaver asked for its name, and the
            operator signed that.
        """
        call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": callers.BIND_TOOL, "arguments": {"agent": LEAVER}}}
        asked = json.loads(self.own_proxy.relay(json.dumps(call).encode()))
        self.assertIs(asked["result"]["isError"], False, asked)
        rows = [{name: row[name] for name in ("agent", "fingerprint")} for row in self.httpd.hub.callers_view()["pending"]]
        status, _, body = self.post_json(callers.BIND_SIGN, {"bindings": rows}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        status, _, body = self.post_json(callers.BIND_ROUTE, {"bindings": rows, "proof": self.signer.proof(json.loads(body)["payload"], self.origin)}, self.guard(self.host))
        self.assertEqual(status, 200, body)

    def radio(self) -> list[dict]:
        news = self.council / "news.jsonl"
        return [json.loads(row) for row in news.read_text(encoding="utf-8").splitlines()] if news.is_file() else []
