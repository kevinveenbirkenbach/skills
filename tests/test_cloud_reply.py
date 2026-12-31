"""Exercise the signed answer to a cloud agent this laptop cannot reach (requirement 437)."""

from __future__ import annotations

import contextlib
import io
import json
import time
import unittest
import unittest.mock

from cloud_order_case import OWNER, SECRET, TOPICS, OrderCase
from cloud_support import ask, listed, write_list
from hub_support import runner, signing
from kvb_orchestrator import batches, skill_scripts
from kvb_orchestrator.cloudasking import PUBLIC, way_to

BUY, DROP = ask("q1", to="operator", kind="money", text="May I buy the domain?", way="I use the free one."), ask("q2", to="operator", kind="delete", text="May I drop the table?", way="I keep it.")
KIND = "cloud-reply"
TAKEN, NEWER = "1" * 40, "2" * 40


class ReplyCase(OrderCase):
    def setUp(self):
        super().setUp()
        self.asking(BUY)

    def asking(self, *questions: dict, **changed: object) -> None:
        """Args:
            changed: what differs in the list from an agent with an open
                pull request that no start log names.
        """
        pull = {"number": TOPICS["walle-tv"], "url": "https://github.com/o/r/pull/7", "draft": True, "checks": "none"}
        write_list(self.kept, [listed("walle-tv", **{"answerable": False, "account": "account-9", "pull": pull, "questions": list(questions), **changed})], 0, "")

    def cards(self) -> list[dict]:
        return [item for item in self.snapshot()["inbox"] if item["kind"] == "decision"]

    def answered(self, card: dict, label: str) -> None:
        entry = self.entry("decision", card["id"], label, "")
        with unittest.mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve([entry], self.signed([entry], self.signer))[0], 202)
            self.settle(lambda: self.replies())
            self.drained()

    def replies(self) -> list[dict]:
        return [job for job in self.httpd.hub.jobs.listed() if job["kind"] == KIND]

    def ended_reply(self) -> dict:
        """Returns:
            The answer's job once the lane of the runner is through with it.
        """
        self.lane.once()
        self.settle(lambda: self.replies()[0]["status"] not in ("queued", "running"))
        return self.replies()[0]


