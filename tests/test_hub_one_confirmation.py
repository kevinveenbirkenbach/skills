from __future__ import annotations

import json
import subprocess
import time
import unittest
from unittest import mock

from hub_case import HubCase
from hub_support import HUB, OPTIONS, REPO_ROOT, files_read, key, signing
from kvb_orchestrator import asking, batches, handover
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.register import REGISTER, operator_rows, read_register
from kvb_orchestrator.skill_scripts import OPERATOR_SCRIPT, RADIO, Scripts

COMMAND = "python3 approval.py commit --port 8737 --review {review} --gate pass"
BOUND = {"slug": "bound-x", "command": "git status", "dir": "/", "reason": "after the pick"}
RETRY_PROBE = r"""
const [stamp, sign] = ["progressstamp", "signitems"].map((name) => require(`${process.argv[1]}/${name}.js`));
console.log(JSON.stringify(stamp.retryItems(JSON.parse(process.argv[2]), sign.items)));
"""


def bound_options(directory: str) -> list[dict]:
    return [{**OPTIONS[0], "row": {**BOUND, "dir": directory}}, OPTIONS[1]]


class TestBoundOptionShape(unittest.TestCase):
    def test_a_bound_option_keeps_its_row_spec_and_anything_else_is_refused(self):
        taken = asking.option_of({**OPTIONS[0], "row": BOUND}, True)
        self.assertEqual(taken["row"], handover.row_spec(BOUND))
        for raw in ({**OPTIONS[0], "row": "git status"}, {**OPTIONS[0], "row": {"slug": "x"}}, {**OPTIONS[0], "row": {**BOUND, "extra": "1"}}):
            with self.subTest(raw=raw), self.assertRaises(ToolError):
                asking.option_of(raw, True)

    def test_a_decision_the_permission_hook_asks_never_binds_a_row(self):
        with self.assertRaises(ToolError):
            asking.option_of({**OPTIONS[0], "row": BOUND}, False)

    def test_the_page_signs_the_row_of_the_picked_option_only(self):
        shown = handover.shown_options("d" * 16, [{**OPTIONS[0], "row": handover.row_spec(BOUND)}, OPTIONS[1]])
        self.assertEqual(shown[0]["handover"], {"task": "operator/bound-x", "command": "git status", "directory": "/"})
        self.assertNotIn("row", shown[0])
        self.assertNotIn("handover", shown[1])


class OneConfirmationCase(HubCase):
    def setUp(self):
        super().setUp()
        home = self.state / "home"
        home.mkdir()
        self.real = Scripts(REPO_ROOT / "skills", self.council, home).run
        self.radio: list[list[str]] = []
        self.scripts.run = self.routed

    def routed(self, script: str, args: list[str]) -> dict:
        if script == RADIO:
            self.radio.append(args)
            return {"command": "radio", "code": 0, "stdout": "", "stderr": ""}
        return self.real(script, args)

    def match_cards(self) -> dict:
        return {card["id"]: card for card in json.loads(self.get("/api/match")[2])["cards"]}

    def released(self, entries: list[dict], proof: dict | None, check) -> None:
        with mock.patch.object(batches, "UNDO", 0.05):
            status, _, body = self.approve(entries, proof)
            self.assertEqual(status, 202, body)
            self.settle(check)
            self.drained()

    def job_of(self, task: str) -> dict:
        return max((job for job in self.httpd.hub.jobs.listed() if job["task"] == task), key=lambda job: job["created_ts"])

    def ended(self, task: str, code: int, output: str) -> None:
        job = self.job_of(task)
        self.httpd.hub.claim(job["id"], b'{"shown": true}')
        self.httpd.hub.report(job["id"], json.dumps({"output": output, "code": code, "refused": False, "checked": True}).encode())


