"""Exercise orders and messages through the real cloudsend.py, with gh alone stood in."""

from __future__ import annotations

import importlib
import json
import sys
import unittest
import unittest.mock
from pathlib import Path

from cloud_support import CLOUD, CLOUDSTAT, OPERATOR, comment
from hub_support import signing
from test_cloud_messages import TEXT, MessageCase

sys.path.insert(0, str(CLOUDSTAT.parent))
import cloudtalk

LEAKS = Path(__file__).resolve().parents[1] / "skills" / "kvb-check-leaks" / "scripts" / "public_text.py"


class TestArrival(MessageCase):
    def setUp(self):
        super().setUp()
        self.comments: list[tuple[int, str]] = []
        self.deaf = 0
        del sys.modules["cloudsend"]
        self.enterContext(unittest.mock.patch.object(importlib.import_module("cloudsend"), "DETECTOR", LEAKS))

    def gh(self, argv: list[str], stdin: str | None) -> tuple[int, str, str]:
        parts = next(part for part in argv if part.startswith("repos/")).split("?")[0].split("/")
        number = int(parts[4])
        if parts[3] == "pulls":
            return super().gh(argv, stdin)
        if stdin is None:
            return 0, json.dumps([{"body": body} for at, body in self.comments if at == number]), ""
        self.comments.append((number, json.loads(stdin)["body"]))
        if self.deaf:
            self.deaf -= 1
            return 124, "", "gh did not answer within 60 s"
        return 0, "HTTP/2.0 201 Created\n\n{}", ""

    def head(self, body: str) -> dict:
        mark, line, end, _ = body.split("\n", 3)
        self.assertEqual((mark, end), ("<!-- cloud-agent:message", "-->"))
        return json.loads(line)

    def test_only_the_signed_comment_speaks_as_the_operator(self):
        self.ended(self.ordered("say", "Take <port> 443 & push.", "walle-tv"))
        self.assertEqual(self.say("Skills", kind="answer", answers="q1")["status"], "sent")
        found = [self.head(body) for _, body in self.comments]
        for head in found:
            self.assertRegex(head.pop("id"), r"^m-[0-9a-f]{12}$")
        self.assertEqual(found, [{"v": 1, "kind": "say", "from": "Operator", "answers": None}, {"v": 1, "kind": "answer", "from": "Skills", "answers": "q1"}])
        self.assertTrue(self.comments[0][1].endswith("\n\nTake <port> 443 & push."))
        self.assertTrue(self.comments[1][1].endswith(TEXT))

    def test_an_answer_goes_out_exactly_when_the_cloud_agent_can_read_which_question_it_answers(self):
        for question in ("q1", "Port-443", "-1", "x" * 32):
            with self.subTest(question):
                self.assertEqual(self.say("Skills", kind="answer", answers=question)["status"], "sent")
                (read,) = cloudtalk.messages_of([comment(OPERATOR, self.comments.pop()[1])], OPERATOR["databaseId"], CLOUD["login"])
                self.assertEqual((read["kind"], read["from"], read["answers"]), ("answer", "Skills", question))
        for question in ("q.1", "q_1", "x" * 33, "", "q1\n"):
            with self.subTest(question):
                self.assertIn("answer with the id of the question", self.say("Skills", kind="answer", answers=question)["error"])
        self.assertEqual(self.comments, [])

    def test_a_comment_github_took_without_an_answer_stands_there_once(self):
        self.deaf = 2
        done = self.ended(self.ordered("stop", "", "walle-tv", "gui-look"))
        self.assertEqual((done["status"], [row["state"] for row in done["rows"]]), ("done", ["sent", "sent"]))
        self.assertEqual([(number, self.head(body)["kind"]) for number, body in self.comments], [(7, "stop"), (9, "stop")])

    def test_a_stop_a_restart_of_the_runner_cut_off_goes_on_by_itself_with_those_who_do_not_know_yet(self):
        killed, whole = self.lane, self.gh

        def dies(argv: list[str], stdin: str | None) -> tuple[int, str, str]:
            if stdin is not None and "issues/8/" in " ".join(argv):
                raise SystemExit
            return whole(argv, stdin)

        killed.desk = killed.desk._replace(gh=dies)
        with unittest.mock.patch("threading.excepthook"):
            job = self.ordered("stop", "", "walle-tv", "core-perf", "gui-look")
            self.settle(lambda: len(self.comments) == 1 and killed.idle())
        self.assertEqual(self.shown(job)["status"], "running")
        self.lane = self.new_lane()
        with unittest.mock.patch.object(signing, "LIFETIME", -1):
            self.assertEqual(self.post_json("/api/runner/restart", {}, self.client())[0], 200)
            done = self.ended(job)
        self.assertEqual((done["status"], [row["state"] for row in done["rows"]]), ("done", ["sent"] * 3))
        self.assertEqual([(number, self.head(body)["kind"]) for number, body in self.comments], [(7, "stop"), (8, "stop"), (9, "stop")])

    def test_the_longest_text_the_passkey_signs_arrives_whole(self):
        text = "<!--" * 100 + "x" * (19000 - 700)
        self.assertEqual(self.ended(self.ordered("say", text, "walle-tv"))["status"], "done")
        ((_, body),) = self.comments
        self.assertTrue(body.endswith(text.replace("<!--", "&lt;!--")))
        self.assertLessEqual(len(body), 20000)

    def test_a_secret_leaves_neither_by_a_signature_nor_by_the_tool(self):
        done = self.ended(self.ordered("say", "write to anna.b@example.org", "walle-tv"))
        self.assertEqual((done["status"], self.say("Skills", text="write to anna.b@example.org")["status"], self.comments), ("refused", "refused", []))
        self.assertIn("characters 10 to 27: a mail address", " ".join(done["words"]))


if __name__ == "__main__":
    unittest.main()
