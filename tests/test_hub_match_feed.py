from __future__ import annotations

import argparse
import json
import time
import unittest
import urllib.parse
from unittest import mock

from hub_case import mcp_proxy
from hub_support import OPTIONS
from kvb_orchestrator import callers, matchcards, matching
from test_hub_match import MODULES, MatchCase, match_script, staged_repo

QUESTION = {"question": "Ship it?", "options": OPTIONS, "recommended": "Merge now"}
UNKNOWN = "0123456789abcdef"
WATCHED = {"X-Kvb-Watched": "1"}


class FeedCase(MatchCase):
    def staged(self, name: str) -> str:
        root = self.work / name
        root.mkdir()
        return self.add(staged_repo(root))

    def listed(self) -> tuple[int, dict, list[dict]]:
        status, headers, body = self.get("/api/match")
        return status, headers, json.loads(body)["cards"] if status == 200 else []

    def visible(self, wanted: str) -> dict:
        return self.httpd.hub.match_visible({"id": wanted})

    def watched(self) -> None:
        self.assertEqual(self.call("GET", "/api/match", None, {"Host": self.host, **WATCHED})[0], 200)


class TestCardIsolation(FeedCase):
    def test_a_record_that_raises_yields_one_error_card_and_every_other_card_unchanged(self):
        broken, kept = self.staged("one"), self.staged("two")
        before = {card["id"]: card for card in self.httpd.hub.match_cards()["cards"]}
        real = matching.bound_diff

        def failing(folder, review):
            if review["id"] == broken:
                raise KeyError("tree")
            return real(folder, review)

        with mock.patch.object(matching, "bound_diff", failing):
            after = {card["id"]: card for card in self.httpd.hub.match_cards()["cards"]}
            status, _, listed = self.listed()
        self.assertEqual(after[f"review:{kept}"], before[f"review:{kept}"])
        failed = after[f"review:{broken}"]
        self.assertEqual((failed["kind"], failed["ref"], failed["blocked_kind"], failed["files"], failed["hash"]), ("commit", broken, matchcards.BUILD_FAILED, [], matchcards.BUILD_FAILED))
        self.assertIn("KeyError", failed["blocked"])
        self.assertEqual((status, sorted(card["id"] for card in listed)), (200, sorted(before)))

    def test_an_unhandled_exception_answers_500_with_a_json_body_naming_only_its_type(self):
        with mock.patch.object(type(self.httpd.hub), "match_cards", side_effect=RuntimeError("secret detail")):
            status, headers, body = self.get("/api/match")
        self.assertEqual((status, headers["content-type"], json.loads(body)), (500, "application/json", {"error": "internal", "type": "RuntimeError"}))
        self.assertNotIn(b"secret detail", body)


class TestLightPolls(FeedCase):
    def test_a_second_read_with_the_first_answers_etag_gets_304_and_no_body(self):
        self.staged("one")
        status, headers, _ = self.listed()
        tag = headers["etag"]
        again = self.call("GET", "/api/match", None, {"Host": self.host, "If-None-Match": tag})
        self.assertEqual((status, again[0], again[2], again[1]["etag"]), (200, 304, b"", tag))
        self.staged("two")
        changed = self.call("GET", "/api/match", None, {"Host": self.host, "If-None-Match": tag})
        self.assertEqual(changed[0], 200)
        self.assertNotEqual(changed[1]["etag"], tag)

    def test_the_list_carries_no_diff_text_and_the_diff_route_serves_the_text_of_the_card(self):
        review = self.staged("one")
        _, _, listed = self.listed()
        [card] = [card for card in listed if card["id"] == f"review:{review}"]
        self.assertEqual([entry["path"] for entry in card["files"]], ["app.py", "notes.md"])
        self.assertFalse([entry for entry in card["files"] if "patch" in entry or "content" in entry])
        status, _, body = self.get(f"/api/match/diff?{urllib.parse.urlencode({'id': card['id']})}")
        loaded = json.loads(body)
        self.assertEqual((status, loaded["id"], loaded["hash"]), (200, card["id"], card["hash"]))
        self.assertEqual([{key: value for key, value in entry.items() if key != "patch"} for entry in loaded["files"]], card["files"])
        self.assertIn("+new = 3", loaded["files"][0]["patch"])
        self.assertEqual(self.get(f"/api/match/diff?id=review:{UNKNOWN}")[0], 404)

    def test_a_diff_read_reuses_the_deck_of_the_last_list_read_and_builds_anew_once_it_is_old_or_lacks_the_card(self):
        review = self.staged("one")
        hub = self.httpd.hub
        [card] = [card for card in self.listed()[2] if card["id"] == f"review:{review}"]
        with mock.patch.object(type(hub), "match_cards", autospec=True, side_effect=type(hub).match_cards) as builds:
            self.assertEqual(hub.match_diff(card["id"])["hash"], card["hash"])
            reused = builds.call_count
            later = self.staged("two")
            hub.match_diff(f"review:{later}")
            fresh = builds.call_count
            hub.match_watch.served_at -= matchcards.DECK_REUSE + 1
            hub.match_diff(f"review:{review}")
        self.assertEqual((reused, fresh, builds.call_count), (0, 1, 2))


