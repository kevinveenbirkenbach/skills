from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from hub_case import HubCase, approval
from hub_support import APPROVAL, PAGE
from kvb_orchestrator import assisting, ledger, previewing, reviewing
from kvb_orchestrator.errors import ToolError, Unsigned
from kvb_orchestrator.fields import REASON_LIMIT

REASON = "the bundle misses the migration"
WRONG = "0" * 32
HEAD = "a" * 40
SEALED = {"b": "@@ -1 +1 @@\n+secret"}
DIFF = [
    {"path": "a", "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": "@@ -1 +1 @@\n+x", "note": ""},
    {"path": "b", "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": "", "note": "content withheld"},
]
ROUNDS = 4


def slowed(write: Callable[[dict], None], seconds: float) -> Callable[[dict], None]:
    """Args:
        write: a ledger's write.
        seconds: the pause before each write, so racing transitions overlap
            unless the ledger's lock serializes them.
    """

    def slow(items: dict) -> None:
        time.sleep(seconds)
        write(items)

    return slow


class TestWithdrawUnits(unittest.TestCase):
    def test_only_the_token_whose_sha256_the_review_stores_matches(self):
        token = "ab" * reviewing.TOKEN_BYTES
        review = {reviewing.WITHDRAW_DIGEST: reviewing.token_digest(token)}
        self.assertTrue(reviewing.token_matches(review, token))
        for given in ("cd" * reviewing.TOKEN_BYTES, token.upper(), token[:-1], f"{token}0", "", None, 7, ["x"], "\ud800" * 64):
            with self.subTest(given=given):
                self.assertFalse(reviewing.token_matches(review, given))
        self.assertFalse(reviewing.token_matches({}, token))

    def test_the_reason_is_one_visible_line_within_the_reason_limit(self):
        self.assertEqual(reviewing.withdraw_arguments({"reason": "x" * REASON_LIMIT, "token": "t"}, ()), ("x" * REASON_LIMIT, "t"))
        self.assertEqual(reviewing.withdraw_arguments({"reason": REASON}, ()), (REASON, None))
        for arguments in ({}, {"reason": ""}, {"reason": "   "}, {"reason": "two\nlines"}, {"reason": "x" * (REASON_LIMIT + 1)}, {"reason": 5},
                          {"reason": f"look{chr(0x200B)}alike"}, {"reason": REASON, "extra": 1}):
            with self.subTest(arguments=str(arguments)[:40]), self.assertRaises(ToolError):
                reviewing.withdraw_arguments(arguments, ())
        with self.assertRaises(ToolError):
            reviewing.withdraw_arguments({"reason": REASON}, ("id",))

    def test_the_state_lists_a_withdrawal_inside_the_window_only(self):
        rows = [
            {"id": "a" * 16, "status": "withdrawn", "decided": "2026-12-06T18:00:00+00:00", "title": "feat: a", "withdrawn_by": reviewing.BY_TOKEN, "withdrawn_reason": REASON},
            {"id": "b" * 16, "status": "withdrawn", "decided": "2026-12-06T17:00:00+00:00", "title": "feat: b", "withdrawn_by": reviewing.BY_TOKEN, "withdrawn_reason": REASON},
            {"id": "c" * 16, "status": "rejected", "decided": "2026-12-06T18:00:00+00:00", "title": "feat: c"},
        ]
        decided = datetime.datetime(2026, 12, 6, 18, 0, tzinfo=datetime.UTC).timestamp()
        end = decided + 60
        self.assertEqual(reviewing.withdrawn_rows(rows, end - reviewing.WITHDRAWN_SHOWN, end), [{"id": "a" * 16, "by": reviewing.BY_TOKEN, "title": "feat: a", "reason": REASON, "decided": decided}])
        self.assertEqual(reviewing.withdrawn_rows(rows, end - reviewing.WITHDRAWN_SHOWN, decided - 1), [])

    def store_races(self, unlocked: bool) -> list[tuple[int, bool]]:
        """Args:
            unlocked: whether the ledger's lock is taken away.

        Returns:
            Per round, how many of two approvals and two withdrawals racing
            on one pending review changed it, and whether its stored status
            is one of theirs.
        """
        rounds = []
        with tempfile.TemporaryDirectory() as folder:
            reviews = ledger.Reviews(Path(folder))
            reviews.write = slowed(reviews.write, 0.05)
            if unlocked:
                reviews.changed = mock.MagicMock()
            for round_index in range(ROUNDS):
                review = reviews.submit({"worktree": "/w", "branch": f"b{round_index}", "title": "t"}, b"<p></p>", [], {})
                barrier = threading.Barrier(4)
                outcomes = []

                def move(status: str, review_id: str = review["id"], gate: threading.Barrier = barrier, found: list = outcomes) -> None:
                    gate.wait()
                    found.append((status, reviews.decide(review_id, {"status": status})[1]))

                threads = [threading.Thread(target=move, args=(status,)) for status in ("approved", "withdrawn", "withdrawn", "approved")]
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join(10)
                won = [status for status, changed in outcomes if changed]
                rounds.append((len(won), reviews.get(review["id"])["status"] in won))
        return rounds

    def test_an_approval_racing_withdrawals_on_the_store_ends_with_exactly_one(self):
        self.assertEqual(self.store_races(False), [(1, True)] * ROUNDS)

    def test_negative_control_without_the_store_lock_racing_transitions_win_more_than_once(self):
        self.assertGreater(max(count for count, _ in self.store_races(True)), 1)


