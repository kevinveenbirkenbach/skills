from __future__ import annotations

import json
import os
import re
import time
import unittest
import unittest.mock
from pathlib import Path

from cloud_support import SESSION, Round, ask, asks, listed, write_list
from hub_case import HubCase
from hub_support import RASCI, key, runner, signing
from kvb_orchestrator import accounts, batches
from kvb_orchestrator.cloudagents import CLOUD_FILE, CLOUD_ROUTE
from kvb_orchestrator.cloudasking import ANSWERS
from kvb_orchestrator.records import digest
from stubs import stub

cloudanswer = runner.cloudanswer
TOPIC = "walle-tv"
ASKER = f"cloud/{TOPIC}"
QUESTION = "Port 80 or 443? I took 443 meanwhile."
EMAIL = "one@example.org"
SESSION_ID = SESSION.rsplit("/", 1)[1]
ISLAND = re.compile(r'id="cloud-agents" type="application/json">(.*?)</script>', re.DOTALL)


class CloudCase(HubCase):
    def setUp(self):
        super().setUp()
        self.signer = self.pin()
        self.write_council({accounts.SESSION_ACCOUNTS: json.dumps({"session": "s1", "email": EMAIL}) + "\n"})
        self.label("the first one, account-1")

    def label(self, note: str) -> None:
        """Args:
            note: the operator's note of the account the host is signed in to.
        """
        ledger = self.httpd.hub.accounts.ledger
        ledger.keep(lambda _account: False)
        moment = {"day": 1, "time": "09:00"}
        ledger.add({"provider": "Anthropic", "email": EMAIL, "reset": moment, "resubscribe": "", "autorenew": True, "limit": None, "note": note})

    def write(self, *lanes: dict) -> None:
        write_list(self.kept, list(lanes), 0, "")

    def asking(self, *questions: dict, **fields: object) -> dict:
        return listed(TOPIC, **{"state": "needs you", "questions": list(questions) if questions else [asks(QUESTION)], **fields})

    def cards(self) -> list[dict]:
        return [item for item in self.snapshot()["inbox"] if item["kind"] == "decision"]

    def served(self) -> dict[str, dict]:
        status, _, body = self.get(CLOUD_ROUTE)
        self.assertEqual(status, 200, body)
        return {lane["topic"]: lane for lane in json.loads(body)["lanes"]}

    def asked(self) -> dict | None:
        """Returns:
            The card of the agent's first question as the page gets it.
        """
        return self.served()[TOPIC]["questions"][0]["card"]


class TestList(CloudCase):
    def test_the_route_serves_the_list_with_its_age_and_a_missing_or_broken_file_no_list(self):
        write_list(self.kept, [listed("one"), listed("two")], 900, "GitHub did not answer")
        found = json.loads(self.get(CLOUD_ROUTE)[2])
        self.assertEqual(([lane["topic"] for lane in found["lanes"]], found["error"]), (["one", "two"], "GitHub did not answer"))
        self.assertAlmostEqual(found["checked"] - found["t"], 900, delta=1)
        file = self.kept / "github" / CLOUD_FILE
        file.write_text("{", encoding="utf-8")
        self.assertEqual(json.loads(self.get(CLOUD_ROUTE)[2])["lanes"], None)
        file.unlink()
        self.assertEqual(json.loads(self.get(CLOUD_ROUTE)[2])["lanes"], None)
        self.assertEqual(self.cards(), [])

    def test_a_lane_github_gives_no_answer_for_tells_since_when_and_one_it_answers_for_does_not(self):
        since = time.time() - 720
        self.write(listed("answered", read=since), listed("silent", unread=True, read=since), listed("never", unread=True), listed("broken", unread=True, read="soon"))
        self.assertEqual({topic: lane["read"] for topic, lane in self.served().items()}, {"answered": None, "silent": since, "never": None, "broken": None})

    def test_the_sealed_postbox_is_served_field_by_field_and_not_at_all_on_a_host_without_one(self):
        self.write(listed("one"))
        self.assertIsNone(json.loads(self.get(CLOUD_ROUTE)[2])["postbox"])
        held = {"on": True, "at": 5.0, "error": "two\nlines", "told": ["x"], "agents": [{"topic": "one", "joined": True, "sent": "yes"}, {"topic": "../x"}, "y"]}
        (self.kept / "github" / "cloud-postbox.json").write_text(json.dumps(held), encoding="utf-8")
        self.assertEqual(json.loads(self.get(CLOUD_ROUTE)[2])["postbox"], {"at": 5.0, "error": "an error the page cannot show", "agents": [{"topic": "one", "joined": True, "sent": False}]})

    def test_the_page_comes_with_the_list_of_the_route_whose_text_stays_data_there_and_a_broken_file_stops_no_page(self):
        self.write(self.asking(asks("</script><script>alert(1)</script>")), listed("two"))
        for name, broken in (("whole", None), ("broken", "{")):
            with self.subTest(name):
                if broken:
                    (self.kept / "github" / CLOUD_FILE).write_text(broken, encoding="utf-8")
                status, _, body = self.get("/")
                self.assertEqual(status, 200, body)
                self.assertEqual(json.loads(ISLAND.search(body.decode("utf-8")).group(1)), json.loads(self.get(CLOUD_ROUTE)[2]))


