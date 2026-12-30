"""Requirement 420: a declined row leaves the list and calls its agent once."""

from __future__ import annotations

import datetime
import json
import subprocess
import threading
import time
import unittest.mock
from pathlib import Path

import test_hub_match_silent_drop as silent
from _handover_case import COMMAND, HandoverCase, spec
from kvb_orchestrator import batches, handover
from kvb_orchestrator.declining import Declining, declined_words
from kvb_orchestrator.denying import Denying, denial_text, denied_what
from kvb_orchestrator.records import digest
from kvb_orchestrator.skill_scripts import OPERATOR_SCRIPT, RADIO

PROBE = Path(__file__).resolve().parent / "probes" / "expired_decline.js"
TASK = "operator/commit-x"


def expired_review(review_id: str, tree: str, expires: int) -> dict:
    return {"id": review_id, "tree": tree, "status": "approved", "proof": {"payload": {"expires": expires}}}


class TestDeclinedWords(unittest.TestCase):
    def test_the_call_names_the_slug_every_review_with_its_tree_the_first_lapse_in_utc_and_the_feedback(self):
        first, second = expired_review("a" * 16, "1" * 40, 1_800_000_000), expired_review("b" * 16, "2" * 40, 1_800_000_600)
        self.assertEqual(declined_words(TASK, [first], "rebase first"), f"declined: commit-x (review {'a' * 16}, tree {'1' * 40}), approval expired 2027-01-15T08:00:00+00:00; feedback: rebase first")
        self.assertEqual(declined_words(TASK, [second, first], ""), f"declined: commit-x (review {'b' * 16}, tree {'2' * 40}, review {'a' * 16}, tree {'1' * 40}), approval expired 2027-01-15T08:00:00+00:00; feedback: -")


class TestDeclinePage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", str(PROBE), silent.extracted()], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-4000:])
        cls.data = json.loads(done.stdout)

    def test_a_reject_opens_the_feedback_sheet_and_keeps_the_card_until_the_release(self):
        self.assertEqual(self.data["sheet"], {"titles": ["Decline"], "decided": False, "toasts": []})

    def test_the_release_calls_the_agent_with_the_feedback_and_with_none(self):
        shared = {"kind": "operator", "id": TASK, "verb": "reject", "label": "", "sha256": "c" * 64, "channel": "call", "to": "Skills"}
        self.assertEqual(self.data["entries"], [{**shared, "reason": "rebase first"}, {**shared, "reason": ""}])

    def test_the_release_card_lists_it_as_decline_expired_and_can_carry_it(self):
        self.assertEqual((self.data["word"], self.data["unreleasable"], self.data["rest"]), ("Decline (expired)", "", [TASK]))

    def test_a_choice_that_handed_the_row_over_is_declined_too_and_not_answered(self):
        self.assertEqual(self.data["choice"], {"titles": ["Decline"], "verb": "reject"})

    def test_negative_control_a_running_row_still_takes_no_reject(self):
        self.assertEqual(self.data["running"], {"titles": [], "toasts": ["Reject: not possible now"], "word": "Reject"})


