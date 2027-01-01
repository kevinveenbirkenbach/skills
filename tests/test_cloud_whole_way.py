"""A cloud agent and its laptop on one stand-in of GitHub, every other part the real one."""

from __future__ import annotations

import importlib
import json
import shutil
import subprocess
import sys
import time
import unittest
import unittest.mock
from datetime import UTC, datetime, timedelta

from cloud_support import SESSION, Round, node_of, opened
from github_support import SAMPLER
from hub_support import runner, signing
from kvb_orchestrator import batches
from test_cloud_agent import CLOUD, OPERATOR, ROOT, CloudAgentCase
from test_cloud_messages import MessageCase
from test_cloud_packages import SECRET, WORDS, PackagesCase

sys.path.insert(0, str(ROOT / "skills" / "kvb-org-parallel" / "scripts"))
import cloudtalk

LEAKS = ROOT / "skills" / "kvb-check-leaks" / "scripts" / "public_text.py"
TARGET = {"repo": "o/r", "number": 1, "topic": "walle-tv"}


def machine(case: unittest.TestCase) -> CloudAgentCase:
    """Returns:
        The machine of a cloud agent with its open pull request, gone with
        the test case.
    """
    held = CloudAgentCase()
    held.setUp()
    case.addCleanup(held.doCleanups)
    held.opens()
    return held


def nodes(agent: CloudAgentCase, before: dict[int, tuple[str, int]]) -> list[dict]:
    """Args:
        before: the text of each comment at the last look and how often it
            changed; GitHub stamps whole seconds, so a test that edits twice
            within one gives each change a second of its own.

    Returns:
        The comments below its pull request as GitHub's question gives them.
    """
    found = []
    for row in agent.forge()["comments"]:
        text, changes = before[row["id"]] if row["id"] in before else (row["body"], 0)
        before[row["id"]] = (row["body"], changes + (text != row["body"]))
        edited = datetime.fromisoformat(row["updated_at"]) + timedelta(seconds=before[row["id"]][1])
        found.append(node_of({**row, "updated_at": edited.strftime("%Y-%m-%dT%H:%M:%SZ")}))
    return found