class TestCard(CloudCase):
    def test_a_question_becomes_one_card_and_is_not_asked_again_while_it_stands(self):
        self.write(self.asking(), listed("quiet-one"))
        (card,) = self.cards()
        self.assertEqual((card["agent"], card["title"], [option["label"] for option in card["options"]]), (ASKER, QUESTION, ["Yes", "No"]))
        self.write(self.asking(pushed=time.time()))
        self.assertEqual([item["id"] for item in self.cards()], [card["id"]])
        self.assertEqual(self.asked(), {"id": card["id"], "status": "pending"})

    def test_a_push_without_the_question_closes_the_card_and_another_question_opens_a_new_one(self):
        self.write(self.asking())
        (first,) = self.cards()
        self.write(listed(TOPIC))
        self.assertEqual(self.cards(), [])
        self.write(self.asking(asks("Which name?")))
        (second,) = self.cards()
        self.assertEqual((second["title"], second["id"] != first["id"]), ("Which name?", True))

    def test_only_a_session_of_the_account_the_operator_labelled_as_signed_in_gets_a_card(self):
        self.write(self.asking(account="account-2"), listed("walle-none", questions=[asks(QUESTION)], account=""))
        self.assertEqual(self.cards(), [])
        self.assertEqual([lane["questions"][0]["card"] for lane in self.served().values()], [None, None])
        self.label("no label here")
        self.write(self.asking())
        self.assertEqual(self.cards(), [])
        self.label("account-2")
        self.write(self.asking(account="account-2"), listed("walle-none", questions=[asks(QUESTION)], account=""))
        self.assertEqual([card["agent"] for card in self.cards()], [ASKER])

    def test_only_a_question_to_the_operator_becomes_a_card_which_names_the_way_taken_and_each_one_has_its_own(self):
        money, risk = ask("q2", to="operator", kind="money", text="Buy it?", way="I took the free one."), ask("q3", to="operator", kind="risk", text="Close port 80?", way="")
        self.write(self.asking(ask("q1"), money, risk))
        self.assertEqual({card["title"] for card in self.cards()}, {"Buy it? It went on meanwhile: I took the free one.", "Close port 80?"})
        self.assertEqual([(one["id"], one["card"] and one["card"]["status"]) for one in self.served()[TOPIC]["questions"]], [("q1", None), ("q2", "pending"), ("q3", "pending")])
        self.write(self.asking(ask("q1"), risk))
        self.assertEqual([card["title"] for card in self.cards()], ["Close port 80?"])

    def test_an_agent_with_neither_a_start_log_nor_an_open_pull_request_gets_no_card_since_no_answer_could_reach_it(self):
        self.write(self.asking(answerable=False))
        self.assertEqual((self.cards(), self.asked()), ([], None))

    def test_a_card_asked_before_questions_had_numbers_stays_the_card_of_its_question(self):
        fields = {"question": QUESTION, "options": ANSWERS, "agent": ASKER, "recommended": "", "documents": [], "documents_sha256": "", "sent": None, "status": "pending", "choice": None, "decided": None, "created_ts": time.time()}
        record = self.httpd.hub.decisions.add({**fields, "lane": digest(f"{TOPIC}\n{QUESTION}")})
        self.write(self.asking())
        self.assertEqual([card["id"] for card in self.cards()], [record["id"]])

    def test_an_unreadable_list_leaves_the_card_and_an_asker_is_no_agent_of_the_hub(self):
        self.write(self.asking())
        before = self.cards()
        (self.kept / "github" / CLOUD_FILE).write_text("[]", encoding="utf-8")
        self.assertEqual(self.cards(), before)
        state = self.snapshot()
        self.assertNotIn(ASKER, json.dumps([state["people"], state["graph"]]))


