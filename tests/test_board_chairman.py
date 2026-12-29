"""Exercise who may change a lane or a limit of the board beside the operator."""

from __future__ import annotations

import json
import shutil
import time
import unittest.mock

from _board_case import CHAIR, COUNCIL_SCRIPT, FORMER, OTHER, BoardCase
from hub_support import key, signing
from kvb_orchestrator import callers, chairman

LOWER = {"column": "remote", "limit": 5}
FIRST = {"task": "work/plain", "lane": "P1"}


class TestChairman(BoardCase):
    def setUp(self):
        super().setUp()
        self.appoint("appoint", "", "s2")

    def test_the_chairman_changes_a_limit_and_a_lane_without_a_passkey(self):
        after = self.steer(CHAIR, LOWER)
        self.assertEqual((after["limits"]["remote"], after["may_steer"]), (5, True))
        self.steer(CHAIR, FIRST)
        self.assertEqual(self.pin_of("work/plain"), 1)
        self.steer(CHAIR, {"task": "work/pinned", "lane": "regular"})
        self.assertIsNone(self.pin_of("work/pinned"))
        self.assertEqual(self.rows(), [(CHAIR, "lane:work/pinned", "P2", "regular"), (CHAIR, "lane:work/plain", "regular", "P1"), (CHAIR, "limit:remote", 25, 5)])

    def test_another_session_is_refused_also_when_it_calls_itself_chairman(self):
        for change in (LOWER, FIRST):
            self.assertIn(f"held by {CHAIR}, not by {OTHER}", self.steer(OTHER, change)["error"])
            for name in ("agent", "by", "name", "caller"):
                with self.subTest(name):
                    self.assertIn("error", self.steer(OTHER, {**change, name: CHAIR}))
        for claimed in ("chair", "Chairman", "main 3.0", f"{CHAIR} "):
            with self.subTest(claimed):
                self.assertIn("held by", self.steer(claimed, LOWER)["error"])
        self.untouched()

    def test_a_former_chairman_is_refused_from_the_moment_the_office_moves(self):
        self.assertEqual(self.steer(CHAIR, LOWER)["limits"]["remote"], 5)
        self.appoint("takeover", "s2", "s1")
        self.assertIn(f"held by {FORMER}, not by {CHAIR}", self.steer(CHAIR, {"column": "remote", "limit": 6})["error"])
        self.assertEqual(self.steer(FORMER, {"column": "remote", "limit": 7})["limits"]["remote"], 7)
        self.appoint("recall", "s1", "")
        self.assertEqual(self.steer(FORMER, LOWER)["error"], chairman.VACANT)

    def test_while_an_order_waits_for_the_host_nobody_is_chairman(self):
        self.order("takeover", "s2", "s1")
        self.assertEqual(self.steer(CHAIR, LOWER)["error"], chairman.UNCONFIRMED.format(CHAIR))
        self.assertIn("held by", self.steer(FORMER, LOWER)["error"])
        self.assertEqual(self.carry_out(COUNCIL_SCRIPT), "done")
        self.assertEqual(self.steer(FORMER, LOWER)["limits"]["remote"], 5)

    def test_a_recall_that_somebody_makes_fail_still_ends_the_right(self):
        self.order("recall", "s2", "")
        self.claim_chair("s9", CHAIR)
        self.assertEqual(self.carry_out(COUNCIL_SCRIPT), "refused")
        for session in ("s9", "s2"):
            self.claim_chair(session, CHAIR)
            self.assertEqual(self.steer(CHAIR, LOWER)["error"], chairman.UNCONFIRMED.format(CHAIR))

    def test_a_takeover_that_fails_on_the_host_brings_the_old_chairman_not_back(self):
        self.order("takeover", "s2", "s1")
        self.assertEqual(self.carry_out(self.home / "missing.py"), "failed")
        for name in (CHAIR, FORMER):
            self.claim_chair("s2", name)
            self.assertEqual(self.steer(name, LOWER)["error"], chairman.UNCONFIRMED.format(name))

    def test_a_name_an_agent_gives_the_session_in_a_claim_takes_no_right(self):
        self.appoint("recall", "s2", "")
        self.httpd.hub.names.observe([("s2", OTHER, time.time() - 5, "claim")], time.time())
        self.write_council({"work/s2/claim.json": {"office": "work/s2", "session": "s2", "runtime": "other", "name": OTHER, "since": "2026-12-25T08:00:00+00:00", "beat": time.time(), "work": "x"}})
        self.snapshot()
        self.appoint("appoint", "", "s2")
        self.assertEqual(self.steer(CHAIR, LOWER)["limits"]["remote"], 5)
        self.claim_chair("s2", OTHER)
        self.assertEqual(self.steer(OTHER, LOWER)["error"], chairman.UNCONFIRMED.format(OTHER))

    def test_an_order_for_another_office_makes_no_chairman(self):
        item = signing.office_item("appoint", "security/gui", "", "s3", "gui line")
        self.assertEqual(self.route("/api/offices", {"items": [item], "proof": self.signed([item], self.signer)})[0], 202)
        self.assertEqual(self.carry_out(COUNCIL_SCRIPT), "done")
        self.claim_chair("s3", OTHER)
        self.assertEqual(self.steer(OTHER, LOWER)["error"], chairman.UNCONFIRMED.format(OTHER))

    def test_an_old_order_sent_again_is_refused_and_changes_nobody(self):
        self.appoint("recall", "s2", "")
        item = signing.office_item("appoint", "chair", "", "s1", "allocate")
        proof = self.signed([item], self.signer)
        self.assertEqual(self.route("/api/offices", {"items": [item], "proof": proof})[0], 202)
        self.assertEqual(self.carry_out(COUNCIL_SCRIPT), "done")
        self.appoint("recall", "s1", "")
        self.assertEqual(self.route("/api/offices", {"items": [item], "proof": proof})[0], 400)
        self.assertEqual(len(self.httpd.hub.chair_orders.listed()), 4)

    def test_a_claim_written_by_hand_makes_nobody_chairman(self):
        self.claim_chair("s3", OTHER)
        self.assertEqual(self.steer(OTHER, LOWER)["error"], chairman.UNCONFIRMED.format(OTHER))
        self.assertIn("held by", self.steer(CHAIR, LOWER)["error"])
        self.claim_chair("s2", OTHER)
        self.assertEqual(self.steer(OTHER, LOWER)["error"], chairman.UNCONFIRMED.format(OTHER))
        self.untouched()

    def test_a_former_chairman_who_writes_the_claim_back_stays_refused(self):
        self.appoint("takeover", "s2", "s1")
        self.claim_chair("s2", CHAIR)
        self.assertEqual(self.steer(CHAIR, LOWER)["error"], chairman.UNCONFIRMED.format(CHAIR))
        self.appoint("recall", "s2", "")
        self.claim_chair("s2", CHAIR)
        self.assertEqual(self.steer(CHAIR, LOWER)["error"], chairman.UNCONFIRMED.format(CHAIR))
        self.untouched()

    def test_the_same_chairman_in_a_new_session_needs_no_new_order(self):
        self.claim_chair("s9", CHAIR)
        self.assertEqual(self.steer(CHAIR, LOWER)["limits"]["remote"], 5)

    def test_the_right_lasts_as_long_as_the_office_not_as_long_as_the_signature(self):
        later = time.time() + 40 * 86400
        with unittest.mock.patch("time.time", return_value=later):
            self.assertIsNone(self.httpd.hub.chair_refusal({"state": callers.SIGNED, "agent": CHAIR}))
            self.assertIn("held by", self.httpd.hub.chair_refusal({"state": callers.SIGNED, "agent": FORMER}))

    def test_an_order_with_a_foreign_signature_is_not_kept_and_pushes_none_out(self):
        item = {"action": "takeover", "office": "chair", "holder": "s2", "session": "s3", "work": "x"}
        kept = self.httpd.hub.chair_orders.listed()
        forged = key(-7, "forged").proof(self.prepare([{"kind": "office", **item}])["payload"], self.origin)
        self.assertEqual(self.route("/api/offices", {"items": [{"kind": "office", **item}], "proof": forged})[0], 400)
        self.assertEqual(self.httpd.hub.chair_orders.listed(), kept)
        self.assertEqual(self.steer(CHAIR, LOWER)["limits"]["remote"], 5)

    def test_an_order_changed_in_the_hubs_own_file_no_longer_counts(self):
        file = self.state / chairman.ORDERS_FILE
        rows = json.loads(file.read_text(encoding="utf-8"))
        result = self.offices / "results" / f"{rows[0]['job']}.json"
        rows[0]["order"]["session"], rows[0]["name"] = "s3", OTHER
        done = json.loads(result.read_text(encoding="utf-8"))
        done["items"][0]["session"] = "s3"
        file.write_text(json.dumps(rows), encoding="utf-8")
        result.write_text(json.dumps(done), encoding="utf-8")
        self.claim_chair("s3", OTHER)
        self.assertEqual(self.steer(OTHER, LOWER)["error"], chairman.UNCONFIRMED.format(OTHER))

    def test_an_unsigned_call_and_an_unbound_key_are_refused(self):
        message = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "board_steer", "arguments": LOWER}}
        status, _, body = self.call("POST", "/mcp", json.dumps(message).encode(), {"Host": self.host, "Content-Type": "application/json"})
        self.assertEqual((status, json.loads(body)["error"]["message"]), (200, callers.UNSIGNED_CALL))
        answer = json.loads(self.session_proxy(None).relay(json.dumps(message).encode()))
        self.assertEqual(answer["error"]["message"], callers.UNBOUND_CALL)
        self.assertEqual(self.httpd.hub.chair_refusal(None), callers.UNSIGNED_CALL)
        self.untouched()

    def test_without_the_store_of_offices_the_chairman_is_refused_and_the_operator_is_not(self):
        claim = self.council / "chair" / "claim.json"
        for case, broken in {"unreadable": lambda: claim.write_text("{", encoding="utf-8"), "no object": lambda: claim.write_text("[]", encoding="utf-8"),
                             "missing": lambda: shutil.rmtree(self.council / "chair")}.items():
            with self.subTest(case):
                broken()
                self.assertEqual(self.steer(CHAIR, LOWER)["error"], chairman.VACANT)
        held = self.board()["limits"]["remote"]
        self.assertEqual((held, self.set_limit("remote", 25, 12)["limits"]["remote"]), (25, 12))
        self.claim_chair("s2", CHAIR)
        (self.state / chairman.ORDERS_FILE).write_text("{", encoding="utf-8")
        self.assertEqual(self.steer(CHAIR, LOWER)["error"], chairman.UNCONFIRMED.format(CHAIR))
        self.assertEqual(self.set_limit("remote", 12, 13)["limits"]["remote"], 13)

    def test_a_restarted_hub_knows_the_chairman_the_limits_and_the_history(self):
        self.steer(CHAIR, LOWER)
        self.steer(CHAIR, FIRST)
        before = self.board()
        self.reopen()
        after = self.board()
        self.assertEqual((after["limits"], after["history"]), (before["limits"], before["history"]))
        self.assertEqual(len(after["history"]), 2)
        self.assertEqual(self.steer(CHAIR, {"column": "remote", "limit": 6})["limits"]["remote"], 6)

    def test_a_chairman_without_a_session_name_goes_by_its_session_id(self):
        self.appoint("recall", "s2", "")
        self.write_council({"work/robot/claim.json": {"office": "work/robot", "session": "robot-1", "runtime": "other", "name": None, "since": "2026-12-25T08:00:00+00:00", "beat": time.time(), "work": "x"}})
        self.snapshot()
        self.appoint("appoint", "", "robot-1")
        self.assertEqual(self.steer("robot-1", LOWER)["limits"]["remote"], 5)

    def test_the_operator_takes_the_changes_of_the_chairman_back_with_one_click(self):
        self.steer(CHAIR, LOWER)
        self.steer(CHAIR, FIRST)
        lane, limit = self.board()["history"]
        self.assertEqual(self.back(limit["id"])[1]["limits"]["remote"], 25)
        self.assertEqual(self.back(lane["id"])[0], 200)
        self.assertIsNone(self.pin_of("work/plain"))
        self.assertEqual(self.rows()[:2], [("Operator", "lane:work/plain", "P1", "regular"), ("Operator", "limit:remote", 5, 25)])


if __name__ == "__main__":
    unittest.main()