class TestHubReviewWithdraw(HubCase):
    def requested(self, title: str, extra: dict) -> tuple[str, str]:
        result = self.tool("review_request", {**self.arguments(title, "", self.page("bundle.html", PAGE)), "agent": "Skills", **extra})
        self.assertFalse(result["isError"], result)
        return result["structuredContent"]["id"], result["structuredContent"]["withdraw_token"]

    def withdraw(self, review_id: str, payload: object) -> tuple[int, bytes]:
        status, _, body = self.post_json(f"/api/reviews/{review_id}/withdraw", payload, self.client())
        return status, body

    def approve_review(self, review_id: str, signer: object) -> int:
        proven = self.proven([self.entry("review", review_id, "", "")], signer)
        return self.call("POST", f"/reviews/{review_id}/approve", proven, self.guard(self.host))[0]

    def sealed_file(self, review_id: str) -> Path:
        return self.state / "pages" / f"{review_id}.review-sealed.json"

    def test_the_request_answers_the_token_once_and_the_store_keeps_only_its_sha256(self):
        review_id, token = self.requested("feat: token", {})
        self.assertRegex(token, r"\A[0-9a-f]{32}\Z")
        stored = (self.state / "reviews.json").read_text(encoding="utf-8")
        self.assertNotIn(token, stored)
        self.assertEqual(json.loads(stored)[review_id][reviewing.WITHDRAW_DIGEST], hashlib.sha256(token.encode("ascii")).hexdigest())
        for shown in (self.snapshot(), self.tool("review_status", {"id": review_id}), self.tool("review_list", {}), json.loads(self.get("/api/match")[2]), self.events("kinds=review")):
            self.assertNotIn(token, json.dumps(shown))
        self.assertNotEqual(self.requested("feat: second", {})[1], token)

    def console_line(self, title: str) -> tuple[str, str]:
        """Returns:
            The withdraw_token a review_request answered, and what a row's console shows of the line approval.py
            request prints with that answer.
        """
        result = self.tool("review_request", {**self.arguments(title, "", self.page("bundle.html", PAGE)), "agent": "Skills"})
        self.assertFalse(result["isError"], result)
        answer = result["structuredContent"]
        return answer["withdraw_token"], assisting.shown_output(f"{json.dumps(answer)}\n")

    def test_the_token_stands_readable_in_the_row_console_below_the_run_the_console_masks(self):
        token, shown = self.console_line("feat: console")
        self.assertIn(f'"withdraw_token": "{token}"', shown)
        self.assertLess(len(token), assisting.MASKED_RUN)

    def test_negative_control_the_64_character_token_of_before_fails_the_length_and_the_console_masks_it(self):
        with mock.patch.object(reviewing, "TOKEN_BYTES", 32):
            token, shown = self.console_line("feat: masked")
        self.assertNotRegex(token, r"\A[0-9a-f]{32}\Z")
        self.assertNotIn(token, shown)

    def test_a_request_or_mcp_withdraw_declaring_the_hubs_name_for_the_human_is_refused(self):
        page = self.page("bundle.html", PAGE)
        review_id, token = self.requested("feat: agent", {})
        human = reviewing.HUMAN
        for agent in (human, human.lower(), f" {human} ", f"{human} session", f"{human} (hub)", f"{chr(0xFF00 + ord(human[0]) - 0x20)}{human[1:]}"):
            with self.subTest(agent=agent):
                self.assertTrue(self.tool("review_request", {**self.arguments("feat: human", "", page), "agent": agent})["isError"])
                self.assertTrue(self.tool("review_withdraw", {"id": review_id, "token": token, "reason": REASON, "agent": agent})["isError"])
        self.assertEqual(self.status(review_id), "pending")
        self.assertFalse(self.tool("review_request", {**self.arguments("feat: own", "", page), **self.branched("own"), "agent": "Skills session"})["isError"])
        with mock.patch.object(reviewing, "HUMAN", "Nobody"):
            self.assertFalse(self.tool("review_withdraw", {"id": review_id, "token": token, "reason": REASON, "agent": "Operator"})["isError"])
            self.assertFalse(self.tool("review_request", {**self.arguments("feat: human", "", page), "agent": "Operator"})["isError"])

    def test_a_wrong_or_missing_token_answers_403_and_leaves_the_card_pending(self):
        review_id, token = self.requested("feat: guarded", {})
        for payload in ({"reason": REASON}, {"reason": REASON, "token": WRONG}, {"reason": REASON, "token": token.upper()}, {"reason": REASON, "token": None}):
            with self.subTest(payload=payload):
                self.assertEqual(self.withdraw(review_id, payload)[0], 403)
        other_id, other_token = self.requested("feat: other", {"worktree": "/repo/.worktrees/other", "branch": "other"})
        self.assertEqual(self.withdraw(review_id, {"reason": REASON, "token": other_token})[0], 403)
        for headers in ({"Host": self.host}, {**self.client(), "Origin": "http://evil.example"}):
            with self.subTest(headers=headers):
                self.assertEqual(self.post_json(f"/api/reviews/{review_id}/withdraw", {"reason": REASON, "token": token}, headers)[0], 403)
        self.assertEqual((self.status(review_id), self.status(other_id)), ("pending", "pending"))
        self.assertEqual(self.withdraw("0123456789abcdef", {"reason": REASON, "token": token})[0], 404)

    def test_negative_control_without_the_token_check_a_wrong_token_withdraws_another_agents_card(self):
        review_id, _ = self.requested("feat: unguarded", {})
        with mock.patch.object(reviewing, "token_matches", lambda _review, _token: True):
            self.assertEqual(self.withdraw(review_id, {"reason": REASON, "token": WRONG})[0], 200)
        self.assertEqual(self.status(review_id), "withdrawn")

    def refused_rows_after(self, offsets: tuple[int, ...]) -> list[int]:
        """Args:
            offsets: seconds after the first try at which a wrong token is sent for one review, the injected clock.

        Returns:
            The count of the review's REFUSED_AUDIT rows after each try.
        """
        review_id, _ = self.requested("feat: wrong tokens", {})
        hub, start, counts = self.httpd.hub, time.time(), []
        for offset in offsets:
            with self.assertRaises(Unsigned):
                hub.withdraw(review_id, WRONG, REASON, reviewing.BY_TOKEN, start + offset)
            counts.append(sum(1 for row in hub.audit.item_rows(f"review:{review_id}") if row["kind"] == reviewing.REFUSED_AUDIT))
        return counts

    def test_a_second_wrong_token_inside_the_window_writes_no_row_and_one_after_it_does(self):
        window = reviewing.REFUSED_WINDOW
        self.assertEqual(self.refused_rows_after((0, window - 1, window)), [1, 1, 2])

    def test_negative_control_without_the_window_every_wrong_token_writes_a_row(self):
        with mock.patch.object(reviewing, "REFUSED_WINDOW", 0):
            self.assertEqual(self.refused_rows_after((0, 1, 2)), [1, 2, 3])

    def test_every_withdraw_and_a_refused_token_write_one_audit_row_naming_how_it_was_proven(self):
        review_id, token = self.requested("feat: audited", {})
        mcp_id, mcp_token = self.requested("feat: audited mcp", {"worktree": "/repo/.worktrees/mcp", "branch": "mcp"})
        by_mcp = reviewing.BY_MCP.format(agent="Skills")
        self.assertEqual(self.withdraw(review_id, {"token": WRONG, "reason": REASON})[0], 403)
        self.assertTrue(self.tool("review_withdraw", {"id": mcp_id, "token": WRONG, "reason": REASON, "agent": "Skills"})["isError"])
        self.assertEqual(self.withdraw(review_id, {"token": token, "reason": REASON})[0], 200)
        self.assertFalse(self.tool("review_withdraw", {"id": mcp_id, "token": mcp_token, "reason": REASON, "agent": "Skills"})["isError"])
        self.assertEqual(self.withdraw(review_id, {"token": token, "reason": REASON})[0], 409)
        rows = [(row["kind"], row["actor"], row["item"]) for row in self.httpd.hub.audit.rows() if row["kind"] in (reviewing.WITHDRAW_AUDIT, reviewing.REFUSED_AUDIT)]
        self.assertEqual(rows, [
            (reviewing.REFUSED_AUDIT, reviewing.BY_TOKEN, f"review:{review_id}"), (reviewing.REFUSED_AUDIT, by_mcp, f"review:{mcp_id}"),
            (reviewing.WITHDRAW_AUDIT, reviewing.BY_TOKEN, f"review:{review_id}"), (reviewing.WITHDRAW_AUDIT, by_mcp, f"review:{mcp_id}"),
        ])
        self.assertEqual([ledger.Reviews(self.state).get(item)["withdrawn_by"] for item in (review_id, mcp_id)], [reviewing.BY_TOKEN, by_mcp])

    def test_a_bad_reason_answers_400_and_leaves_the_card_pending(self):
        review_id, token = self.requested("feat: reason", {})
        for payload in ({"token": token}, {"token": token, "reason": ""}, {"token": token, "reason": "a\nb"}, {"token": token, "reason": "x" * (REASON_LIMIT + 1)},
                        {"token": token, "reason": f"x{chr(0x202E)}y"}, {"token": token, "reason": REASON, "id": review_id}, ["x"]):
            with self.subTest(payload=str(payload)[:40]):
                self.assertEqual(self.withdraw(review_id, payload)[0], 400)
        self.assertEqual(self.status(review_id), "pending")

    def test_the_right_token_withdraws_once_and_nothing_approves_denies_or_signs_it_afterwards(self):
        signer = self.pin()
        review_id, token = self.requested("feat: withdraw me", {})
        proven = self.proven([self.entry("review", review_id, "", "")], signer)
        status, body = self.withdraw(review_id, {"token": token, "reason": REASON})
        self.assertEqual(status, 200, body)
        answer = json.loads(body)
        self.assertEqual((answer["status"], answer["withdrawn_reason"]), ("withdrawn", REASON))
        self.assertIsNotNone(answer["decided"])
        before = ledger.Reviews(self.state).get(review_id)
        status, body = self.withdraw(review_id, {"token": token, "reason": "again"})
        self.assertEqual((status, json.loads(body)["status"], json.loads(body)["withdrawn_reason"]), (409, "withdrawn", REASON))
        self.assertEqual(ledger.Reviews(self.state).get(review_id), before)
        self.assertEqual(self.call("POST", f"/reviews/{review_id}/approve", proven, self.guard(self.host))[0], 409)
        self.assertEqual(self.call("POST", f"/reviews/{review_id}/reject", b"", self.guard(self.host))[0], 409)
        self.assertEqual(self.post_json("/api/sign", {"items": [self.entry("review", review_id, "", "")]}, self.guard(self.host))[0], 409)
        self.assertEqual(self.status(review_id), "withdrawn")

    def test_negative_control_without_the_pending_only_transition_a_used_token_and_an_approval_land_on_a_withdrawn_card(self):
        signer = self.pin()
        review_id, token = self.requested("feat: unguarded transition", {})
        proven = self.proven([self.entry("review", review_id, "", "")], signer)
        reviews = self.httpd.hub.reviews
        with mock.patch.object(reviews, "decide", lambda item_id, changes: (reviews.change(item_id, changes), True)):
            answers = [self.withdraw(review_id, {"token": token, "reason": reason})[0] for reason in (REASON, "again")]
            approved = self.call("POST", f"/reviews/{review_id}/approve", proven, self.guard(self.host))[0]
        self.assertEqual((answers, approved, self.status(review_id)), ([200, 200], 200, "approved"))

    def test_an_approved_expired_denied_or_superseded_card_answers_409_with_its_state(self):
        signer = self.pin()
        approved_id, approved_token = self.requested("feat: approved", {})
        self.assertEqual(self.approve_review(approved_id, signer), 200)
        expired_id, expired_token = self.requested("feat: expired", {"worktree": "/repo/.worktrees/expired", "branch": "expired"})
        self.assertEqual(self.approve_review(expired_id, signer), 200)
        self.httpd.hub.reviews.change(expired_id, {"proof": {"payload": {"expires": int(time.time()) - 1}}})
        denied_id, denied_token = self.requested("feat: denied", {})
        self.assertEqual(self.call("POST", f"/reviews/{denied_id}/reject", b"", self.guard(self.host))[0], 200)
        old_id, old_token = self.requested("feat: old", {})
        newer_id, _ = self.requested("feat: newer", {})
        cases = ((approved_id, approved_token, "approved"), (expired_id, expired_token, "expired"), (denied_id, denied_token, "rejected"), (old_id, old_token, "superseded"))
        for review_id, token, state in cases:
            with self.subTest(state=state):
                before = ledger.Reviews(self.state).get(review_id)
                status, body = self.withdraw(review_id, {"token": token, "reason": REASON})
                self.assertEqual((status, json.loads(body)["status"]), (409, state))
                self.assertEqual(ledger.Reviews(self.state).get(review_id), before)
        self.assertEqual(json.loads(self.withdraw(old_id, {"token": old_token, "reason": REASON})[1])["superseded_by"], newer_id)

    def http_races(self, unlocked: bool) -> list[tuple[list[int], bool]]:
        """Args:
            unlocked: whether the reviews' lock is taken away.

        Returns:
            Per round, the sorted answers of an approval and a withdraw
            racing over HTTP on one pending review, and whether its status
            names the one that answered 200.
        """
        signer = self.pin()
        reviews = self.httpd.hub.reviews
        rounds = []
        with mock.patch.object(reviews, "write", slowed(reviews.write, 0.2)), mock.patch.object(reviews, "changed", mock.MagicMock() if unlocked else reviews.changed):
            for round_index in range(ROUNDS):
                review_id, token = self.requested(f"feat: race {round_index}", {})
                proven = self.proven([self.entry("review", review_id, "", "")], signer)
                barrier = threading.Barrier(2)
                outcomes = {}

                def approve(review: str = review_id, proof: bytes = proven, gate: threading.Barrier = barrier, found: dict = outcomes) -> None:
                    gate.wait()
                    found["approved"] = self.call("POST", f"/reviews/{review}/approve", proof, self.guard(self.host))[0]

                def withdraw(review: str = review_id, secret: str = token, gate: threading.Barrier = barrier, found: dict = outcomes) -> None:
                    gate.wait()
                    found["withdrawn"] = self.withdraw(review, {"token": secret, "reason": REASON})[0]

                threads = [threading.Thread(target=approve), threading.Thread(target=withdraw)]
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join(30)
                rounds.append((sorted(outcomes.values()), self.status(review_id) in [name for name, status in outcomes.items() if status == 200]))
        return rounds

    def test_an_approval_racing_a_withdraw_over_http_ends_with_exactly_one(self):
        self.assertEqual(self.http_races(False), [([200, 409], True)] * ROUNDS)

    def test_negative_control_without_the_reviews_lock_an_approval_and_a_withdraw_both_win(self):
        self.assertIn([200, 200], [answers for answers, _ in self.http_races(True)])

    def test_a_withdraw_inside_a_batch_approvals_undo_window_ends_that_grant_already_withdrawn(self):
        signer = self.pin()
        review_id, token = self.requested("feat: undo window", {})
        kept_id, _ = self.requested("feat: kept", {"worktree": "/repo/.worktrees/kept", "branch": "kept"})
        entries = [self.entry("review", review_id, "", ""), self.entry("review", kept_id, "", "")]
        status, _, body = self.approve(entries, self.signed(entries, signer))
        self.assertEqual(status, 202, body)
        self.assertEqual(self.withdraw(review_id, {"token": token, "reason": REASON})[0], 200)

        def outcomes() -> dict[str, str]:
            return {row["ref"]["id"]: row["ref"]["outcome"] for row in self.httpd.hub.log.listed() if row["kind"] == "approval" and "outcome" in row["ref"]}

        self.settle(lambda: len(outcomes()) == 2)
        self.assertEqual(outcomes(), {review_id: "already withdrawn", kept_id: "approved"})
        shown = self.tool("review_status", {"id": review_id})["structuredContent"]
        self.assertEqual((shown["status"], shown["proof"]), ("withdrawn", None))

    def test_a_withdraw_deletes_the_sealed_patches_and_whole_files(self):
        review_id, token = self.requested("feat: sealed", {"diff": DIFF, "sealed": SEALED, "files": {"a": {"old": "x\n", "new": "y\n"}}})
        kept = [self.sealed_file(review_id), self.state / "pages" / f"{review_id}.review-files.json"]
        self.assertTrue(all(path.is_file() for path in kept))
        self.assertEqual(self.get(f"/api/files/review/{review_id}?path=a&side=new")[0], 200)
        self.assertEqual(self.withdraw(review_id, {"token": token, "reason": REASON})[0], 200)
        self.assertFalse(any(path.exists() for path in kept))
        self.assertEqual(self.get(f"/api/files/review/{review_id}?path=a&side=new")[0], 404)

    def previewed_during_a_withdraw(self) -> str:
        """Returns:
            A review shipped without a diff whose first runner preview
            starts a withdraw of it right before it stores the sealed
            patches, once that withdraw answered 200.
        """
        review_id, token = self.requested("feat: preview race", {})
        store, answers = previewing.store_sealed, []

        def racing(*args: object) -> None:
            racer = threading.Thread(target=lambda: answers.append(self.withdraw(review_id, {"token": token, "reason": REASON})[0]))
            racer.start()
            racer.join(1)
            store(*args)

        with mock.patch.object(previewing, "store_sealed", racing):
            status, _, body = self.post_json("/api/runner/previews", {"id": review_id, "head": HEAD, "diff": DIFF, "sealed": SEALED}, self.client())
        self.assertEqual(status, 200, body)
        self.settle(lambda: answers == [200])
        return review_id

    def test_a_withdraw_racing_a_runner_preview_leaves_no_sealed_patches(self):
        review_id = self.previewed_during_a_withdraw()
        self.assertEqual(self.status(review_id), "withdrawn")
        self.assertFalse(self.sealed_file(review_id).exists())

    def test_negative_control_without_the_reviews_lock_the_preview_stores_sealed_patches_of_a_withdrawn_card(self):
        with mock.patch.object(self.httpd.hub.reviews, "changed", mock.MagicMock()):
            review_id = self.previewed_during_a_withdraw()
        self.assertEqual(self.status(review_id), "withdrawn")
        self.assertTrue(self.sealed_file(review_id).exists())

    def test_review_wait_returns_withdrawn_with_the_reason(self):
        review_id, token = self.requested("feat: waited", {})
        results = []
        waiter = threading.Thread(target=lambda: results.append(self.tool("review_wait", {"id": review_id, "timeout_seconds": 30})))
        waiter.start()
        time.sleep(0.3)
        self.assertTrue(waiter.is_alive())
        started = time.monotonic()
        self.assertEqual(self.withdraw(review_id, {"token": token, "reason": REASON})[0], 200)
        waiter.join(10)
        self.assertLess(time.monotonic() - started, 10)
        decided = results[0]["structuredContent"]
        self.assertEqual((decided["status"], decided["withdrawn_reason"]), ("withdrawn", REASON))
        status = self.tool("review_status", {"id": review_id})["structuredContent"]
        self.assertEqual((status["status"], status["withdrawn_reason"], status["proof"]), ("withdrawn", REASON, None))

    def test_the_mcp_tool_withdraws_with_the_token_and_the_declared_agent_and_refuses_everything_else(self):
        review_id, token = self.requested("feat: mcp", {})
        sent = {"id": review_id, "token": token, "reason": REASON, "agent": "Skills"}
        for arguments in ({**sent, "token": WRONG}, {key: value for key, value in sent.items() if key != "token"}, {**sent, "reason": "a\nb"},
                          {**sent, "id": "0123456789abcdef"}, {**sent, "extra": 1}, {**sent, "agent": "Docs"}):
            with self.subTest(arguments=arguments):
                self.assertTrue(self.tool("review_withdraw", arguments, caller="Skills")["isError"])
        self.assertEqual(self.status(review_id), "pending")
        result = self.tool("review_withdraw", sent)
        self.assertFalse(result["isError"], result)
        self.assertEqual((result["structuredContent"]["status"], result["structuredContent"]["withdrawn_reason"]), ("withdrawn", REASON))
        again = self.tool("review_withdraw", sent)
        self.assertTrue(again["isError"])
        self.assertIn("withdrawn", again["content"][0]["text"])

    def test_the_card_leaves_every_pending_list_and_the_state_names_how_it_was_withdrawn_and_why(self):
        review_id, token = self.requested("feat: leaves", {})
        self.assertIn(f"review:{review_id}", [card["id"] for card in json.loads(self.get("/api/match")[2])["cards"]])
        self.assertEqual(self.snapshot()["withdrawn"], [])
        self.assertEqual(self.withdraw(review_id, {"token": token, "reason": REASON})[0], 200)
        state = self.snapshot()
        self.assertNotIn(review_id, [row["id"] for row in state["reviews"]] + [item["id"] for item in state["inbox"]])
        self.assertNotIn(f"review:{review_id}", [card["id"] for card in json.loads(self.get("/api/match")[2])["cards"]])
        self.assertEqual(self.tool("review_list", {})["structuredContent"]["reviews"], [])
        self.assertEqual([{key: row[key] for key in ("id", "by", "title", "reason")} for row in state["withdrawn"]], [{"id": review_id, "by": reviewing.BY_TOKEN, "title": "feat: leaves", "reason": REASON}])
        event = next(row for row in self.events("kinds=review")["events"] if row["id"] == f"review:{review_id}")
        self.assertEqual((event["ref"]["status"], event["ref"]["withdrawn_reason"], event["ref"]["withdrawn_by"], event["waiting"]), ("withdrawn", REASON, reviewing.BY_TOKEN, False))

    def test_approval_py_withdraws_with_a_token_file_and_commit_and_verify_refuse_the_withdrawn_review(self):
        review_id, token = self.requested("feat: cli", {})
        wrong, right = self.outside / "wrong.token", self.outside / "right.token"
        wrong.write_text(WRONG, encoding="utf-8")
        right.write_text(f"{token}\n", encoding="utf-8")
        with self.assertRaises(approval.Refused) as refused:
            approval.withdraw_review(argparse.Namespace(port=self.port, review=review_id, token_file=wrong, reason=REASON))
        self.assertIn("403", str(refused.exception))
        answer = json.loads(approval.withdraw_review(argparse.Namespace(port=self.port, review=review_id, token_file=right, reason=REASON)))
        self.assertEqual((answer["id"], answer["status"], answer["withdrawn_reason"]), (review_id, "withdrawn", REASON))
        with self.assertRaises(approval.Refused) as refused:
            approval.withdraw_review(argparse.Namespace(port=self.port, review=review_id, token_file=right, reason=REASON))
        self.assertIn("409", str(refused.exception))
        checked = argparse.Namespace(port=self.port, approvers=self.approvers, replay=self.replay / "replay.json", review=review_id, gate="pass", record=None)
        for step in (lambda: approval.verify_commit(checked, None, self.replay / "commits.json"), lambda: approval.commit_reviewed(checked, None, lambda _key: "", self.replay / "commits.json")):
            with self.assertRaises(approval.Refused) as refused:
                step()
            self.assertIn("withdrawn, not approved", str(refused.exception))
        self.assertFalse((self.replay / "commits.json").exists())

    def test_the_withdraw_command_line_reads_the_token_from_standard_input_and_refuses_it_as_an_argument(self):
        review_id, token = self.requested("feat: command line", {})
        command = [sys.executable, str(APPROVAL), "withdraw", "--port", str(self.port), "--review", review_id, "--reason", REASON]
        argued = subprocess.run([*command, "--token", token], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual((argued.returncode, argued.stdout), (2, ""))
        refused = subprocess.run(command, input=WRONG + "\n", capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual((refused.returncode, refused.stdout), (1, ""))
        self.assertEqual(self.status(review_id), "pending")
        done = subprocess.run(command, input=f"{token}\n", capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)["status"], "withdrawn")


if __name__ == "__main__":
    unittest.main()