class AnswerCase(CloudCase):
    def setUp(self):
        super().setUp()
        self.log = Round(self.council, "cloud-1").lane(TOPIC, 60, SESSION)
        self.program = stub("hub/runner/agentbox.sh", self.state / "claude" / "agentbox")
        patch = unittest.mock.patch.object(cloudanswer, "PROGRAM", str(self.program))
        patch.start()
        self.addCleanup(patch.stop)
        self.trust = runner.verifier.Trust(approvers=self.approvers, replay=self.replay / "runner.json", origin=self.origin)
        self.write(self.asking())
        (self.card,) = self.cards()

    def answer(self, label: str) -> dict:
        """Returns:
            The job of the answer the operator signed with the passkey.
        """
        entry = self.entry("decision", self.card["id"], label, "")
        with unittest.mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve([entry], self.signed([entry], self.signer))[0], 202)
            self.settle(lambda: self.httpd.hub.decisions.get(self.card["id"])["status"] == "decided")
            self.drained()
        (job,) = [job for job in self.httpd.hub.jobs.listed() if job.get("kind") == cloudanswer.KIND]
        return job

    def handed(self, label: str) -> tuple[dict, dict]:
        """Returns:
            What the hub hands to answer_lane() once the operator signed
            label with the passkey.
        """
        entry = self.entry("decision", self.card["id"], label, "")
        with unittest.mock.patch.object(type(self.httpd.hub), "answer_lane", return_value="") as taken, unittest.mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve([entry], self.signed([entry], self.signer))[0], 202)
            self.settle(lambda: taken.called)
            self.drained()
        return taken.call_args.args

    def cycle(self) -> None:
        forged = runner.Forge(sample=None, gh=None, audit=self.state / runner.AUDIT, sources=None, confirm=runner.github_actions.notifier(None, runner.CONFIRM_SECONDS))
        scripts = runner.Scripts(register=runner.Register(RASCI, self.council), gates=None, queue=None, schedules=None, radio=None, notes=None)
        host = runner.Host(shell=str(self.shell), operator=None, council=self.council, markers=self.state / runner.MARKERS, session=dict)
        runner.cycle(runner.hub_api.base_url(self.port), self.trust, scripts, host, forged)

    def sent(self) -> str | None:
        argv = self.program.parent / "agentbox.argv"
        return argv.read_text(encoding="utf-8") if argv.exists() else None

    def program_prints(self, text: str) -> None:
        self.program.write_text(f"#!/bin/sh\necho '{text}'\n", encoding="utf-8")