class TalkCase(MessageCase):
    def setUp(self):
        super().setUp()
        self.agent = machine(self)
        del sys.modules["cloudsend"]
        self.enterContext(unittest.mock.patch.object(importlib.import_module("cloudsend"), "DETECTOR", LEAKS))
        self.council.chmod(0o700)
        self.round = Round(self.council, "cloud-1")
        self.round.lane("walle-tv", 60, SESSION, head="repository: o/r\nBranch: feature/walle-tv")
        self.bodies: dict[int, tuple[str, int]] = {}
        known = {"v": 1, "operator": {"login": "the-owner", "id": OPERATOR}, "cloud_login": "cloud-user", "repositories": [{"name": "o/r", "invite": True}]}
        (self.round.script.parents[1] / "cloud-repositories.json").write_text(json.dumps(known), encoding="utf-8")
        for skill in ("kvb-org-radio", "kvb-org-organize"):
            shutil.copytree(ROOT / "skills" / skill / "scripts", self.round.skills / skill / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        people = self.council / ".claude" / "sessions"
        people.mkdir(parents=True)
        (people / "s1.json").write_text(json.dumps({"name": "Walle Support", "sessionId": "s1"}), encoding="utf-8")
        (self.kept / "github" / "cloud-agents.json").unlink()
        self.seen()

    def gh(self, argv: list[str], stdin: str | None) -> tuple[int, str, str]:
        if any("/pulls/" in part for part in argv):
            return 0, json.dumps({"state": "open", "user": {"login": "cloud-user", "id": CLOUD}, "head": {"ref": "feature/walle-tv"}}), ""
        if stdin is None:
            return 0, json.dumps([{"body": row["body"]} for row in self.agent.forge()["comments"]]), ""
        at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.agent.comment(json.loads(stdin)["body"], created_at=at, updated_at=at)
        return 0, "HTTP/2.0 201 Created\n\n{}", ""

    def seen(self) -> dict:
        """Returns:
            The agent as the hub serves it once the timer of the host ran.
        """
        found = {"?pulls": [opened(1, "feature/walle-tv", *nodes(self.agent, self.bodies))]}
        argv = [sys.executable, str(SAMPLER), "--out", str(self.kept / "github"), "--sources", str(self.council / "none.json"), "--council", str(self.council), "--cloudstat", str(self.round.script)]
        done = subprocess.run(argv, env=self.round.env(found, 0), capture_output=True, text=True, check=False, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        status, _, body = self.get("/api/cloud-agents")
        self.assertEqual(status, 200, body)
        (lane,) = json.loads(body)["lanes"]
        return lane

    def signs(self, action: str, text: str) -> dict:
        item = signing.cloud_item(action, [TARGET], text, f"{next(self.ids):016x}")
        status, answer = self.order(item, self.signed([item], self.signer))
        self.assertEqual(status, 200, answer)
        return self.ended(answer["job"])

    def marks(self) -> list[tuple]:
        return [(row["kind"], row["from"], row["read"], row["answered"]) for row in self.seen()["messages"]]


class TestTalk(TalkCase):
    def test_a_signed_message_reaches_the_agent_and_its_read_mark_and_answer_come_back(self):
        self.assertEqual(self.signs("say", "Which port did you take?")["rows"], [{"key": "o/r#1", "state": "sent", "reason": ""}])
        self.assertEqual(self.marks(), [("say", "Operator", False, False)])
        said = self.agent.said(0, "read")
        self.assertIn("Which port did you take?", said)
        self.assertEqual(self.marks(), [("say", "Operator", True, False)])
        ident = next(row["id"] for row in self.seen()["messages"])
        self.agent.said(0, "answer", ident, "Port 443.")
        self.assertEqual(self.marks(), [("say", "Operator", True, True)])
        self.assertIn("Port 443.", self.agent.forge()["comments"][-1]["body"])

    def test_a_question_reaches_the_ordering_agent_and_its_answer_comes_back_as_a_comment(self):
        self.agent.said(0, "ask", "--way", "I took 443.", "Port 80 or 443?")
        self.assertEqual([row["text"] for row in self.seen()["questions"]], ["Port 80 or 443?"])
        self.seen()
        (post,) = [json.loads(line) for line in (self.council / "news.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual((post["from"], post["to"]), ("cloud/walle-tv", ["Walle Support"]))
        for part in ("Port 80 or 443?", "I took 443.", "number 1, kind answer, answers q1"):
            self.assertIn(part, post["text"])
        self.assertEqual(self.say("Walle Support", number=1, kind="answer", answers="q1", text="443 is right.")["status"], "sent")
        said = self.agent.said(0, "read")
        self.assertIn("answer to q1, from Walle Support", said)
        self.assertIn("443 is right.", said)
        lane = self.seen()
        self.assertEqual((lane["questions"], [row["read"] for row in lane["messages"]]), ([], [True]))

    def test_a_question_to_the_operator_becomes_a_card_and_the_signed_answer_goes_below_the_pull_request(self):
        self.agent.said(0, "ask", "--way", "I use the free one.", "--operator", "money", "May I buy the domain?")
        self.agent.said(0, "ask", "--way", "I took 443.", "Port 80 or 443?")
        self.seen()
        (card,) = [item for item in self.snapshot()["inbox"] if item["kind"] == "decision"]
        question = self.httpd.hub.decisions.get(card["id"])["question"]
        self.assertEqual(question, "May I buy the domain? It went on meanwhile: I use the free one.")
        entry = self.entry("decision", card["id"], "No", "")
        with unittest.mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve([entry], self.signed([entry], self.signer))[0], 202)
            self.settle(lambda: any(job["kind"] == "cloud-reply" and job["status"] == "done" for job in self.httpd.hub.jobs.listed()))
        said = self.agent.said(0, "read")
        self.assertIn("answer to q1, from Operator", said)
        self.assertIn(signing.choice_text(card["id"], question, "No"), said)
        self.assertEqual([row["text"] for row in self.seen()["questions"]], ["Port 80 or 443?"])

    def test_a_stop_ends_the_work_shows_on_the_hub_and_go_on_lets_the_agent_work_again(self):
        self.assertEqual(self.signs("stop", "")["status"], "done")
        self.assertEqual((self.rules / "words.log").read_text(encoding="utf-8").split(), ["stop"])
        self.assertIn(runner.cloudorders.WORDS["stop"], self.agent.said(3, "step", "1", "2", "goes on"))
        lane = self.seen()
        self.assertEqual((lane["state"], lane["step"]["text"]), ("stopped", "reads the task"))
        time.sleep(1.1)
        self.assertEqual(self.signs("go", "")["status"], "done")
        self.assertIn(runner.cloudorders.WORDS["go"], self.agent.said(0, "read"))
        self.agent.said(0, "step", "1", "2", "goes on")
        self.assertEqual((self.rules / "words.log").read_text(encoding="utf-8").split(), ["stop", "go"])
        self.assertEqual(self.seen()["state"], "working")


class TestPackage(PackagesCase):
    def setUp(self):
        self.agent = machine(self)
        folder = self.agent.base / "package"
        for name, text in WORDS.items():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_text(text, encoding="utf-8")
        self.agent.said(0, "handover", str(folder))
        super().setUp()

    def test_a_package_of_the_tool_goes_over_the_share_and_turns_green_on_the_laptop(self):
        (sent,) = self.agent.uploads.iterdir()
        status = cloudtalk.status_of(nodes(self.agent, {}), "cloud-user")
        lane = {"topic": "walle-tv", "repository": "o/r", "head": status["handover"]["commit"], "status": status}
        self.assertEqual(self.turn_at(time.time(), lane), {"walle-tv": ("on-its-way", "")})
        shutil.copy(sent, self.share / sent.name)
        self.assertEqual(self.turn_at(time.time(), lane), {"walle-tv": ("checked", "")})
        (private,) = (self.council / "private" / "packages").rglob("PRIVATE.md")
        self.assertEqual(private.read_text(encoding="utf-8"), SECRET)
        (comment,) = [row["body"] for row in self.agent.forge()["comments"]]
        self.assertEqual((status["handover"]["bytes"], len(status["handover"]["sha256"])), (sent.stat().st_size, 64))
        for shown in (sent.name, status["handover"]["sha256"]):
            self.assertIn(shown, comment)
        for text in (SECRET, *WORDS["HANDOVER.md"].splitlines()):
            self.assertNotIn(text, comment)


if __name__ == "__main__":
    unittest.main()