class TestApprovedCommitCard(OneConfirmationCase):
    def requested(self) -> str:
        row = {"slug": "commit-x", "command": COMMAND, "dir": str(self.pages), "reason": "commit x"}
        result = self.tool("review_request", {**self.arguments("feat: once", "", self.page("once.html", "<!doctype html><title>p</title>")), "agent": "Skills", "row": row})
        self.assertFalse(result["isError"], result)
        return result["structuredContent"]["id"]

    def approved(self) -> tuple[str, object]:
        review_id = self.requested()
        entry = [self.entry("review", review_id, "", "")]
        signer = self.pin()
        self.released(entry, self.signed(entry, signer), lambda: any(job.get("source") == f"review:{review_id}" for job in self.httpd.hub.jobs.listed()) and f"review:{review_id}" in self.match_cards())
        return review_id, signer

    def test_an_approved_card_stays_greyed_tells_its_agent_and_no_command_card_appears(self):
        review_id, _ = self.approved()
        cards = self.match_cards()
        self.assertEqual([card_id for card_id in cards if card_id.startswith("operator:")], [])
        card = cards[f"review:{review_id}"]
        self.assertEqual((card["blocked_kind"], card["entry"], card["ref"], card["progress"]["source"]), (handover.HANDED, "operator", "operator/commit-x", f"review:{review_id}"))
        self.assertTrue(card["blocked"])
        told = [args for args in self.radio if args[:2] == ["send", "call"]]
        self.assertEqual(len(told), 1, self.radio)
        self.assertIn(f"review {review_id}", told[0][-1])
        self.assertIn("operator/commit-x", told[0][-1])

    def test_the_stamp_walks_running_then_done_with_the_commit_and_the_row_closes(self):
        review_id, _ = self.approved()
        job = self.job_of("operator/commit-x")
        self.httpd.hub.claim(job["id"], b'{"shown": true}')
        running = self.match_cards()[f"review:{review_id}"]
        self.assertEqual(running["blocked_kind"], "running")
        self.assertIsNotNone(running["progress"]["started"])
        sha = "ab" * 20
        self.httpd.hub.report(job["id"], json.dumps({"output": f"committed {sha}: tree x on main", "code": 0, "refused": False, "checked": True}).encode())
        done = self.match_cards()[f"review:{review_id}"]
        self.assertEqual((done["blocked_kind"], done["progress"]["result"]), (handover.DONE, f"committed {sha[:12]}"))
        self.assertNotIn("operator/commit-x", [row["task"] for row in operator_rows(read_register(self.council / REGISTER))])
        self.httpd.hub.jobs.change(job["id"], {"finished": time.time() - handover.DONE_KEPT - 1})
        self.assertNotIn(f"review:{review_id}", self.match_cards())

    def test_a_failed_run_turns_red_and_retry_needs_a_new_signature_never_the_first(self):
        review_id, signer = self.approved()
        first = self.job_of("operator/commit-x")
        self.ended("operator/commit-x", 1, "verify\nrefused: the staged tree moved")
        card = self.match_cards()[f"review:{review_id}"]
        self.assertEqual((card["blocked_kind"], card["progress"]["code"]), ("failed", 1))
        self.assertIn("refused: the staged tree moved", card["progress"]["tail"])
        self.assertNotIn("add the row again", card["blocked"])
        status, _, body = self.post_json(handover.RETRY_SIGN_ROUTE, {"card": f"review:{review_id}"}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        challenge = json.loads(body)["payload"]
        review = self.httpd.hub.reviews.get(review_id)
        expected = {signing.item_hash(signing.review_item(review_id, review["repo"], review["worktree"], review["branch"], review["tree"], review.get("diff_sha256", ""))),
                    signing.item_hash(signing.operator_item("operator/commit-x", COMMAND.replace(handover.MARK, review_id), str(self.pages))),
                    signing.item_hash(signing.match_item("operator:operator/commit-x", ""))}
        self.assertEqual(set(challenge["items"]), expected)
        page = subprocess.run(["node", "-e", RETRY_PROBE, str(HUB / "templates"), json.dumps(card)], capture_output=True, text=True, timeout=60, check=True)
        self.assertEqual({signing.item_hash(item) for item in json.loads(page.stdout)}, expected)
        replayed = self.post_json(handover.RETRY_ROUTE, {"card": f"review:{review_id}", "proof": first["proof"]}, self.guard(self.host))
        self.assertNotEqual(replayed[0], 200, replayed[2])
        unsigned = self.post_json(handover.RETRY_ROUTE, {"card": f"review:{review_id}"}, self.guard(self.host))
        self.assertNotEqual(unsigned[0], 200, unsigned[2])
        proof = signer.proof(challenge, self.origin)
        status, _, body = self.post_json(handover.RETRY_ROUTE, {"card": f"review:{review_id}", "proof": proof}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        again = self.job_of("operator/commit-x")
        self.assertNotEqual(again["id"], first["id"])
        self.assertEqual((again["status"], again["proof"]["payload"], again["source"]), ("queued", challenge, f"review:{review_id}"))
        self.assertEqual(self.httpd.hub.reviews.get(review_id)["proof"]["payload"], challenge)
        self.assertEqual(self.match_cards()[f"review:{review_id}"]["blocked_kind"], handover.HANDED)

    def test_a_retry_signed_by_an_unpinned_key_never_reaches_the_review(self):
        review_id, _ = self.approved()
        self.ended("operator/commit-x", 1, "refused")
        before = self.httpd.hub.reviews.get(review_id)["proof"]
        challenge = json.loads(self.post_json(handover.RETRY_SIGN_ROUTE, {"card": f"review:{review_id}"}, self.guard(self.host))[2])["payload"]
        forged = key(-8, "stranger").proof(challenge, self.origin)
        status, _, body = self.post_json(handover.RETRY_ROUTE, {"card": f"review:{review_id}", "proof": forged}, self.guard(self.host))
        self.assertNotEqual(status, 200, body)
        self.assertEqual(self.httpd.hub.reviews.get(review_id)["proof"], before)
        self.assertEqual([job["status"] for job in self.httpd.hub.jobs.listed() if job["task"] == "operator/commit-x"], ["failed"])

    def test_a_retry_without_the_diff_it_would_sign_approves_nothing(self):
        review_id, _ = self.approved()
        self.ended("operator/commit-x", 1, "refused")
        self.httpd.hub.reviews.change(review_id, {"diff_sha256": "0" * 64})
        before = self.httpd.hub.reviews.get(review_id)["proof"]
        for route, more in ((handover.RETRY_SIGN_ROUTE, {}), (handover.RETRY_ROUTE, {"proof": before})):
            with self.subTest(route=route):
                status, _, body = self.post_json(route, {"card": f"review:{review_id}", **more}, self.guard(self.host))
                self.assertEqual(status, 400, body)
                self.assertIn(b"Its diff is no longer in the hub", body)
        self.assertEqual(self.httpd.hub.reviews.get(review_id)["proof"], before)

    def agent_adds(self, command: str) -> dict:
        args = ["add", "commit-x", "--dir", str(self.pages), "--command", command, "--reason", "r", "--check", "manual", "--kind", handover.ROW_KIND, "--session", "Skills"]
        return self.real(OPERATOR_SCRIPT, args)

    def added_again(self, code: int) -> None:
        review_id, _ = self.approved()
        self.ended("operator/commit-x", code, "committed " + "ab" * 20 if code == 0 else "refused")
        self.assertEqual(self.agent_adds("git status")["code"], 0)
        cards = self.match_cards()
        self.assertNotIn(f"review:{review_id}", cards)
        own = cards["operator:operator/commit-x"]
        self.assertEqual((own["kind"], own["command"], own.get("progress")), ("command", "git status", None))

    def test_a_row_added_again_after_its_job_failed_shows_its_own_command_never_the_approved_card(self):
        self.added_again(1)

    def test_a_row_added_again_after_its_job_ended_done_shows_its_own_command_never_the_approved_card(self):
        self.added_again(0)

    def test_a_second_card_of_the_slug_is_refused_when_requested_while_the_first_job_waits(self):
        first, _ = self.approved()
        row = {"slug": "commit-x", "command": COMMAND, "dir": str(self.pages), "reason": "commit x"}
        result = self.tool("review_request", {**self.arguments("feat: twice", "", self.page("twice.html", "<!doctype html><title>p</title>")), "agent": "Skills", "row": row})
        self.assertTrue(result["isError"], result)
        self.assertEqual([job["status"] for job in self.httpd.hub.jobs.listed() if job["task"] == "operator/commit-x"], ["queued"])
        self.assertIn(first, read_register(self.council / REGISTER)["operator/commit-x"]["title"])

    def test_a_new_card_of_the_slug_takes_over_the_failed_row_its_first_card_handed_and_runs(self):
        _, signer = self.approved()
        self.ended("operator/commit-x", 1, "refused")
        second = self.requested()
        entry = [self.entry("review", second, "", "")]
        self.released(entry, self.signed(entry, signer), lambda: any(job.get("source") == f"review:{second}" for job in self.httpd.hub.jobs.listed()))
        self.assertEqual(self.job_of("operator/commit-x")["status"], "queued")
        self.assertIn(f"--review {second}", read_register(self.council / REGISTER)["operator/commit-x"]["title"])

    def test_a_card_whose_slug_holds_a_row_added_without_a_handover_is_refused_when_requested(self):
        self.assertEqual(self.agent_adds("git status")["code"], 0)
        row = {"slug": "commit-x", "command": COMMAND, "dir": str(self.pages), "reason": "commit x"}
        result = self.tool("review_request", {**self.arguments("feat: blocked", "", self.page("blocked.html", "<!doctype html><title>p</title>")), "agent": "Skills", "row": row})
        self.assertTrue(result["isError"], result)
        self.assertEqual(self.httpd.hub.reviews.pending(), [])

    def test_a_running_run_sends_no_tail(self):
        review_id, _ = self.approved()
        job = self.job_of("operator/commit-x")
        self.httpd.hub.claim(job["id"], b'{"shown": true}')
        self.httpd.hub.jobs.change(job["id"], {"output": "token=ghp_" + "A1b2" * 9 + "\nworking"})
        self.assertEqual(self.match_cards()[f"review:{review_id}"]["progress"]["tail"], "")

    def test_a_failed_run_sends_its_tail_masked(self):
        review_id, _ = self.approved()
        secret = "ghp_" + "A1b2" * 9
        self.ended("operator/commit-x", 1, f"verify\ntoken={secret}\nrefused: the staged tree moved")
        cards = self.match_cards()
        self.assertIn("refused: the staged tree moved", cards[f"review:{review_id}"]["progress"]["tail"])
        self.assertNotIn(secret, json.dumps(cards))

    def test_a_done_run_sends_its_result_and_no_output(self):
        review_id, _ = self.approved()
        secret = "ghp_" + "A1b2" * 9
        self.ended("operator/commit-x", 0, f"token={secret}\ncommitted {'ab' * 20}: tree x on main")
        cards = self.match_cards()
        self.assertEqual((cards[f"review:{review_id}"]["progress"]["result"], cards[f"review:{review_id}"]["progress"]["tail"]), (f"committed {'ab' * 6}", ""))
        self.assertNotIn(secret, json.dumps(cards))

    def test_a_retry_of_a_card_whose_row_did_not_fail_is_refused(self):
        review_id, _ = self.approved()
        status, _, body = self.post_json(handover.RETRY_SIGN_ROUTE, {"card": f"review:{review_id}"}, self.guard(self.host))
        self.assertEqual(status, 409, body)


class TestBoundDecision(OneConfirmationCase):
    def asked(self, options: list[dict]) -> dict:
        return self.tool("decision_request", {"question": "Run it?", "options": options, "agent": "Skills", "recommended": ""})

    def test_a_row_operator_py_refuses_fails_the_request(self):
        result = self.asked([{**OPTIONS[0], "row": {**BOUND, "dir": "relative"}}, OPTIONS[1]])
        self.assertTrue(result["isError"], result)
        self.assertIn("the row is refused", json.dumps(result))

    def test_a_commit_row_is_never_bound_to_a_decision(self):
        result = self.asked([{**OPTIONS[0], "row": {**BOUND, "command": "python3 approval.py commit --port 8737 --review 0123456789abcdef --gate pass"}}, OPTIONS[1]])
        self.assertTrue(result["isError"], result)

    def test_one_pick_signs_choice_and_row_and_the_hub_adds_and_queues_the_row(self):
        decision_id = self.asked(bound_options(str(self.pages)))["structuredContent"]["id"]
        shown = next(item for item in self.snapshot()["inbox"] if item["id"] == decision_id)
        self.assertEqual(shown["options"][0]["handover"], {"task": "operator/bound-x", "command": "git status", "directory": str(self.pages)})
        entry = [self.entry("decision", decision_id, OPTIONS[0]["label"], "")]
        prepared = self.prepare(entry)
        row = signing.operator_item("operator/bound-x", "git status", str(self.pages))
        self.assertEqual(len(prepared["payload"]["items"]), 3)
        self.assertLessEqual({signing.item_hash(row), signing.item_hash(signing.match_item("operator:operator/bound-x", ""))}, set(prepared["payload"]["items"]))
        signer = self.pin()
        self.released(entry, self.signed(entry, signer), lambda: any(job.get("source") == f"decision:{decision_id}" for job in self.httpd.hub.jobs.listed()))
        self.assertEqual(self.choice(decision_id), OPTIONS[0]["label"])
        self.assertEqual(self.job_of("operator/bound-x")["status"], "queued")
        cards = self.match_cards()
        self.assertNotIn("operator:operator/bound-x", cards)
        self.assertEqual((cards[f"decision:{decision_id}"]["blocked_kind"], cards[f"decision:{decision_id}"]["kind"]), (handover.HANDED, "decision"))

    def test_a_pick_without_a_row_signs_the_choice_alone_and_adds_nothing(self):
        decision_id = self.asked(bound_options(str(self.pages)))["structuredContent"]["id"]
        entry = [self.entry("decision", decision_id, OPTIONS[1]["label"], "")]
        self.assertEqual(len(self.prepare(entry)["payload"]["items"]), 1)
        self.released(entry, self.signed(entry, self.pin()), lambda: self.choice(decision_id) == OPTIONS[1]["label"])
        self.assertEqual(operator_rows(read_register(self.council / REGISTER)), [])

    def test_an_expired_decision_adds_no_row(self):
        decision_id = self.asked(bound_options(str(self.pages)))["structuredContent"]["id"]
        entry = [self.entry("decision", decision_id, OPTIONS[0]["label"], "")]
        proof = self.signed(entry, self.pin())
        self.httpd.hub.decisions.change(decision_id, {"expires": time.time() - 1})
        status, _, body = self.approve(entry, proof)
        self.assertEqual(status, 409, body)
        item = handover.handover_item(f"decision:{decision_id}", handover.row_spec({**BOUND, "dir": str(self.pages)}))
        self.assertTrue(self.httpd.hub.hand_over(item, proof).startswith("refused"))
        self.assertEqual(operator_rows(read_register(self.council / REGISTER)), [])

    def picked(self) -> str:
        decision_id = self.asked(bound_options(str(self.pages)))["structuredContent"]["id"]
        entry = [self.entry("decision", decision_id, OPTIONS[0]["label"], "")]
        self.released(entry, self.signed(entry, self.pin()), lambda: any(job.get("source") == f"decision:{decision_id}" for job in self.httpd.hub.jobs.listed()))
        return decision_id

    def runs(self) -> list[tuple[str, str]]:
        return [(job["id"], job["status"]) for job in self.httpd.hub.jobs.listed() if job["task"] == "operator/bound-x"]

    def test_a_decision_retry_signed_by_an_unpinned_key_leaves_the_register_and_the_queue_unchanged(self):
        decision_id = self.picked()
        self.ended("operator/bound-x", 1, "refused")
        row, runs = read_register(self.council / REGISTER)["operator/bound-x"], self.runs()
        status, _, body = self.post_json(handover.RETRY_SIGN_ROUTE, {"card": f"decision:{decision_id}"}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        forged = key(-8, "stranger").proof(json.loads(body)["payload"], self.origin)
        status, _, body = self.post_json(handover.RETRY_ROUTE, {"card": f"decision:{decision_id}", "proof": forged}, self.guard(self.host))
        self.assertNotEqual(status, 200, body)
        self.assertEqual((read_register(self.council / REGISTER)["operator/bound-x"], self.runs()), (row, runs))

    def test_a_later_run_of_the_slug_that_no_handover_queued_shows_the_rows_own_card(self):
        decision_id = self.picked()
        self.ended("operator/bound-x", 1, "refused")
        added = self.real(OPERATOR_SCRIPT, ["add", "bound-x", "--dir", str(self.pages), "--command", "git status", "--reason", "r", "--check", "manual", "--kind", handover.ROW_KIND, "--session", "Skills"])
        self.assertEqual(added["code"], 0, added["stderr"])
        self.httpd.hub.jobs.add({"task": "operator/bound-x", "command": "git status", "directory": str(self.pages), "sha256": "", "status": "queued", "proof": None, "head": "",
                                 "code": None, "output": "", "created_ts": time.time() + 1, "started": None, "finished": None, "dismissed": False})
        cards = self.match_cards()
        self.assertNotIn(f"decision:{decision_id}", cards)
        self.assertEqual((cards["operator:operator/bound-x"]["kind"], cards["operator:operator/bound-x"].get("progress")), ("command", None))

    def asked_again(self) -> tuple[dict, str]:
        """Returns:
            (the card of a row whose approval ran out in the runner, the id
            of the choice its agent then asked again for the same row).
        """
        self.picked()
        self.httpd.hub.jobs.transition(self.job_of("operator/bound-x")["id"], "queued", {"status": "refused", "output": "refused: the signature has expired", "finished": time.time()})
        files_read(self)
        card = next(card for card in self.match_cards().values() if card["ref"] == "operator/bound-x")
        self.assertEqual((card["blocked"], self.waiting()), ("", 1))
        return card, self.asked(bound_options(str(self.pages)))["structuredContent"]["id"]

    def test_a_choice_asked_again_takes_the_card_of_its_lapsed_row_out_of_the_deck_while_it_waits(self):
        card, again = self.asked_again()
        cards = self.match_cards()
        self.assertEqual((card["id"] in cards, f"decision:{again}" in cards, self.waiting()), (False, True, 1))
        self.httpd.hub.decisions.change(again, {"expires": time.time() - 1})
        self.assertIn(card["id"], self.listed_ids())

    def listed_ids(self) -> set[str]:
        return {card["id"] for card in self.httpd.hub.match_cards()["cards"]}

    def waiting(self) -> int:
        """Returns:
            How many cards the badge counts that wait on the operator.
        """
        hub = self.httpd.hub
        return hub.match_open(hub.inbox(time.time(), read_register(self.council / REGISTER), mock.Mock()))[0]

    def test_a_snoozed_choice_gives_the_row_its_own_card_back(self):
        card, again = self.asked_again()
        self.httpd.hub.marks.put(f"decision:{again}", {"until": time.time() + 60, "pinned": False})
        self.assertIn(card["id"], self.listed_ids())
        self.assertEqual(self.waiting(), 1)

    def test_a_release_of_a_choice_and_the_card_of_the_row_it_starts_is_refused_and_names_the_row(self):
        card, again = self.asked_again()
        own = {**self.entry("operator", card["ref"], "", card["sha256"]), "payload": card["hash"]}
        status, _, body = self.post_json("/api/sign", {"items": [self.entry("decision", again, OPTIONS[0]["label"], ""), own]}, self.guard(self.host))
        self.assertEqual(status, 400, body)
        self.assertIn(b"operator/bound-x", body)

    def test_a_rule_never_decides_a_decision_that_binds_a_row(self):
        self.signed_rule(self.pin(), {"kind": "decision", "tool": "", "pattern": "*", "scope": "*", "expires": time.time() + 3600})
        with mock.patch.object(batches, "UNDO", 0.05):
            plain = self.tool("decision_request", {"question": "Plain?", "options": OPTIONS, "agent": "Skills", "recommended": OPTIONS[0]["label"]})["structuredContent"]["id"]
            self.settle(lambda: self.choice(plain) == OPTIONS[0]["label"])
            bound = self.tool("decision_request", {"question": "Run it?", "options": bound_options(str(self.pages)), "agent": "Skills", "recommended": OPTIONS[0]["label"]})["structuredContent"]["id"]
            self.drained()
        self.assertEqual((self.httpd.hub.decisions.get(bound)["status"], self.choice(bound)), ("pending", None))
        self.assertEqual(operator_rows(read_register(self.council / REGISTER)), [])


if __name__ == "__main__":
    unittest.main()
