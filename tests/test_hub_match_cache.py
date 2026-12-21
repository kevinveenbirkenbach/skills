from __future__ import annotations

import json
import unittest
from unittest import mock

from hub_support import OPTIONS
from kvb_orchestrator import handler
from test_hub_match import MatchCase

QUESTION = {"question": "Ship it?", "options": OPTIONS, "recommended": "Merge now"}
HUNK = "a" * 64
LOUD_POSTS = ("/api/queue/logs", "/api/queue/log/read", "/api/queue/log/tail")


class TestDeckCache(MatchCase):
    def live_ttl(self) -> float:
        return 60.0

    def deck(self) -> dict:
        status, _, body = self.get("/api/match")
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def builds(self) -> mock.MagicMock:
        hub = type(self.httpd.hub)
        patch = mock.patch.object(hub, "match_cards", autospec=True, side_effect=hub.match_cards)
        self.addCleanup(patch.stop)
        return patch.start()

    def marked(self, card: str) -> None:
        for path, payload in (("/api/match/marks", {"card": card, "record": [HUNK], "verdict": "seen", "ask": []}), ("/api/match/opened", {"record": [], "ask": [HUNK]})):
            status, _, body = self.post_json(path, payload, self.guard(self.host))
            self.assertEqual(status, 200, body)

    def test_an_unchanged_deck_is_built_once_and_rebuilt_right_after_a_change(self):
        builds = self.builds()
        first = self.deck()
        self.assertEqual((self.deck(), builds.call_count), (first, 1))
        decision = self.tool("decision_request", QUESTION)["structuredContent"]["id"]
        before = builds.call_count
        after = self.deck()
        self.assertEqual(builds.call_count, before + 1)
        self.assertIn(f"decision:{decision}", [card["id"] for card in after["cards"]])
        self.assertNotIn(f"decision:{decision}", [card["id"] for card in first["cards"]])

    def test_marks_and_opened_writes_keep_the_cached_deck(self):
        decision = self.tool("decision_request", QUESTION)["structuredContent"]["id"]
        first = self.deck()
        builds = self.builds()
        self.marked(f"decision:{decision}")
        self.assertEqual((self.deck(), builds.call_count), (first, 0))

    def test_negative_control_a_zero_ttl_builds_the_deck_on_every_read(self):
        self.httpd.hub.live_state.ttl = 0.0
        builds = self.builds()
        self.deck()
        self.deck()
        self.assertEqual(builds.call_count, 2)

    def test_negative_control_marks_that_void_the_live_state_rebuild_the_deck_per_write(self):
        decision = self.tool("decision_request", QUESTION)["structuredContent"]["id"]
        self.deck()
        builds = self.builds()
        with mock.patch.object(handler, "QUIET_POSTS", LOUD_POSTS):
            self.marked(f"decision:{decision}")
        self.deck()
        self.assertEqual(builds.call_count, 1)


if __name__ == "__main__":
    unittest.main()