class TestSelfCheck(FeedCase):
    def test_match_visible_answers_listed_for_a_pending_card_and_not_for_an_unknown_id(self):
        decision = self.tool("decision_request", QUESTION)["structuredContent"]["id"]
        for wanted in (decision, f"decision:{decision}"):
            with self.subTest(wanted=wanted):
                self.assertTrue(self.tool("match_visible", {"id": wanted})["structuredContent"]["listed"])
        self.assertFalse(self.tool("match_visible", {"id": UNKNOWN})["structuredContent"]["listed"])
        self.assertTrue(self.tool("match_visible", {"id": ""})["isError"])

    def test_operator_polled_grows_while_no_shown_deck_reads_and_resets_on_the_next_one(self):
        self.assertIsNone(self.visible(UNKNOWN)["operator_polled_s_ago"])
        self.watched()
        self.assertLess(self.visible(UNKNOWN)["operator_polled_s_ago"], 5)
        self.httpd.hub.match_watch.polled -= 90
        self.assertGreaterEqual(self.visible(UNKNOWN)["operator_polled_s_ago"], 90)
        self.assertEqual(self.call("GET", "/api/match", None, {**self.client(), **WATCHED})[0], 200)
        self.assertGreaterEqual(self.visible(UNKNOWN)["operator_polled_s_ago"], 90)
        self.watched()
        self.assertLess(self.visible(UNKNOWN)["operator_polled_s_ago"], 5)

    def test_negative_control_a_hidden_tab_or_another_page_reads_without_counting_as_the_operator_looking(self):
        self.get("/api/match")
        self.assertIsNone(self.visible(UNKNOWN)["operator_polled_s_ago"])
        self.call("GET", "/api/match", None, {"Host": self.host, "X-Kvb-Watched": "0"})
        self.assertIsNone(self.visible(UNKNOWN)["operator_polled_s_ago"])

    def asking(self, name: str) -> str:
        """Returns:
            The grouped fingerprint of a new session key that asked the hub
            to bind it to name.
        """
        signer = mcp_proxy.generated()
        for method, params in (("initialize", {}), ("tools/call", {"name": callers.BIND_TOOL, "arguments": {"agent": name}})):
            body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
            self.call("POST", "/mcp", body, {"Host": self.host, "Content-Type": "application/json", **mcp_proxy.signed_headers(signer, "POST", "/mcp", body, time.time())})
        return callers.shown(mcp_proxy.public_text(signer))

    def test_the_deck_gets_only_the_name_and_fingerprint_of_a_waiting_binding(self):
        fingerprint = self.asking("Main 2.0")
        _, _, body = self.get("/api/match")
        self.assertEqual(json.loads(body)["bindings"], [{"agent": "Main 2.0", "fingerprint": fingerprint}])

    def test_each_session_that_waits_for_the_passkey_counts_on_the_tasks_badge_until_its_key_is_unbound(self):
        before = self.snapshot()["badges"]["tasks"]
        fingerprints = [self.asking(name) for name in ("Main 2.0", "Stage 2.0")]
        self.assertEqual(self.snapshot()["badges"]["tasks"], before + 2)
        status, _, body = self.post_json(callers.UNBIND_ROUTE, {"fingerprint": fingerprints[0]}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        self.assertEqual(self.snapshot()["badges"]["tasks"], before + 1)

    def test_the_kvb_match_check_waits_then_asks_for_a_radio_only_while_a_listed_card_sees_no_browser(self):
        decision = self.tool("decision_request", QUESTION)["structuredContent"]["id"]
        waits: list[float] = []

        def checked(wanted: str) -> dict:
            with mock.patch.object(match_script, "time", mock.Mock(sleep=waits.append)):
                return json.loads(match_script.visible_card(argparse.Namespace(card=wanted, wait=match_script.SETTLE, port=self.port), MODULES))

        first = checked(decision)
        self.assertEqual({key: first[key] for key in ("listed", "operator_polled_s_ago", "radio")}, {"listed": True, "operator_polled_s_ago": None, "radio": True})
        self.watched()
        self.assertEqual((checked(decision)["radio"], checked(UNKNOWN)["radio"]), (False, False))
        self.httpd.hub.match_watch.polled -= match_script.POLL_STALE + 1
        self.assertEqual((checked(decision)["radio"], checked(UNKNOWN)["listed"]), (True, False))
        self.assertEqual(waits, [match_script.SETTLE] * 5)
        self.assertEqual(match_script.parser().parse_args(["visible", decision]).wait, match_script.SETTLE)


if __name__ == "__main__":
    unittest.main()