class TestAnswer(AnswerCase):
    def test_the_signed_answer_reaches_the_session_through_the_documented_call_and_nobody_else(self):
        job = self.answer("Yes")
        self.assertEqual(self.asked(), {"id": self.card["id"], "status": "queued"})
        self.assertEqual(self.sent(), None)
        self.cycle()
        text = signing.choice_text(self.card["id"], QUESTION, "Yes")
        self.assertEqual(self.sent(), f"-p\n{text}\n--cloud\n{SESSION_ID}\n")
        folder = self.program.parent
        self.assertEqual(set((folder / "agentbox.env").read_text(encoding="utf-8").split()) - {"PWD", "SHLVL", "_", "OLDPWD"}, {"HOME", "PATH"})
        self.assertEqual((folder / "agentbox.cwd").read_text(encoding="utf-8").strip(), str(Path.home().resolve()))
        self.assertEqual(self.httpd.hub.jobs.get(job["id"])["status"], "done")
        self.assertEqual(self.asked()["status"], "sent")
        self.assertEqual(self.scripts.calls, [])
        self.write(self.asking(pushed=time.time()))
        self.assertEqual(self.cards(), [])

    def test_words_of_his_own_arrive_with_their_line_breaks(self):
        words = "No: take 8443\nand write it down"
        self.answer(words)
        self.cycle()
        self.assertEqual(self.sent(), f"-p\n{signing.choice_text(self.card['id'], QUESTION, words)}\n--cloud\n{SESSION_ID}\n")

    def test_a_hub_that_ends_halfway_asks_again_or_sends_the_answer_once_and_never_leaves_it_queued(self):
        answer, hub = self.handed("Yes"), self.httpd.hub
        for ledger, write in ((hub.jobs, "insert"), (hub.decisions, "decide")):
            with unittest.mock.patch.object(ledger, write, side_effect=OSError("the hub ends")), self.assertRaises(OSError):
                hub.answer_lane(*answer)
            self.assertEqual(self.asked()["status"], "pending")
        self.assertEqual(hub.answer_lane(*answer), "already handed to the runner")
        self.cycle()
        self.assertEqual(self.asked()["status"], "sent")
        self.assertEqual((hub.answer_lane(*answer), hub.decisions.get(self.card["id"])["choice"]), ("already decided", "Yes"))
        self.assertEqual([job["status"] for job in hub.jobs.listed()], ["done"])

    def test_a_call_that_prints_an_error_counts_as_failed_and_its_words_wait_on_the_operator(self):
        self.program_prints("Error: cloud session is archived and cannot accept new messages")
        self.answer("Yes")
        self.cycle()
        self.assertEqual(self.asked()["status"], "failed")
        (item,) = [item for item in self.snapshot()["inbox"] if item["kind"] == "operator"]
        self.assertEqual((item["id"], item["job"]["status"]), (ASKER, "failed"))
        self.assertIn("is archived", item["job"]["output"])


class TestRefusal(AnswerCase):
    def claim(self, job: dict) -> dict:
        status, _, body = self.call("POST", f"/api/runner/{job['id']}/claim", b"{}", {**self.client(), "Content-Type": "application/json"})
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def test_the_runner_sends_only_the_exact_signed_answer_of_a_decision_to_a_cloud_agent(self):
        claimed = self.claim(self.answer("Yes"))
        item, now = claimed["item"], time.time()
        stranger = key(-7, "stranger").proof(claimed["proof"]["payload"], self.origin)
        for name, changes in {
            "text": {"item": {**item, "text": item["text"] + " and push"}}, "other topic": {"item": {**item, "to": "cloud/core-perf"}}, "local agent": {"item": {**item, "to": "Stage"}},
            "path": {"item": {**item, "to": "cloud/../x"}}, "class": {"item": {**item, "class": "post"}}, "upload": {"item": {**item, "upload": "x"}}, "no decision": {"item": {**item, "text": "Push it"}},
            "hidden": {"item": {**item, "text": item["text"] + "\u202e"}}, "no item": {"item": None}, "no proof": {"proof": None}, "rule": {"proof": {"rules": []}}, "stranger": {"proof": stranger},
        }.items():
            with self.subTest(name):
                self.assertIn("refused: ", cloudanswer.refusal({**claimed, **changes}, self.trust, now) or "")
        self.assertIsNone(cloudanswer.refusal(claimed, self.trust, now))
        self.assertIn("already used", cloudanswer.refusal(claimed, self.trust, now))

    def test_without_a_start_log_that_names_a_session_nothing_is_sent(self):
        self.log.rename(self.outside / "log")
        self.answer("Yes")
        for name, prepare in {
            "no log": lambda: None, "a link": lambda: self.log.symlink_to(self.outside / "log"),
            "another form": lambda: self.log.write_text("View: https://claude.ai/code/session_01abc;rm\nhttps://claude.ai/code/../session_01abcdefghij\n", encoding="utf-8"),
        }.items():
            with self.subTest(name):
                self.log.unlink(missing_ok=True)
                prepare()
                self.assertIsNone(cloudanswer.session_of(TOPIC, self.council))
        self.cycle()
        self.assertEqual((self.sent(), self.asked()["status"]), (None, "failed"))

    def test_the_newest_start_of_a_topic_names_the_session(self):
        later = Round(self.council, "cloud-2").lane(TOPIC, 5, "https://claude.ai/code/session_02klmnopqrst")
        times = self.log.stat().st_mtime_ns
        for moment, found in ((times + 1, "session_02klmnopqrst"), (times - 1, SESSION_ID)):
            with self.subTest(found=found):
                os.utime(later, ns=(moment, moment))
                self.assertEqual(cloudanswer.session_of(TOPIC, self.council), found)


if __name__ == "__main__":
    unittest.main()
