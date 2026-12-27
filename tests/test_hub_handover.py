from __future__ import annotations

import json
import re
import subprocess
import time
import unittest
from unittest import mock

from hub_case import HubCase
from hub_support import HUB, REPO_ROOT, signing
from kvb_orchestrator import approving, batches, handing, handover
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.records import digest
from kvb_orchestrator.register import REGISTER, holders, operator_rows, read_register
from kvb_orchestrator.skill_scripts import Scripts

REVIEW = "0123456789abcdef"
COMMAND = "python3 approval.py commit --port 8737 --review {review} --gate pass"


MATCH = HUB / "templates" / "page-match.js"
STAMP_PROBE = r"""
const vm = require("vm");
const sandbox = {card: JSON.parse(process.argv[2])};
vm.runInNewContext(process.argv[1], sandbox);
console.log(JSON.stringify(vm.runInNewContext("[greyStamp(card), showState(card)]", sandbox)));
"""
PAYLOAD_PROBE = r"""
const SignItems = require(process.argv[1]);
console.log(JSON.stringify(JSON.parse(process.argv[2]).map(([shown, entry]) => SignItems.bound(shown, {verb: "approve", ...entry}))));
"""


def spec(directory: str = "/repo") -> dict:
    return {"slug": "commit-x", "command": COMMAND, "dir": directory, "reason": "commit x after the approval"}


