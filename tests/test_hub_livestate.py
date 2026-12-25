from __future__ import annotations

import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler
from unittest import mock

import hub_support  # noqa: F401
from hub_case import HubCase
from kvb_orchestrator import livestate
from kvb_orchestrator.livestate import LiveState

READERS = 12


def counting(pause: float) -> tuple[list[int], object]:
    calls: list[int] = []

    def build() -> dict:
        calls.append(1)
        time.sleep(pause)
        return {"build": len(calls)}

    return calls, build


class TestLiveState(unittest.TestCase):
    def test_callers_arriving_during_a_build_wait_for_it_and_share_it(self):
        live = LiveState(60.0)
        calls, build = counting(0.3)
        results: list[dict] = []
        threads = [threading.Thread(target=lambda: results.append(live.shared("live", build))) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(5)
        self.assertEqual((len(calls), len(results)), (1, 4))
        self.assertTrue(all(result is results[0] for result in results))

    def test_another_key_that_ends_first_starts_no_second_build_beside_a_running_one(self):
        live = LiveState(60.0)
        calls: list[int] = []
        running, go = threading.Event(), threading.Event()

        def slow() -> dict:
            calls.append(1)
            running.set()
            go.wait(5)
            return {}

        readers = [threading.Thread(target=live.shared, args=("deck", slow)) for _ in range(2)]
        readers[0].start()
        self.assertTrue(running.wait(5))
        live.shared("state", dict)
        readers[1].start()
        time.sleep(0.1)
        go.set()
        for reader in readers:
            reader.join(5)
        self.assertEqual(len(calls), 1)

    def test_a_zero_ttl_rebuilds_and_other_keys_build_on_their_own(self):
        live = LiveState(0.0)
        calls, build = counting(0.0)
        live.shared("live", build)
        live.shared("live", build)
        live.shared("track", build)
        self.assertEqual(len(calls), 3)

    def test_invalidate_ends_the_shared_build_at_once(self):
        live = LiveState(60.0)
        _, build = counting(0.0)
        first = live.shared("live", build)
        self.assertIs(live.shared("live", build), first)
        live.invalidate()
        self.assertEqual(live.shared("live", build), {"build": 2})

    def test_a_build_overtaken_by_invalidate_is_not_served_again(self):
        live = LiveState(60.0)
        started = threading.Event()

        def slow() -> dict:
            started.set()
            time.sleep(0.2)
            return {"stale": True}

        thread = threading.Thread(target=lambda: live.shared("live", slow))
        thread.start()
        started.wait(5)
        live.invalidate()
        thread.join(5)
        self.assertEqual(live.shared("live", lambda: {"stale": False}), {"stale": False})

    def test_it_is_busy_for_a_while_after_a_caller_waited_too_long(self):
        live = LiveState(60.0)
        with mock.patch.object(livestate, "LATE_AFTER", 0.05):
            live.shared("live", dict)
            self.assertFalse(live.busy())
            live.invalidate()
            live.shared("live", counting(0.1)[1])
            self.assertTrue(live.busy())
            with mock.patch.object(livestate, "LATE_FOR", 0.0):
                self.assertFalse(live.busy())

    def test_readers_waiting_through_one_post_per_build_share_builds(self):
        live = LiveState(60.0)
        calls: list[int] = []
        together = threading.Barrier(READERS)
        stale: list[tuple[int, dict]] = []

        def build() -> dict:
            calls.append(live.generation)
            time.sleep(0.05)
            live.invalidate()
            return {"generation": calls[-1]}

        def read() -> None:
            together.wait(5)
            known = live.generation
            answer = live.shared("deck", build)
            if answer["generation"] < known:
                stale.append((known, answer))

        threads = [threading.Thread(target=read) for _ in range(READERS)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
        self.assertLess(len(calls), READERS)
        self.assertEqual(stale, [])


class TestLiveStateRoute(HubCase):
    def live_ttl(self) -> float:
        return 60.0

    def test_polls_share_one_state_until_a_post_or_a_window_query(self):
        first = self.snapshot()
        self.assertEqual(self.snapshot()["now"], first["now"])
        status, _, body = self.get(f"/api/state?to={first['now']}")
        self.assertEqual(status, 200, body)
        self.assertGreater(json.loads(body)["now"], first["now"])
        self.post_json("/api/inbox/mark", {}, self.guard(self.host))
        self.assertGreater(self.snapshot()["now"], first["now"])

    def test_a_post_voids_the_shared_state_before_its_answer_leaves(self):
        events: list[str] = []
        live = self.httpd.hub.live_state
        void, answer = live.invalidate, BaseHTTPRequestHandler.send_response

        def voided() -> None:
            events.append("void")
            void()

        def answered(handler: BaseHTTPRequestHandler, *args: object) -> None:
            events.append("answer")
            answer(handler, *args)

        with mock.patch.object(live, "invalidate", voided), mock.patch.object(BaseHTTPRequestHandler, "send_response", answered):
            self.post_json("/api/inbox/mark", {}, self.guard(self.host))
        self.assertEqual(events[:2], ["void", "answer"], events)


if __name__ == "__main__":
    unittest.main()
