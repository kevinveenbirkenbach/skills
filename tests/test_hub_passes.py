from __future__ import annotations

import json
import time
from collections.abc import Iterator
from unittest import TestCase, main, mock

from hub_case import HubCase
from hub_support import ASK
from kvb_orchestrator import council, flowtime, register, routing, timeline
from kvb_orchestrator.ledger import LAPSE_WINDOW, Shelf
from kvb_orchestrator.names import Directory

DAY = 86400
SESSION = "1" * 8 + "-1111-4111-8111-" + "1" * 12


class TestNames(TestCase):
    def test_a_name_many_tasks_carry_is_resolved_once_per_pin(self):
        directory = Directory([{"session": SESSION, "name": "One", "first_seen": 1.0, "source": "claim"}, {"session": SESSION, "name": "First", "first_seen": 5.0, "source": "claim"}])
        tasks = {f"work/{number}": {"worker": "One", "roles": {"One": "R", "Two": "A"}, "sessions": {"One": SESSION} if number % 2 else {}} for number in range(20)}
        with mock.patch.object(register, "shown_name", wraps=register.shown_name) as resolved:
            found = register.renamed(tasks, directory, 9.0)
        self.assertEqual({(row["worker"], *row["roles"]) for row in found.values()}, {("First", "First", "Two")})
        self.assertEqual(sorted(call.args[0] for call in resolved.call_args_list), ["One", "One", "Two"])


class TestQueueRows(HubCase):
    def rows(self, now: float) -> list[dict]:
        return [{"id": f"q{number}", "kind": "test", "name": "One", "workdir": "/repo/one", "enqueued": now - age, "start": now - age + 5, "end": now - age + 65} for number, age in enumerate((9 * DAY, 5 * DAY, 300, 200))]

    def test_a_grant_looks_for_its_holder_only_when_it_started_in_the_window(self):
        now = time.time()
        claims, tasks = [{"office": "work/one", "agent": "One"}], {"work/one": {"workdir": "/repo/one/"}}
        with mock.patch.object(council, "home", wraps=council.home) as looked:
            found = council.grants(self.rows(now), (now - 3600, now), claims, tasks)
        self.assertEqual(([grant["id"] for grant in found], looked.call_count), (["q2", "q3"], 2))

    def test_the_queue_clock_measures_only_the_jobs_that_ended_today(self):
        now = time.time()
        self.write_council({"queue-history.jsonl": self.jsonl(self.rows(now))})
        hub = self.httpd.hub
        with mock.patch.object(flowtime, "day_start", return_value=now - 1000), mock.patch.object(flowtime, "record", wraps=flowtime.record) as measured:
            self.assertEqual(hub.flow_today(now)["n"], 2)
            self.assertEqual(measured.call_count, 2)
        with mock.patch.object(flowtime, "day_start", return_value=now):
            self.assertIsNone(hub.flow_today(now))


class TestWarnings(HubCase):
    def test_an_event_stream_judges_a_command_it_judged_before_not_again(self):
        self.create_ask({**ASK, "command": "sudo rm -rf /var/cache/passes"})
        timeline.warned.cache_clear()
        with mock.patch.object(timeline.signing, "warnings", wraps=timeline.signing.warnings) as judged:
            shown = [[row["ref"]["warnings"] for row in self.httpd.hub.events({})["events"] if row["kind"] == "ask"] for _ in range(2)]
        self.assertEqual((shown[0], judged.call_count), (shown[1], 1))
        self.assertTrue(shown[0][0])


class TestRoutingLog(HubCase):
    def session(self, number: int) -> dict:
        return {"kind": "session", "agent": "Skills session", "open": True, "url": f"https://claude.ai/code/session_{number:02}abc"}

    def test_an_unchanged_routing_log_is_parsed_once_and_a_grown_one_again(self):
        hub, log = self.httpd.hub, self.council / routing.DECISIONS
        routing.tail_rows.cache_clear()
        log.write_text(self.jsonl([{"kind": "decision", "task": "t1"}, self.session(1)]), encoding="utf-8")
        with mock.patch.object(routing.json, "loads", wraps=json.loads) as parsed:
            first = [(hub.cloud_view(), hub.routing_decisions()) for _ in range(3)]
            self.assertEqual(parsed.call_count, 2)
        self.assertEqual(first[0], ({"Skills": self.session(1)["url"]}, [{"kind": "decision", "task": "t1"}, self.session(1)]))
        with log.open("a", encoding="utf-8") as handle:
            handle.write(self.jsonl([self.session(2)]))
        self.assertEqual(hub.cloud_view(), {"Skills": self.session(2)["url"]})
        log.unlink()
        self.assertEqual((hub.cloud_view(), hub.routing_decisions()), ({}, []))


class Walked(list):
    walks = 0

    def __iter__(self) -> Iterator[dict]:
        self.walks += 1
        return super().__iter__()


class TestWaiting(TestCase):
    def shelf(self, times: tuple[float | None, ...]) -> Shelf:
        rows = [{"id": str(number), "created": f"{number:04}", "status": "pending", **({} if expires is None else {"expires": expires})} for number, expires in enumerate(times)]
        return Shelf({row["id"]: row for row in [*rows, {"id": "done", "created": "", "status": "allowed", "expires": 9e9}]})

    def test_a_card_leaves_once_its_time_ran_out_longer_ago_than_the_window_whatever_was_asked_before(self):
        shelf = self.shelf((100.0, 200.0, 200.0, None, 300.5, 250.0))
        moments = [LAPSE_WINDOW + since for since in (0.0, 100.0, 100.5, 250.0, 199.0, 200.0, 200.5, 1e6, 300.5, 301.0, 0.0, 250.5)]
        for now in moments:
            with self.subTest(now=now):
                self.assertEqual(shelf.waiting(now), [row for row in shelf.pending if "expires" not in row or now - LAPSE_WINDOW <= row["expires"]])

    def test_the_cards_that_left_are_not_looked_at_again_until_the_next_one_leaves(self):
        shelf = self.shelf((*(float(number) for number in range(50)), 500.0, 600.0))
        walked = shelf.pending = Walked(shelf.pending)
        self.assertEqual([len(shelf.waiting(LAPSE_WINDOW + since)) for since in (100.0, 499.0, 500.0)], [2, 2, 2])
        self.assertEqual(walked.walks, 2)
        self.assertEqual(len(shelf.waiting(LAPSE_WINDOW + 501.0)), 1)
        self.assertEqual(walked.walks, 4)


if __name__ == "__main__":
    main()