class TestReply(ReplyCase):
    def test_the_signed_words_go_as_the_answer_to_that_question_below_the_pull_request(self):
        (card,) = self.cards()
        self.answered(card, "No: keep the free one")
        self.assertEqual(self.ended_reply()["status"], "done")
        ((key, kind, sender, text),) = self.sender.sent
        self.assertEqual((key, kind, sender), ("o/r#7", "answer", "Operator"))
        self.assertIn("May I buy the domain?", text)
        self.assertTrue(text.endswith(": No: keep the free one"), text)
        status, _, body = self.get("/api/cloud-agents")
        self.assertEqual((status, json.loads(body)["lanes"][0]["questions"][0]["card"]), (200, {"id": card["id"], "status": "sent"}))

    def test_an_answer_goes_out_although_the_rules_of_the_cloud_cannot_be_read_and_that_is_told(self):
        (card,) = self.cards()
        script = self.rules / "cloud_rules.py"
        (self.rules / "state.json").write_text("no json", encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()) as said:
            runner.cloudorders.keep_state(self.lane.desk._replace(rules=script, state=self.state / "rules.json"), lambda: False)
        self.assertIn("the hub shows the cloud rules as they were before the order", said.getvalue())
        self.answered(card, "No: keep the free one")
        self.assertEqual((self.ended_reply()["status"], len(self.sender.sent)), ("done", 1))

    def test_an_answer_signed_for_the_session_is_never_written_in_public_after_a_change_of_the_account(self):
        def public(card: dict) -> list[bool]:
            return [option["description"].endswith(PUBLIC) for option in card["options"]]

        self.asking(BUY, answerable=True, account="account-1")
        with unittest.mock.patch.object(type(self.httpd.hub), "signed_in", return_value="account-1") as signed_in:
            (card,) = self.cards()
            entry = self.entry("decision", card["id"], "No: my private reason", "")
            with unittest.mock.patch.object(batches, "UNDO", 0.05):
                signed_in.return_value = "account-2"
                self.assertEqual(self.approve([entry], self.signed([entry], self.signer))[0], 202)
                self.settle(lambda: [found["id"] for found in self.cards()] not in ([], [card["id"]]))
                self.drained()
            (anew,) = self.cards()
            self.assertEqual((public(card), public(anew), self.httpd.hub.jobs.listed()), ([False, False], [True, True], []))
            self.answered(anew, "Yes")
        self.assertEqual(self.ended_reply()["status"], "done")
        ((key, kind, _, text),) = self.sender.sent
        self.assertEqual((key, kind, text.rpartition(": ")[2]), ("o/r#7", "answer", "Yes"))

    def test_an_answer_goes_into_the_session_first_and_nowhere_without_a_number_or_an_open_pull_request(self):
        lane, plain = {"account": "account-1", "answerable": True, "pull": {"number": 7}, "ended": None}, {**BUY, "id": ""}
        for name, changes, question, way in (
            ("session", {}, BUY, "cloud-answer"), ("other account", {"account": "account-2"}, BUY, KIND), ("no start log", {"answerable": False}, BUY, KIND),
            ("no number", {"answerable": False}, plain, ""), ("no pull request", {"answerable": False, "pull": None}, BUY, ""), ("ended", {"answerable": False, "ended": time.time()}, BUY, ""),
        ):
            with self.subTest(name):
                self.assertEqual(way_to({**lane, **changes}, question, "account-1"), way)

    def test_the_host_sends_only_to_the_one_open_question_its_own_list_names(self):
        (card,) = self.cards()
        self.answered(card, "Yes")
        for name, prepare in {
            "another question": lambda: self.asking(DROP), "closed": lambda: self.asking(BUY, ended=time.time()), "no pull request": lambda: self.asking(BUY, pull=None), "two alike": lambda: self.asking(BUY, {**BUY, "id": "q2"}),
            "no list": lambda: (self.kept / "github" / "cloud-agents.json").unlink(),
        }.items():
            with self.subTest(name):
                prepare()
                with self.assertRaisesRegex(signing.Refused, "names no open question"):
                    runner.cloudlane.cloudreply.asked_by(self.replies()[0]["item"], self.lane.desk.agents)
        self.assertEqual(self.ended_reply()["status"], "refused")
        self.assertEqual(self.sender.tried, [])

    def test_an_answer_with_a_secret_or_to_a_closed_pull_request_reaches_nobody_and_waits_on_the_operator(self):
        (card,) = self.cards()
        self.answered(card, f"No: the login is {SECRET}")
        job = self.ended_reply()
        self.assertEqual((job["status"], self.sender.tried), ("refused", []))
        self.assertIn("would publish a secret", job["output"])
        self.assertNotIn(SECRET, job["output"])
        self.assertEqual([item["job"]["status"] for item in self.snapshot()["inbox"] if item["kind"] == "operator"], ["refused"])

    def test_an_answer_to_an_agent_that_hears_nothing_but_a_stop_is_not_sent_and_waits_on_the_operator(self):
        self.pulls[7] = {"state": "open", "user": {"login": OWNER}, "head": {"ref": "cloud/walle-tv"}}
        (card,) = self.cards()
        self.answered(card, "Yes")
        job = self.ended_reply()
        self.assertEqual((job["status"], self.sender.tried), ("failed", []))
        self.assertIn("nothing but a stop", job["output"])
        self.assertEqual([item["job"]["status"] for item in self.snapshot()["inbox"] if item["kind"] == "operator"], ["failed"])

    def test_the_runner_takes_no_answer_without_the_signature_of_the_operator(self):
        (card,) = self.cards()
        self.answered(card, "Yes")
        claimed = {**self.replies()[0], "kind": KIND}
        for name, changes in {"no proof": {"proof": None}, "other words": {"item": {**claimed["item"], "text": claimed["item"]["text"] + " and pay"}}, "local agent": {"item": {**claimed["item"], "to": "Skills"}}}.items():
            with self.subTest(name):
                self.assertIn("refused: ", runner.cloudorders.refusal({**claimed, **changes}, self.trust, self.lane.desk.standing) or "")
        self.assertIsNone(runner.cloudorders.refusal(claimed, self.trust, self.lane.desk.standing))