class TestExpiredDecline(HandoverCase):
    def setUp(self):
        super().setUp()
        self.claim("s1", "Skills session")
        self.radioed: list[list[str]] = []
        run = self.scripts.run

        def recorded(script: str, args: list[str]) -> dict:
            if script != RADIO:
                return run(script, args)
            self.radioed.append(args)
            return {"command": "radio.py", "code": 0, "stdout": "", "stderr": ""}

        self.scripts.run = recorded

    def lapsed(self) -> tuple[str, int, object]:
        """Returns:
            (review id, the second its approval expired, the signer) of a
            row the runner still holds queued, its agent told of the approval
            and radioed empty again.
        """
        review_id = self.requested(spec(str(self.pages)))["structuredContent"]["id"]
        signer = self.pin()
        self.hand_over([self.entry("review", review_id, "", "")], signer)
        self.settle(lambda: self.radioed != [])
        self.radioed.clear()
        return review_id, self.lapse(review_id), signer

    def decline(self, review_id: str, reason: str) -> list[dict]:
        card = self.match_card(f"review:{review_id}")
        self.assertEqual((card["blocked_kind"], card["ref"]), (handover.APPROVAL_EXPIRED, TASK))
        return [{**self.entry("operator", TASK, "", digest(COMMAND.replace(handover.MARK, review_id))), "verb": "reject", "channel": "call", "reason": reason, "to": card["to"]}]

    def told(self) -> list[str]:
        return [args[-1].split("] ", 1)[1] for args in self.radioed]

    def listed(self) -> str:
        done = self.scripts.run(OPERATOR_SCRIPT, ["list"])
        self.assertEqual(done["code"], 0, done)
        return done["stdout"]

    def released(self, reason: str) -> tuple[str, int]:
        """Args:
            reason: the operator's feedback, empty for none.

        Returns:
            (review id, the second its approval expired) of a lapsed row
            the operator declined, once the release settled it.
        """
        review_id, expired, signer = self.lapsed()
        self.assertIn("commit-x", self.listed())
        entry = self.decline(review_id, reason)
        with unittest.mock.patch.object(batches, "UNDO", 0.05):
            status, _, body = self.approve(entry, self.signed(entry, signer))
            self.assertEqual(status, 202, body)
            self.drained()
        return review_id, expired

    def expected(self, review_id: str, expired: int, feedback: str) -> str:
        since = datetime.datetime.fromtimestamp(expired, datetime.UTC).isoformat(timespec="seconds")
        return f"declined: commit-x (review {review_id}, tree {self.httpd.hub.reviews.get(review_id)['tree']}), approval expired {since}; feedback: {feedback}"

    def test_the_badge_counts_the_card_only_once_its_approval_lapsed_and_until_it_is_declined(self):
        lapse, before = self.lapse, []
        with unittest.mock.patch.object(self, "lapse", lambda review_id: (before.append(self.httpd.hub.match_open([])), lapse(review_id))[1]):
            review_id, _, signer = self.lapsed()
        self.assertEqual((before, self.httpd.hub.match_open([])), ([(0, 0)], (1, 0)))
        entry = self.decline(review_id, "")
        with unittest.mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve(entry, self.signed(entry, signer))[0], 202)
            self.drained()
        self.assertEqual(self.httpd.hub.match_open([]), (0, 0))

    def test_the_release_calls_the_agent_once_with_the_feedback_and_takes_the_row_off_the_list(self):
        review_id, expired = self.released("rebase first")
        self.assertEqual(self.told(), [self.expected(review_id, expired, "rebase first")])
        self.assertEqual(self.radioed[0][:4], ["send", "call", "--to", "Skills session"])
        self.assertNotIn("commit-x", self.listed())
        self.assertEqual(self.match_cards(), {})
        self.assertEqual([job["status"] for job in self.httpd.hub.jobs.listed() if job["task"] == TASK], ["refused"])
        self.assertEqual(self.runner_jobs(), [])

    def test_without_feedback_the_call_still_goes_out_with_a_dash(self):
        review_id, expired = self.released("")
        self.assertEqual(self.told(), [self.expected(review_id, expired, "-")])

    def test_negative_control_the_plain_denial_words_do_not_carry_the_expired_approval(self):
        def plain(hub: object, item: dict, who: str, record: dict, late: str) -> str:
            return denial_text(denied_what(item["kind"], record, late), hub.addressee(who)[0], item["note"]["reason"])

        with unittest.mock.patch.object(Declining, "told_words", plain):
            self.released("rebase first")
        self.assertEqual([text.startswith("declined: commit-x") for text in self.told()], [False])

    def test_nothing_but_the_operator_takes_the_card_away(self):
        review_id, _, _ = self.lapsed()
        [job] = [job for job in self.httpd.hub.jobs.listed() if job["task"] == TASK]
        kinds = [self.match_card(f"review:{review_id}")["blocked_kind"] for _ in range(3)]
        self.httpd.hub.jobs.transition(job["id"], "queued", {"status": "refused", "output": "refused: the signature has expired", "finished": time.time()})
        kinds += [self.match_card(f"review:{review_id}")["blocked_kind"] for _ in range(3)]
        self.assertEqual(kinds, [handover.APPROVAL_EXPIRED] * 6)
        self.assertIn("commit-x", self.listed())
        self.assertEqual(self.radioed, [])

    def late_decline(self) -> tuple[list[dict], dict, dict]:
        """Returns:
            A signed entry that declines a lapsed review, its proof and the
            job of its row.
        """
        review_id, _, signer = self.lapsed()
        entry = self.decline(review_id, "too late")
        [job] = [job for job in self.httpd.hub.jobs.listed() if job["task"] == TASK]
        return entry, self.signed(entry, signer), job

    def test_a_row_the_runner_took_meanwhile_is_not_declined(self):
        entry, proof, job = self.late_decline()
        self.httpd.hub.jobs.transition(job["id"], "queued", {"status": "running", "started": time.time()})
        self.assertEqual(self.approve(entry, proof)[0], 409)
        self.assertEqual((self.radioed, "commit-x" in self.listed()), ([], True))

    def test_a_run_that_starts_between_the_release_and_its_settling_keeps_the_row_and_calls_nobody(self):
        entry, proof, job = self.late_decline()
        outcomes: list[str] = []
        deny, taken = Denying.deny, threading.Event()

        def settled(hub: object, item: dict, proof: dict | None) -> str:
            taken.wait(10)
            outcomes.append(deny(hub, item, proof))
            return outcomes[-1]

        with unittest.mock.patch.object(batches, "UNDO", 0.05), unittest.mock.patch.object(Denying, "deny", settled):
            self.assertEqual(self.approve(entry, proof)[0], 202)
            self.httpd.hub.jobs.transition(job["id"], "queued", {"status": "running", "started": time.time()})
            taken.set()
            self.settle(lambda: outcomes != [])
        self.assertEqual((outcomes, self.radioed, "commit-x" in self.listed()), (["already running"], [], True))

    def test_a_queued_row_with_a_live_approval_is_still_not_declined(self):
        review_id = self.requested(spec(str(self.pages)))["structuredContent"]["id"]
        self.hand_over([self.entry("review", review_id, "", "")], self.pin())
        entry = {**self.entry("operator", TASK, "", digest(COMMAND.replace(handover.MARK, review_id))), "verb": "reject", "channel": "call", "reason": "no", "to": "Skills"}
        self.assertEqual(self.post_json("/api/sign", {"items": [entry]}, self.guard(self.host))[0], 409)


if __name__ == "__main__":
    unittest.main()