def page_stamps(source: str) -> list:
    """Args:
        source: the text of page-match.js, real or mutated.

    Returns:
        [stamp, Show state] the Match page gives a card whose row the lapse of REVIEW greys.
    """
    parts = [re.search(r"^  function greyStamp\(.*?^  }$", source, re.MULTILINE | re.DOTALL).group(0)]
    parts += [re.search(rf"^  const {name} = .*;$", source, re.MULTILINE).group(0).replace("const ", "var ", 1) for name in ("MATCH_STAMPS", "SHOW_STATES", "showState")]
    card = {"blocked": handover.lapsed_words([REVIEW]), "blocked_kind": handover.lapsed_kind("queued", [REVIEW])}
    done = subprocess.run(["node", "-e", STAMP_PROBE, "\n".join(parts), json.dumps(card)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestHandoverSpec(unittest.TestCase):
    def test_a_spec_keeps_its_texts_and_takes_the_manual_check_unless_given(self):
        self.assertEqual(handover.row_spec(spec()), {**spec(), "check": handover.CHECK})
        self.assertEqual(handover.row_spec({**spec(), "check": "pushed:origin"})["check"], "pushed:origin")

    def test_anything_but_an_object_of_texts_is_refused(self):
        for raw in (None, [], {"slug": "x"}, {**spec(), "extra": "1"}, {**spec(), "command": " "}, {**spec(), "slug": 1}, {**spec(), "check": 2}):
            with self.subTest(raw=raw), self.assertRaises(ToolError):
                handover.row_spec(raw)

    def test_the_review_id_fills_the_mark_and_only_the_check_runs_dry(self):
        added = handover.add_args(handover.row_spec(spec()), f"review:{REVIEW}", "Skills", "", False)
        pinned = handover.add_args(handover.row_spec(spec()), f"review:{REVIEW}", "Skills", "sess-1", False)
        checked = handover.add_args(handover.row_spec(spec()), f"review:{handover.PLACEHOLDER}", "", "sess-1", True)
        self.assertEqual(added[added.index("--command") + 1], COMMAND.replace(handover.MARK, REVIEW))
        self.assertEqual(added[added.index("--handover") + 1], f"review:{REVIEW}")
        self.assertEqual((added[-2:], "--dry-run" in added), (["--session", "Skills"], False))
        self.assertEqual(pinned[-4:], ["--session", "Skills", "--sid", "sess-1"])
        self.assertEqual((checked[-1], "--session" in checked, "--sid" in checked), ("--dry-run", False, False))

    def test_the_handover_item_signs_the_row_its_review_names_for_the_review_lifetime(self):
        item = handover.handover_item(f"review:{REVIEW}", handover.row_spec(spec()))
        row = signing.operator_item("operator/commit-x", COMMAND.replace(handover.MARK, REVIEW), "/repo")
        tree = signing.review_item(REVIEW, "/repo/.git", "/repo", "main", "a" * 40, "")
        self.assertEqual((item["id"], item["signed"], item["handover"]), ("operator/commit-x", row, f"review:{REVIEW}"))
        self.assertEqual(signing.lifetime([tree, item["signed"]]), signing.REVIEW_LIFETIME)

    def test_only_a_command_the_operator_approves_signs_that_its_card_showed_no_payload(self):
        row = {"id": "operator/commit-x", "verb": "approve", "signed": signing.operator_item("operator/commit-x", "make x", "/repo")}
        none, some = signing.match_item("operator:operator/commit-x", ""), signing.match_item("operator:operator/commit-x", "ab" * 32)
        tree = {**row, "id": REVIEW, "signed": signing.review_item(REVIEW, "/repo/.git", "/repo", "main", "a" * 40, "")}
        self.assertEqual([handover.signed_parts(item) for item in (row, {**row, "bound": [some]}, {**row, "bound": []}, {**row, "verb": "reject"}, tree, {**row, "signed": None})],
                         [[row["signed"], none], [row["signed"], some], [row["signed"], none], [row["signed"]], [tree["signed"]], []])

    def test_the_page_signs_the_payload_an_operator_row_showed_or_none(self):
        shown = {"kind": "operator", "id": "operator/x", "check": ""}
        cases = [[shown, {"payload": "ab" * 32}], [shown, {}], [{**shown, "check": "decision"}, {}]]
        done = subprocess.run(["node", "-e", PAYLOAD_PROBE, str(HUB / "templates" / "signitems.js"), json.dumps(cases)], capture_output=True, text=True, timeout=60, check=True)
        self.assertEqual(json.loads(done.stdout), [[signing.match_item("operator:operator/x", "ab" * 32)], [signing.match_item("operator:operator/x", "")], []])

    def test_only_a_queued_row_of_approved_reviews_reads_as_handed(self):
        row = {"command": COMMAND.replace(handover.MARK, REVIEW)}
        kinds = [handover.handed_kind(row, "queued", {REVIEW}), handover.handed_kind(row, "running", {REVIEW}), handover.handed_kind(row, "failed", {REVIEW}), handover.handed_kind(row, "queued", set()), handover.handed_kind({"command": "git commit"}, "queued", {REVIEW})]
        self.assertEqual(kinds, [handover.HANDED, "running", "failed", "queued", "queued"])

    def test_a_lapsed_approval_greys_only_a_free_queued_or_handed_row_and_the_page_stamps_it_expired(self):
        shown = ("", "queued", handover.HANDED, "running", "failed", "waiting", "missed", "terminal", "needs_you")
        self.assertEqual([handover.lapsed_kind(kind, [REVIEW]) for kind in shown], [handover.APPROVAL_EXPIRED] * 3 + list(shown[3:]))
        self.assertEqual([handover.lapsed_kind(kind, []) for kind in shown], list(shown))
        self.assertEqual(page_stamps(MATCH.read_text(encoding="utf-8")), [handover.APPROVAL_EXPIRED, "expired"])

    def test_negative_control_a_page_without_the_approval_expired_stamp_greys_a_plain_block(self):
        self.assertEqual(page_stamps(MATCH.read_text(encoding="utf-8").replace('approval_expired: "APPROVAL EXPIRED", ', "", 1)), ["blocked", "greyed"])

    def replaced(self, agent: str, running: set[str], until: float, dropped: bool) -> tuple[set[str], set[str]]:
        """Args:
            agent: who asks for the waiting review and decision.
            running: the rows with a queued or running job.
            until: when the snoozed decision is back, 0.0 for one not snoozed.
            dropped: whether the operator dropped both cards.

        Returns:
            The replaced_rows() of a register whose row operator/commit-x
            Skills added, once for a waiting review and once for a waiting
            decision that hand it over.
        """
        row = {"row": handover.row_spec(spec())}
        decision = {"agent": agent, "options": [{"label": "No"}, {"label": "Yes", **row}]}
        inbox = [] if dropped else [{"kind": "decision", "id": "d", "until": until}]
        found = []
        for reviews, items in (([{"id": REVIEW, "agent": agent, **row}], []), ([], inbox)):
            hub = handing.Handing()
            hub.reviews, hub.decisions = mock.Mock(), mock.Mock()
            hub.reviews.pending.return_value, hub.decisions.get.return_value = reviews, decision
            hub.hidden_refs, hub.open_jobs, hub.review_hidden = mock.Mock(), mock.Mock(return_value=running), mock.Mock(return_value=dropped)
            found.append(hub.replaced_rows({"operator/commit-x": {"roles": {"Skills": "A"}}}, items))
        return found[0], found[1]

    def test_a_waiting_card_replaces_only_the_free_row_of_its_own_agent(self):
        row = {"operator/commit-x"}
        self.assertEqual(self.replaced("Skills", set(), 0.0, False), (row, row))
        self.assertEqual(self.replaced("Skills session", set(), 0.0, False), (row, row))
        self.assertEqual(self.replaced("Cosmos", set(), 0.0, False), (set(), set()))
        self.assertEqual(self.replaced("", set(), 0.0, False), (set(), set()))
        self.assertEqual(self.replaced("Skills", row, 0.0, False), (set(), set()))

    def test_a_choice_the_operator_dropped_or_snoozed_gives_the_row_its_own_card_back(self):
        self.assertEqual(self.replaced("Skills", set(), 0.0, True), (set(), set()))
        self.assertEqual(self.replaced("Skills", set(), 1.0, False)[1], set())

    def settled_order(self) -> list[str]:
        """Returns:
            The ids Approving.apply() settles a batch of a slow decision, an
            unbound operator row, a review's handed row and that review in.
        """
        order: list[str] = []

        def settle_item(item: dict, proof: object) -> str:
            order.append(item["id"])
            return "ok"

        settled = mock.Mock(log=mock.Mock(), settle_item=settle_item)
        items = [{"kind": "decision", "id": "d"}, {"kind": "operator", "id": "operator/other"}, {"kind": "operator", "id": "operator/commit-x", "handover": f"review:{REVIEW}"}, {"kind": "review", "id": REVIEW}]
        approving.Approving.apply(settled, {"items": [{**item, "verb": "approve", "label": "", "title": item["id"], "signed": None} for item in items], "proof": None, "source": "page"})
        return order

    def test_a_batch_queues_the_row_a_review_hands_over_right_after_that_review_before_any_slow_decision(self):
        self.assertEqual(self.settled_order(), [REVIEW, "operator/commit-x", "d", "operator/other"])

    def test_negative_control_operator_rows_last_queue_the_handed_row_behind_the_decisions(self):
        with mock.patch.object(approving, "settle_rank", lambda item: item["kind"] == "operator"):
            order = self.settled_order()
        self.assertLess(order.index("d"), order.index("operator/commit-x"))

    def test_only_the_exact_row_a_re_approved_review_hands_over_folds_into_that_handover(self):
        handed = [handover.handover_item(f"review:{REVIEW}", handover.row_spec(spec()))]
        row = {"kind": "operator", "id": "operator/commit-x", "verb": "approve", "label": "", "signed": handed[0]["signed"]}
        moved = {**row, "signed": signing.operator_item("operator/commit-x", "git push", "/repo")}
        self.assertEqual([handing.rehanded(entry, handed) for entry in (row, moved, {**row, "bound": [{}]}, {**row, "label": "y"})], [True, False, False, False])


class TestHandover(HubCase):
    def setUp(self):
        super().setUp()
        home = self.state / "home"
        home.mkdir()
        self.scripts.run = Scripts(REPO_ROOT / "skills", self.council, home).run

    def requested(self, row: dict, **extra: str) -> dict:
        return self.tool("review_request", {**self.arguments("feat: handed", "", self.page("handed.html", "<!doctype html><title>p</title>")), "agent": "Skills", "row": row, **extra})

    def test_the_approved_row_stores_the_session_id_the_card_sent_and_not_the_agent_name(self):
        refused = self.requested(spec(str(self.pages)), agent_session="sess 1")
        self.assertTrue(refused["isError"], refused)
        review_id = self.requested(spec(str(self.pages)), agent_session="sess-1")["structuredContent"]["id"]
        entry = [self.entry("review", review_id, "", "")]
        self.prepare(entry)
        self.hand_over(entry, self.pin())
        added = read_register(self.council / REGISTER)["operator/commit-x"]
        self.assertEqual((added["sessions"], holders(added, "A")), ({"Skills": "sess-1"}, "Skills"))

    def test_a_row_operator_py_refuses_fails_the_request(self):
        result = self.requested(spec("relative/dir"))
        self.assertTrue(result["isError"], result)
        self.assertIn("the row is refused", json.dumps(result))
        self.assertEqual(self.httpd.hub.reviews.pending(), [])

    def test_the_approval_signs_review_and_row_at_once_and_hands_the_row_to_the_runner(self):
        result = self.requested(spec(str(self.pages)))
        self.assertFalse(result["isError"], result)
        review_id = result["structuredContent"]["id"]
        command = COMMAND.replace(handover.MARK, review_id)
        entry = [self.entry("review", review_id, "", "")]
        prepared = self.prepare(entry)
        row = signing.operator_item("operator/commit-x", command, str(self.pages))
        self.assertLessEqual({signing.item_hash(row), signing.item_hash(signing.match_item("operator:operator/commit-x", ""))}, set(prepared["payload"]["items"]))
        self.assertEqual(len(prepared["payload"]["items"]), 3)
        self.hand_over(entry, self.pin())
        self.assertEqual(self.status(review_id), "approved")
        tasks = read_register(self.council / REGISTER)
        rows = {row["task"]: row for row in operator_rows(tasks)}
        added = rows["operator/commit-x"]
        self.assertEqual((added["command"], added["directory"], added["why"]), (command, str(self.pages), "commit x after the approval"))
        self.assertEqual(holders(tasks["operator/commit-x"], "A"), "Skills")
        cards = self.match_cards()
        self.assertNotIn("operator:operator/commit-x", cards)
        self.assertEqual((cards[f"review:{review_id}"]["blocked_kind"], cards[f"review:{review_id}"]["kind"], cards[f"review:{review_id}"]["ref"]), (handover.HANDED, "commit", "operator/commit-x"))
        self.assertEqual(cards[f"review:{review_id}"]["awaits"], [])

    def hand_over(self, entry: list[dict], signer: object) -> None:
        """Args:
            entry: the review entry the operator approves.
            signer: the pinned passkey that signs it.

        Returns:
            Nothing, once the approval was accepted, the runner holds the row
            operator/commit-x and the review's Match card shows it handed.
        """
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve(entry, self.signed(entry, signer))[0], 202)
            self.settle(lambda: any(job["task"] == "operator/commit-x" for job in self.runner_jobs()))
            self.settle(lambda: any(card.get("blocked_kind") == handover.HANDED for card in self.match_cards().values()))

    def match_cards(self) -> dict:
        return {card["id"]: card for card in json.loads(self.get("/api/match")[2])["cards"]}

    def match_card(self, card_id: str) -> dict:
        return self.match_cards()[card_id]

    def test_an_expired_review_approval_stamps_its_row_approval_expired_until_the_review_is_approved_again(self):
        review_id = self.requested(spec(str(self.pages)))["structuredContent"]["id"]
        entry = [self.entry("review", review_id, "", "")]
        signer = self.pin()
        self.hand_over(entry, signer)
        card_id = f"review:{review_id}"
        self.assertEqual((self.match_card(card_id)["blocked_kind"], self.match_card(card_id)["blocked"].startswith("Approval expired")), (handover.HANDED, False))
        proof = self.httpd.hub.reviews.get(review_id)["proof"]
        self.httpd.hub.reviews.change(review_id, {"proof": {**proof, "payload": {**proof["payload"], "expires": int(time.time()) - 1}}})
        lapsed = self.match_card(card_id)
        self.assertEqual(lapsed["blocked_kind"], handover.APPROVAL_EXPIRED)
        self.assertEqual(lapsed["blocked"], handover.lapsed_words([review_id]))
        self.assertEqual(lapsed["awaits"], [])
        inbox = {item["id"]: item for item in self.snapshot()["inbox"] if item["kind"] == "operator"}
        self.assertEqual([review["status"] for review in inbox["operator/commit-x"]["reviews"]], ["expired"])
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve(entry, self.signed(entry, signer))[0], 202)
            self.settle(lambda: self.match_cards().get(card_id, {}).get("blocked_kind") not in (None, handover.APPROVAL_EXPIRED))
        self.assertEqual(self.match_card(card_id)["blocked_kind"], handover.HANDED)

    def lapsed_row(self) -> tuple[list[dict], object]:
        """Returns:
            (the Re-approve and run entries of the inbox: the review and its
            row, the signer), once the review's first approval handed the
            row over, the runner refused its job as expired and the review's
            proof has expired.
        """
        review_id = self.requested(spec(str(self.pages)))["structuredContent"]["id"]
        entry = [self.entry("review", review_id, "", "")]
        signer = self.pin()
        self.hand_over(entry, signer)
        [job] = [job for job in self.httpd.hub.jobs.listed() if job["task"] == "operator/commit-x"]
        self.httpd.hub.jobs.transition(job["id"], "queued", {"status": "refused", "output": "refused: the signature has expired", "finished": time.time()})
        proof = self.httpd.hub.reviews.get(review_id)["proof"]
        self.httpd.hub.reviews.change(review_id, {"proof": {**proof, "payload": {**proof["payload"], "expires": int(time.time()) - 1}}})
        return entry + [self.entry("operator", "operator/commit-x", "", digest(COMMAND.replace(handover.MARK, review_id)))], signer

    def test_re_approve_and_run_of_a_lapsed_row_renews_the_review_and_queues_its_row_again(self):
        rerun, signer = self.lapsed_row()
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve(rerun, self.signed(rerun, signer))[0], 202)
            self.settle(lambda: sorted(job["status"] for job in self.httpd.hub.jobs.listed() if job["task"] == "operator/commit-x") == ["queued", "refused"])
            self.drained()
        renewed = self.httpd.hub.reviews.get(rerun[0]["id"])
        self.assertEqual((renewed["status"], renewed["proof"]["payload"]["expires"] > time.time() + signing.LIFETIME), ("approved", True))
        self.assertEqual(self.match_card(f"review:{rerun[0]['id']}")["blocked_kind"], handover.HANDED)

    def test_negative_control_without_the_fold_re_approve_and_run_is_refused_as_a_second_approval_of_the_row(self):
        rerun, _ = self.lapsed_row()
        with mock.patch.object(approving, "rehanded", lambda item, handed: False):
            status = self.post_json("/api/sign", {"items": rerun}, self.guard(self.host))[0]
        self.assertEqual(status, 400)

    def test_a_reject_adds_no_row(self):
        review_id = self.requested(spec(str(self.pages)))["structuredContent"]["id"]
        rejected = [{**self.entry("review", review_id, "", ""), "verb": "reject"}]
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve(rejected, None)[0], 202)
            self.settle(lambda: self.status(review_id) == "rejected")
        self.assertEqual(operator_rows(read_register(self.council / REGISTER)), [])


if __name__ == "__main__":
    unittest.main()