class TestBesideTheOthers(ReplyCase):
    def test_the_lane_of_the_rows_leaves_the_answer_to_the_lane_of_the_cloud(self):
        (card,) = self.cards()
        self.answered(card, "Yes")
        host = runner.Host("/bin/sh", operator=None, council=self.council, markers=self.state / runner.MARKERS)
        runner.cycle(runner.hub_api.base_url(self.port), self.trust, None, host, None)
        self.assertEqual((self.replies()[0]["status"], self.sender.tried), ("queued", []))
        self.assertEqual(self.ended_reply()["status"], "done")

    def gh(self, argv: list[str], stdin: str | None) -> tuple[int, str, str]:
        if "/compare/" in argv[-1]:
            return 0, json.dumps({"status": "ahead", "total_commits": 1, "commits": [{"sha": NEWER}]}), ""
        return super().gh(argv, stdin)

    def test_a_line_takes_the_draft_over_and_the_signed_answer_still_reaches_the_agent(self):
        self.pulls[7] = {**self.pulls[7], "head": {"ref": "feature/walle-tv", "sha": NEWER}}
        (card,) = self.cards()
        self.answered(card, "Yes")
        message, told = {"sender": "Main 2.0", "repo": "o/r", "number": 7, "topic": "walle-tv", "kind": "takeover", "text": "I repair the tests.", "answers": TAKEN}, []
        self.assertIsNone(runner.cloudorders.refusal({"kind": "cloud-message", "message": message}, self.trust, self.lane.desk.standing))
        runner.cloudorders.send_message({"message": message}, self.lane.desk, told.append)
        self.assertEqual(self.ended_reply()["status"], "done")
        self.assertEqual([(key, kind, sender) for key, kind, sender, _ in self.sender.sent], [("o/r#7", "takeover", "Main 2.0"), ("o/r#7", "answer", "Operator")])
        self.assertIn(NEWER[:10], json.dumps(told[-1]))
        self.assertIn(f"({signing.choice_question(signing.cloud_question(BUY))}): Yes", self.sender.sent[-1][3])
        self.assertIn(BUY["way"], self.sender.sent[-1][3])

    def test_a_failed_row_is_told_with_its_word_while_a_refused_answer_has_no_row(self):
        (card,) = self.cards()
        self.answered(card, "Yes")
        self.asking(DROP)
        self.assertEqual(self.ended_reply()["status"], "refused")
        self.assertEqual([args for script, args in self.scripts.calls if script == skill_scripts.OPERATOR_SCRIPT], [])
        fields = {"task": "operator/greet", "command": "git push origin x", "directory": str(self.outside), "sha256": "", "status": "running", "proof": None}
        job = self.httpd.hub.jobs.add({**fields, "code": None, "output": "", "created_ts": time.time(), "started": time.time(), "finished": None, "dismissed": False})
        report = json.dumps({"output": "! [rejected] x", "code": 1, "refused": False}).encode()
        self.assertEqual(self.call("POST", f"/api/runner/{job['id']}/report", report, {**self.client(), "Content-Type": "application/json"})[0], 200)
        ((name, *_, word),) = [args for script, args in self.scripts.calls if script == skill_scripts.OPERATOR_SCRIPT]
        self.assertEqual((name, word), ("failed", "--word=remote changed"))


if __name__ == "__main__":
    unittest.main()
