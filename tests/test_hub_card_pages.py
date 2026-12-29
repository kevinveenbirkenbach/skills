"""Requirement 477: the page of an answered card leaves, the answer stays."""

from __future__ import annotations

import datetime
import importlib
import json
import os
import threading
import time
import unittest.mock
from pathlib import Path

from hub_case import HubCase
from hub_support import ASK, OPTIONS, PAGE, PRESENT, key, signing
from kvb_orchestrator import batches, cardpages, choosing, signed

passkey, verifier = importlib.import_module("passkey"), importlib.import_module("verifier")
MASK = "•" * 8
DIFF = [{"path": "app.py", "status": "M", "mode": "100644", "additions": 1, "deletions": 1, "patch": f"@@ -1 +1 @@\n-x = 1\n+{MASK}", "note": ""}]
FILES = {"app.py": {"old": "x = 1", "new": MASK}}
PICK = OPTIONS[0]["label"]
UNKNOWN = "f" * 16
MANY = 15000
SLOWEST = 1.0


class CardPagesCase(HubCase):
    def setUp(self):
        super().setUp()
        self.hub = self.httpd.hub
        self.store = self.state / "pages"
        self.stop = threading.Event()
        self.serial = 0

    def review(self) -> str:
        self.serial += 1
        arguments = {**self.arguments(f"feat: {self.serial}", "", self.page("bundle.html", PAGE)), "branch": f"feature/{self.serial}", "agent": "Skills", "diff": DIFF, "files": FILES}
        result = self.tool("review_request", arguments)
        self.assertFalse(result["isError"], result)
        return result["structuredContent"]["id"]

    def ask(self) -> str:
        self.serial += 1
        return self.create_ask({**ASK, "command": f"git commit -m {self.serial}", "timeout": 600, "diff": DIFF, "files": FILES})

    def request_rule(self) -> str:
        rule = {"kind": "ask", "tool": "Bash", "pattern": "make lint*", "scope": "/repo*", "expires": int(time.time()) + 86400, "agent": "Skills", "why": "the gate lints all day"}
        result = self.tool("rule_request", rule)
        self.assertFalse(result["isError"], result)
        return result["structuredContent"]["id"]

    def aged(self, ledger: object, item_id: str, days: float) -> None:
        moved = datetime.datetime.fromtimestamp(time.time() - days * cardpages.DAY, datetime.UTC).isoformat()
        with ledger.changed:
            ledger.write({**ledger.items, item_id: {**ledger.items[item_id], "decided": moved}})

    def touched(self, name: str, days: float) -> Path:
        """Args:
            name: a file of the store, written when it is missing.
            days: how long ago it last changed.
        """
        path = self.store / name
        if not path.exists():
            path.write_text("<p>left over</p>", encoding="utf-8")
        moved = time.time() - days * cardpages.DAY
        os.utime(path, (moved, moved))
        return path

    def swept(self) -> dict:
        return self.hub.drop_pages(time.time(), self.stop)

    def held(self, item_id: str) -> list[str]:
        return sorted(name.removeprefix(item_id) for name in os.listdir(self.store) if name.startswith(item_id))

    def rejected(self) -> str:
        review_id = self.review()
        self.assertEqual(self.call("POST", f"/reviews/{review_id}/reject", b"", self.guard(self.host))[0], 200)
        return review_id

    def opened(self, kind: str, item_id: str) -> dict:
        status, _, body = self.get(f"/api/cards/{kind}/{item_id}")
        self.assertEqual(status, 200, body)
        return json.loads(body)


