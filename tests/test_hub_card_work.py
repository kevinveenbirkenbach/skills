"""Requirement 387 in the hub: /api/match says whether a card's own work runs."""

from __future__ import annotations

import json
import time
import unittest

from _handover_case import HandoverCase
from hub_case import HubCase
from kvb_orchestrator import cardwork, prdiffs

HEAD = "1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d"
MERGE = "gh pr merge 44 --repo a/b"
OWN, OTHER = "operator/own", "operator/other"
CARDS = (f"operator:{OWN}", f"operator:{OTHER}")
GUARD = {"X-Kvb-Orchestrator": "1"}


def row(command: str, workdir: str) -> dict:
    return {"title": command, "workdir": workdir, "description": "because", "check": "done", "roles": {"Skills": "A", "Operator": "R"}}


class CardWorkCase(HubCase):
    def setUp(self):
        super().setUp()
        root = self.write_tree()
        self.write_council({"rasci.json": {OWN: row(MERGE, str(root / "worktrees/github.com/me/demo/feature")), OTHER: row("make test", str(root / "worktrees/github.com/me/demo/feature-done"))}})
        self.feed = self.kept / "github"
        self.feed.mkdir()

    def running(self) -> dict[str, bool]:
        status, _, body = self.get("/api/match")
        self.assertEqual(status, 200, body)
        return {card["id"]: card["running"] for card in json.loads(body)["cards"]}

    def queued(self, task: str, status: str) -> None:
        self.write_council({"queue.json": {"seq": 1, "entries": [{"id": "test-1", "kind": "test", "task": task, "name": "Skills", "status": status, "enqueued": time.time()}]}})

    def checked(self, checks: dict[str, bool], age: float) -> None:
        """Args:
            checks: whether a check run is open, by check key.
            age: how many seconds ago the host asked.
        """
        (self.feed / prdiffs.DIFFS_FILE).write_text(json.dumps({"version": prdiffs.VERSION, "t": 1, "heads": {"a/b#44": {"base": "main", "sha": HEAD}}, "diffs": {}, "errors": {}}), encoding="utf-8")
        (self.feed / cardwork.CHECKS_FILE).write_text(json.dumps({"version": cardwork.VERSION, "t": 1, "checks": {key: {"open": found, "t": time.time() - age, "error": ""} for key, found in checks.items()}}), encoding="utf-8")


class TestCardWork(CardWorkCase):
    def test_an_active_queue_job_under_the_cards_task_runs_that_card_alone(self):
        self.queued(OWN, "active")
        self.assertEqual(self.running(), {CARDS[0]: True, CARDS[1]: False})

    def test_a_waiting_queue_job_and_a_job_of_the_same_agent_under_another_task_run_no_card(self):
        for task, status in ((OWN, "waiting"), ("skills/other-work", "active")):
            with self.subTest(task=task, status=status):
                self.queued(task, status)
                self.assertEqual(self.running(), dict.fromkeys(CARDS, False))

    def test_an_open_check_of_the_pull_request_head_or_of_the_branch_runs_the_card(self):
        cases = {f"a/b@{HEAD}": {CARDS[0]: True, CARDS[1]: False}, "me/demo@heads/feature": {CARDS[0]: True, CARDS[1]: False}, "me/demo@heads/feature/done": {CARDS[0]: False, CARDS[1]: True}, "me/demo@heads/main": dict.fromkeys(CARDS, False)}
        for key, expected in cases.items():
            with self.subTest(key=key):
                self.checked({key: True}, 0)
                self.assertEqual(self.running(), expected)

    def test_completed_checks_and_an_answer_the_host_could_not_renew_run_no_card(self):
        self.checked({f"a/b@{HEAD}": False}, 0)
        self.assertEqual(self.running(), dict.fromkeys(CARDS, False))
        self.checked({f"a/b@{HEAD}": True}, cardwork.CHECK_STALE)
        self.assertEqual(self.running(), dict.fromkeys(CARDS, False))

    def test_without_a_word_from_github_the_queue_still_decides_and_no_card_turns_into_an_error(self):
        self.queued(OTHER, "active")
        for stored in ("", "{", json.dumps({"version": 0}), json.dumps({"version": cardwork.VERSION, "checks": {f"a/b@{HEAD}": {"open": "yes"}}})):
            with self.subTest(stored=stored):
                (self.feed / cardwork.CHECKS_FILE).write_text(stored, encoding="utf-8")
                self.assertEqual(self.running(), {CARDS[0]: False, CARDS[1]: True})

    def test_the_host_client_alone_reads_the_branches_whose_checks_the_cards_need(self):
        status, _, body = self.call("GET", "/api/github/heads", None, {"Host": self.host, **GUARD})
        self.assertEqual(status, 200, body)
        self.assertCountEqual(json.loads(body)["heads"], [{"repo": "me/demo", "branch": "feature"}, {"repo": "me/demo", "branch": "feature/done"}])
        self.assertEqual(self.call("GET", "/api/github/heads", None, {"Host": self.host})[0], 403)


class TestHandedRow(HandoverCase):
    def test_a_handed_row_runs_its_card_from_the_runners_start_to_its_end(self):
        review_id = self.requested({"slug": "commit-x", "command": "true --review {review}", "dir": str(self.pages), "reason": "commit x"})["structuredContent"]["id"]
        self.hand_over([self.entry("review", review_id, "", "")], self.pin())
        card_id = f"review:{review_id}"
        self.assertIs(self.match_card(card_id)["running"], False)
        job = next(job for job in self.runner_jobs() if job["task"] == "operator/commit-x")
        self.httpd.hub.claim(job["id"], b'{"shown": true}')
        self.assertIs(self.match_card(card_id)["running"], True)
        self.httpd.hub.jobs.change(job["id"], {"needs_you": {"kind": "confirm", "prompt": "Go?", "code": None, "url": None, "enter": False, "until": None}})
        self.assertEqual((self.match_card(card_id)["blocked_kind"], self.match_card(card_id)["running"]), ("needs_you", True))
        self.httpd.hub.report(job["id"], json.dumps({"output": "no", "code": 1, "refused": False, "checked": True}).encode())
        self.assertEqual((self.match_card(card_id)["blocked_kind"], self.match_card(card_id)["running"]), ("failed", False))


if __name__ == "__main__":
    unittest.main()
