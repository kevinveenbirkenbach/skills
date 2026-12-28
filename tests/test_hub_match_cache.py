from __future__ import annotations

import http.client
import json
import threading
from collections.abc import Callable
from unittest import main, mock

from hub_support import ASK, OPTIONS
from kvb_orchestrator import batches, exchange, handler, principaldoor
from test_hub_match import MatchCase
from test_hub_principal_door import DoorCase

QUESTION = {"question": "Ship it?", "options": OPTIONS, "recommended": "Merge now"}
HUNK = "a" * 64
CLOSER = {"closer": "a" * 43}
LOUD_POSTS = ("/api/queue/logs", "/api/queue/log/read", "/api/queue/log/tail")
WAIT = 30


class HeldRequest:
    def __init__(self, case: object, door: type[exchange.Exchange]) -> None:
        """Args:
            case: the test whose hub serves the request.
            door: the handler class that serves it; its thread stands still
                between its answer and the end of its do_ method until
                finish().
        """
        self.go, self.ended = threading.Event(), threading.Event()
        send, close = door.send, door.finish

        def held(handler: exchange.Exchange, *args: object) -> None:
            mutating = handler.command != "GET"
            send(handler, *args)
            if mutating:
                handler.wfile.flush()
                self.go.wait(WAIT)

        def finished(handler: exchange.Exchange) -> None:
            close(handler)
            if handler.command != "GET":
                self.ended.set()

        for patch in (mock.patch.object(door, "send", held), mock.patch.object(door, "finish", finished)):
            patch.start()
            case.addCleanup(patch.stop)
        case.addCleanup(self.go.set)

    def finish(self) -> bool:
        self.go.set()
        return self.ended.wait(WAIT)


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

    def held_deck(self, door: type[exchange.Exchange], change: Callable[[], int]) -> int:
        """Args:
            door: the handler class that serves change.
            change: sends one request that may change state and returns the
                status of its answer.

        Returns:
            How often the deck was built by a client that asks for it once
            the answer is there, while the thread that answered still
            stands before the end of its request, and by the next one.
        """
        self.deck()
        held, builds = HeldRequest(self, door), self.builds()
        self.assertLess(change(), 500)
        self.assertFalse(held.ended.is_set())
        first = self.deck()
        self.assertTrue(held.finish())
        self.assertEqual(self.deck(), first)
        return builds.call_count

    def test_a_deck_read_between_a_posts_answer_and_the_end_of_its_request_is_built_once(self):
        mark = {"kind": "review", "id": "r1", "until": 0, "pinned": True}
        self.assertEqual(self.held_deck(handler.Handler, lambda: self.post_json("/api/inbox/mark", mark, self.guard(self.host))[0]), 1)

    def test_a_deck_read_between_a_patchs_answer_and_the_end_of_its_request_is_built_once(self):
        headers = {**self.guard(self.host), "Content-Type": "application/json"}
        self.assertEqual(self.held_deck(handler.Handler, lambda: self.call("PATCH", "/api/view", b"{}", headers)[0]), 1)

    def test_a_call_that_is_answered_without_a_body_drops_the_deck_before_its_answer(self):
        hub, seen = self.httpd.hub, []
        respond = handler.Handler.send_response

        def noted(served: handler.Handler, *args: object) -> None:
            seen.append((served.command, hub.live_state.generation))
            respond(served, *args)

        before = hub.live_state.generation
        with mock.patch.object(handler.Handler, "send_response", noted):
            status, _, body = self.post_mcp({"jsonrpc": "2.0", "method": "notifications/initialized"}, {})
        self.assertEqual((status, body, seen), (202, b"", [("POST", before + 1)]))

    def test_a_request_that_ends_without_an_answer_still_drops_the_deck_once(self):
        hub = self.httpd.hub
        before = hub.live_state.generation
        held = HeldRequest(self, handler.Handler)
        with mock.patch.object(type(hub), "rpc_session", side_effect=RuntimeError("the call broke off")), mock.patch.object(self.httpd, "handle_error"), self.assertRaises(http.client.RemoteDisconnected):
            self.post_mcp({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}, {})
        self.assertTrue(held.ended.wait(WAIT))
        self.assertEqual(hub.live_state.generation, before + 1)

    def shown(self) -> dict:
        status, _, body = self.get("/api/state")
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def test_an_approval_that_settles_after_its_undo_window_never_shows_open_in_a_cached_answer(self):
        review = self.request("Ship the hub", "")
        entries = [self.entry("review", review, "", "")]
        signed = self.signed(entries, self.pin())
        hub, applying, finish = self.httpd.hub, threading.Event(), threading.Event()
        self.addCleanup(finish.set)
        apply = hub.apply

        def slow(batch: dict) -> None:
            applying.set()
            finish.wait(WAIT)
            apply(batch)

        with mock.patch.object(batches, "UNDO", 0.05), mock.patch.object(type(hub), "apply", side_effect=slow):
            self.assertEqual(self.approve(entries, signed)[0], 202)
            self.assertTrue(applying.wait(WAIT))
            self.assertIn(review, [row["id"] for row in self.shown()["reviews"]])
            generation = hub.live_state.generation
            finish.set()
            self.settle(lambda: hub.live_state.generation > generation)
        self.assertEqual(hub.reviews.get(review)["status"], "approved")
        self.assertNotIn(review, [row["id"] for row in self.shown()["reviews"]])

    def ran(self, session: str) -> dict:
        status, _, body = self.post_json("/api/asks/ran", {"event": "SessionEnd", "session": session, **CLOSER}, self.local())
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def test_a_hook_report_rebuilds_the_deck_only_when_it_closes_a_card(self):
        ask = self.create_ask({**ASK, **CLOSER})
        first = self.deck()
        self.assertIn(f"ask:{ask}", [card["id"] for card in first["cards"]])
        builds = self.builds()
        self.assertEqual(self.ran("another")["asks"], [])
        self.assertEqual((self.deck(), builds.call_count), (first, 0))
        self.assertEqual(self.ran(ASK["session"])["asks"], [ask])
        self.assertNotIn(f"ask:{ask}", [card["id"] for card in self.deck()["cards"]])

    def test_a_hook_report_that_fails_on_the_way_rebuilds_the_deck(self):
        hub = self.httpd.hub
        before = hub.live_state.generation
        with mock.patch.object(type(hub), "closed_dialogs", side_effect=OSError("disk full")), self.assertRaises(OSError):
            hub.ask_ran(b"{}")
        self.assertEqual(hub.live_state.generation, before + 1)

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


class TestDeckCacheBehindTheDoor(DoorCase):
    def live_ttl(self) -> float:
        return 60.0

    def test_a_principals_call_drops_the_shared_builds_once_before_its_answer(self):
        state = self.httpd.hub.live_state
        before = state.generation
        held = HeldRequest(self, principaldoor.PrincipalDoor)
        body, headers = self.signed("/principal/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
        self.assertEqual(self.knock(self.door_port, "POST", "/principal/mcp", body, headers)[0], 200)
        self.assertEqual((state.generation, held.ended.is_set()), (before + 1, False))
        self.assertTrue(held.finish())
        self.assertEqual(state.generation, before + 1)


if __name__ == "__main__":
    main()