class TestCardPages(CardPagesCase):
    def test_a_file_belongs_to_the_card_its_name_carries_and_leaves_past_the_days_only(self):
        review_id, ask_id = self.rejected(), self.ask()
        now, day = time.time(), cardpages.DAY
        decided = datetime.datetime.fromisoformat(self.hub.reviews.get(review_id)["decided"]).timestamp()
        for name, at, leaves in (
            (f"{review_id}.html", decided + 30 * day, False),
            (f"{review_id}.html", decided + 30 * day + 1, True),
            (f"{review_id}.review-diff.json", decided + 30 * day + 1, True),
            (f"{review_id}.json", decided + 900 * day, False),
            (f"{review_id}.ask-diff.json", decided + 30 * day + 1, False),
            (f"{ask_id}.ask-diff.json", now, False),
            (f"{UNKNOWN}.html", now + 31 * day, True),
            (f"{UNKNOWN}.json", now + 31 * day, True),
            ("notes.txt", now + 29 * day, False),
            ("notes.txt", now + 31 * day, True),
        ):
            with self.subTest(name=name, days=round((at - now) / day, 3)):
                changed = at if name.startswith(review_id) and ".ask-" in name else now
                left = self.hub.page_left(name, changed, at, set())
                self.assertEqual(left is not None and at - left > 30 * cardpages.DAY, leaves)

    def test_an_answered_card_without_a_date_counts_from_the_last_change_of_its_file(self):
        now = time.time()
        for record, since in (
            ({"status": "approved", "decided": None}, 7.0),
            ({"status": "approved"}, 7.0),
            ({"status": "pending"}, None),
            ({"status": "pending", "expires": now + 5}, None),
            ({"status": "pending", "expires": now - 5}, None),
            ({"status": "pending", "expires": now - 2 * cardpages.DAY}, now - cardpages.DAY),
        ):
            with self.subTest(record=record):
                self.assertEqual(cardpages.answered(record, 7.0, now), since)

    def test_the_page_and_the_diff_go_after_31_days_and_stay_for_29_while_an_open_card_keeps_its_page(self):
        old, fresh, waiting = self.rejected(), self.rejected(), self.review()
        old_ask, fresh_ask, open_ask = self.ask(), self.ask(), self.ask()
        for ask_id in (old_ask, fresh_ask):
            self.assertEqual(self.call("POST", f"/api/asks/{ask_id}/deny", b"", self.guard(self.host))[0], 200)
        for ledger, item_id, days in ((self.hub.reviews, old, 31), (self.hub.reviews, fresh, 29), (self.hub.asks, old_ask, 31), (self.hub.asks, fresh_ask, 29)):
            self.aged(ledger, item_id, days)
        for name in os.listdir(self.store):
            self.touched(name, 60)
        whole = self.held(waiting), self.held(open_ask)
        self.assertEqual(self.held(old), [".html", ".json", ".review-diff.json"])
        self.assertEqual(self.swept()["files"], 3)
        self.assertEqual((self.held(old), self.held(old_ask)), ([".json"], []))
        self.assertEqual((self.held(fresh), self.held(fresh_ask)), ([".html", ".json", ".review-diff.json"], [".ask-diff.json"]))
        self.assertEqual((self.held(waiting), self.held(open_ask)), whole)
        status, _, body = self.get(f"/reviews/{waiting}/page")
        self.assertEqual((status, body.decode("utf-8")), (200, PAGE))

    def test_a_replaced_and_a_withdrawn_card_count_from_that_moment(self):
        arguments = {**self.arguments("feat: replaced", "", self.page("bundle.html", PAGE)), "branch": "feature/replaced", "agent": "Skills"}
        found = []
        for _ in range(3):
            result = self.tool("review_request", arguments)["structuredContent"]
            found.append((result["id"], result["withdraw_token"]))
        withdrawn, token = found[-1]
        payload = {"token": token, "reason": "a file is missing"}
        self.assertEqual(self.post_json(f"/api/reviews/{withdrawn}/withdraw", payload, self.client())[0], 200)
        other = self.tool("review_request", {**arguments, "branch": "feature/other"})["structuredContent"]
        self.assertEqual(self.post_json(f"/api/reviews/{other['id']}/withdraw", {**payload, "token": other["withdraw_token"]}, self.client())[0], 200)
        self.assertEqual([self.status(item_id) for item_id in (found[0][0], found[1][0], withdrawn, other["id"])], ["superseded", "superseded", "withdrawn", "withdrawn"])
        for item_id, days in ((found[0][0], 31), (found[1][0], 29), (withdrawn, 31), (other["id"], 29)):
            self.aged(self.hub.reviews, item_id, days)
        self.swept()
        self.assertEqual([".html" in self.held(item_id) for item_id in (found[0][0], found[1][0], withdrawn, other["id"])], [False, True, False, True])

    def test_a_file_without_a_card_goes_after_its_last_change_and_nothing_else_is_touched(self):
        old, fresh = self.touched(f"{UNKNOWN}.html", 31), self.touched(f"{'e' * 16}.html", 29)
        folder = self.store / "kept"
        folder.mkdir()
        outside = self.outside / "page.html"
        outside.write_text("<p>outside</p>", encoding="utf-8")
        link = self.store / f"{'d' * 16}.html"
        link.symlink_to(outside)
        size = old.stat().st_size
        self.assertEqual(self.swept(), {"files": 1, "bytes": size})
        self.assertEqual((old.exists(), fresh.exists(), folder.is_dir(), link.is_symlink(), outside.exists()), (False, True, True, True, True))

    def signed_cards(self) -> tuple[dict[str, str], list[tuple[dict, dict]]]:
        """Returns:
            The ids of an approved commit, decision and ask card by kind and,
            per card, its stored proof with the item it signs.
        """
        signer = self.pin()
        ids = {"review": self.review(), "decision": self.decision(PICK), "ask": self.ask()}
        batch = [self.entry(kind, item_id, PICK if kind == "decision" else "", "") for kind, item_id in ids.items()]
        with unittest.mock.patch.object(batches, "UNDO", 0.2):
            self.assertEqual(self.approve(batch, self.signed(batch, signer))[0], 202)
            self.settle(lambda: self.hub.decisions.get(ids["decision"])["status"] != "pending" and self.hub.asks.get(ids["ask"])["status"] != "pending" and self.hub.reviews.get(ids["review"])["status"] != "pending")
        for kind, ledger in (("review", self.hub.reviews), ("decision", self.hub.decisions), ("ask", self.hub.asks)):
            self.aged(ledger, ids[kind], 31)
        review, decision, ask = self.hub.reviews.get(ids["review"]), self.hub.decisions.get(ids["decision"]), self.hub.asks.get(ids["ask"])
        message = next(message for message in self.hub.messages.listed() if message["text"].endswith(PICK))
        return ids, [(review["proof"], signed.review_signed(review)), (message["proof"], choosing.answer_signed(decision, PICK)), (ask["proof"], signed.ask_signed(ask))]

    def test_every_signature_still_checks_and_the_approved_review_still_counts_after_its_page_left(self):
        ids, proofs = self.signed_cards()
        request_id = self.request_rule()
        shown = {name: self.hub.rule_requests.get(request_id)[name] for name in ("kind", "tool", "pattern", "scope", "expires")}
        rule = json.loads(self.post_json(f"/api/rule-requests/{request_id}/sign", shown, self.guard(self.host))[2])["payload"]
        assertion = key(-7, "main").assertion(rule, self.origin, "localhost", PRESENT, 0)
        self.assertEqual(self.post_json(f"/api/rule-requests/{request_id}/accept", {"rule": rule, "assertion": assertion}, self.guard(self.host))[0], 201)
        self.aged(self.hub.rule_requests, request_id, 31)
        before = self.hub.review_proof(ids["review"])
        self.assertGreaterEqual(self.swept()["files"], 3)
        self.assertEqual((self.held(ids["review"]), self.held(ids["ask"])), ([".json"], []))
        for index, (proof, item) in enumerate(proofs):
            with self.subTest(kind=item["kind"]):
                trust = verifier.Trust(approvers=self.approvers, replay=self.outside / f"replay-{index}.json", origin=self.origin)
                verifier.check(proof, item, "pass", trust, time.time())
                with self.assertRaises(signing.Refused):
                    verifier.check(proof, {**item, "id": UNKNOWN}, "pass", trust._replace(replay=self.outside / f"other-{index}.json"), time.time())
        stored = self.hub.rules.get(self.hub.rule_requests.get(request_id)["rule"])
        passkey.verify_assertion(stored["proof"]["assertion"], stored["proof"]["payload"], verifier.pinned(self.approvers), self.origin)
        self.assertEqual((self.hub.review_proof(ids["review"]), before["status"]), (before, "approved"))
        for kind, item_id, answer in (("review", ids["review"], "approved"), ("ask", ids["ask"], "allowed"), ("decision", ids["decision"], PICK), ("rule", request_id, "accepted")):
            with self.subTest(opened=kind):
                card = self.opened(kind, item_id)
                self.assertEqual((card["answer"], card["decided"] is not None, card["page"]), (answer, True, "gone" if kind in ("review", "ask") else ""), card)

    def test_a_card_whose_page_left_opens_with_question_answer_and_time_and_an_unknown_one_is_404(self):
        review_id = self.rejected()
        self.assertEqual(self.opened("review", review_id)["page"], f"/reviews/{review_id}/page")
        self.aged(self.hub.reviews, review_id, 31)
        self.swept()
        card = self.opened("review", review_id)
        self.assertEqual((card["question"], card["answer"], card["page"]), ("feat: 1", "rejected", "gone"))
        self.assertAlmostEqual(card["decided"], time.time() - 31 * cardpages.DAY, delta=60)
        status, _, body = self.get(f"/reviews/{review_id}/page")
        self.assertEqual((status, b"left the store" in body), (410, True), body)
        self.assertEqual((self.get(f"/reviews/{UNKNOWN}/page")[0], self.get(f"/api/cards/review/{UNKNOWN}")[0], self.get(f"/api/cards/operator/{UNKNOWN}")[0]), (404, 404, 404))

    def save(self, days: object, signer: object | None) -> int:
        """Args:
            days: the new number of days.
            signer: the passkey that signs the change, None to send none.
        """
        base = self.hub.settings.get()
        changed = {**base, "pages": {"days": days}, "base": base}
        status, _, body = self.post_json("/api/settings/sign", changed, self.guard(self.host))
        if status != 200:
            return status
        payload = json.loads(body)["payload"]
        proof = signer.proof(payload, self.origin) if signer and payload else None
        return self.post_json("/api/settings", {**changed, "proof": proof}, self.guard(self.host))[0]

    def test_fewer_days_need_the_signature_more_need_none_and_the_next_pass_counts_them(self):
        review_id = self.rejected()
        self.aged(self.hub.reviews, review_id, 15)
        signer = self.pin()
        for bad in (0, -1, 3651, 1.5, True, "14", None):
            with self.subTest(bad=bad):
                self.assertEqual(self.save(bad, signer), 400)
        self.assertEqual(self.save(40, None), 200)
        self.assertEqual((self.save(14, None), self.hub.settings.get()["pages"]), (400, {"days": 40}))
        self.swept()
        self.assertIn(".html", self.held(review_id))
        self.assertEqual(self.save(14, signer), 200)
        self.assertEqual(self.hub.settings.get()["pages"], {"days": 14})
        self.swept()
        self.assertEqual(self.held(review_id), [".json"])

    def lines(self) -> list[dict]:
        return [entry for entry in self.events("kinds=run")["events"] if entry["title"].startswith("Card pages")]

    def test_the_first_pass_writes_one_line_and_the_next_runs_a_day_later_also_over_a_restart(self):
        size = self.touched(f"{UNKNOWN}.html", 31).stat().st_size
        now = time.time()
        self.assertTrue(self.hub.pages_pass(now, self.stop))
        self.assertEqual([line["title"] for line in self.lines()], [f"Card pages: 1 file left, {size / 1e6:.1f} MB freed"])
        self.assertEqual(self.lines()[0]["ref"]["pages"], {"files": 1, "bytes": size})
        self.touched(f"{UNKNOWN}.html", 31)
        self.assertFalse(self.hub.pages_pass(now + cardpages.DAY - 1, self.stop))
        self.assertEqual(self.held(UNKNOWN), [".html"])
        self.assertTrue(self.hub.pages_pass(now + cardpages.DAY, self.stop))
        self.assertTrue(self.hub.pages_pass(now + 2 * cardpages.DAY, self.stop))
        self.assertEqual((self.held(UNKNOWN), len(self.lines())), ([], 2))

    def test_a_clock_that_jumps_ahead_removes_nothing_until_a_day_later(self):
        now = time.time()
        self.assertTrue(self.hub.pages_pass(now, self.stop))
        self.touched(f"{UNKNOWN}.html", 0)
        for at, runs in ((now + 90 * cardpages.DAY, False), (now + 90 * cardpages.DAY + 600, False), (now + 1, True)):
            with self.subTest(days=(at - now) / cardpages.DAY):
                self.assertEqual(self.hub.pages_pass(at, self.stop), runs)
                self.assertEqual(self.held(UNKNOWN), [".html"])
        self.assertFalse(self.hub.pages_pass(now + 90 * cardpages.DAY, self.stop))
        self.assertTrue(self.hub.pages_pass(now + 91 * cardpages.DAY, self.stop))
        self.assertEqual(self.held(UNKNOWN), [])

    def test_a_pass_that_fails_in_any_way_ends_no_thread(self):
        failing = unittest.mock.Mock(side_effect=[RuntimeError("no such luck"), True, True, True])
        with unittest.mock.patch.object(cardpages, "CHECK_SECONDS", 0.01), unittest.mock.patch.object(type(self.hub), "pages_pass", failing):
            thread = cardpages.paging(self.hub, self.stop)
            self.settle(lambda: failing.call_count >= 2)
            self.stop.set()
            thread.join(10)

    def test_the_thread_runs_the_pass_by_itself_and_ends_with_its_stop(self):
        self.touched(f"{UNKNOWN}.html", 31)
        thread = cardpages.paging(self.hub, self.stop)
        self.settle(lambda: not self.held(UNKNOWN))
        self.stop.set()
        thread.join(10)
        self.assertFalse(thread.is_alive())

    def test_match_answers_within_a_second_while_the_pass_runs_on_15000_files(self):
        self.review()
        moved = time.time() - 31 * cardpages.DAY
        for number in range(MANY):
            path = self.store / f"{number:016x}.html"
            path.write_bytes(b"<p>old</p>")
            os.utime(path, (moved, moved))
        found = []
        running = threading.Thread(target=lambda: found.append(self.swept()))
        running.start()
        took = []
        while running.is_alive():
            start = time.monotonic()
            self.assertEqual(self.get("/api/match")[0], 200)
            took.append(time.monotonic() - start)
        running.join()
        self.assertEqual(found[0]["files"], MANY)
        self.assertGreater(len(took), 5)
        self.assertLess(max(took), SLOWEST)


if __name__ == "__main__":
    unittest.main()
