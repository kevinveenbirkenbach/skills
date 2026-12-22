from __future__ import annotations

import json
import mmap
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import ASK
from kvb_orchestrator import (
    agentlife,
    ledger,
    receipts,
    records,
    register,
    routing,
    timeline,
    view,
)
from kvb_orchestrator.names import Directory


class Counted:
    """A function that counts its calls."""

    def __init__(self, function: object) -> None:
        self.function = function
        self.calls = 0

    def __call__(self, *args: object, **named: object) -> object:
        self.calls += 1
        return self.function(*args, **named)


class TestReadRows(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "news.jsonl"
        self.parsed = Counted(records.parse_line)
        patched = mock.patch.object(records, "parse_line", self.parsed)
        patched.start()
        self.addCleanup(patched.stop)

    def read(self) -> tuple[list[dict], int]:
        before = self.parsed.calls
        return list(records.read_rows(self.file)), self.parsed.calls - before

    def test_a_file_is_parsed_once_until_it_grows_is_cut_or_is_replaced(self):
        self.file.write_text('{"n": 1}\n{"n": 2}\n', encoding="utf-8")
        self.assertEqual(self.read(), ([{"n": 1}, {"n": 2}], 2))
        self.assertEqual(self.read(), ([{"n": 1}, {"n": 2}], 0))
        with self.file.open("a", encoding="utf-8") as handle:
            handle.write('{"n": 3}\n{"half')
        self.assertEqual(self.read(), ([{"n": 1}, {"n": 2}, {"n": 3}], 4))
        self.assertEqual(self.read()[1], 0)
        self.file.write_text('{"n": 1}\n', encoding="utf-8")
        self.assertEqual(self.read(), ([{"n": 1}], 1))
        other = self.file.with_name("other")
        other.write_text('{"n": 9}\n', encoding="utf-8")
        times = self.file.stat()
        os.utime(other, ns=(times.st_atime_ns, times.st_mtime_ns))
        other.replace(self.file)
        self.assertEqual(self.read(), ([{"n": 9}], 1))

    def test_a_change_that_leaves_the_size_and_the_times_shows_at_the_next_read(self):
        self.file.write_text('{"n": 1}\n', encoding="utf-8")
        with self.file.open("r+b") as handle, mmap.mmap(handle.fileno(), 0) as mapped:
            mapped[6:7] = b"2"
            self.assertEqual(self.read()[0], [{"n": 2}])
            mapped[6:7] = b"3"
            self.assertEqual(self.read(), ([{"n": 3}], 1))

    def test_a_failed_read_is_empty_keeps_nothing_and_is_tried_again(self):
        self.assertEqual(self.read(), ([], 0))
        self.file.write_text('{"n": 1}\n', encoding="utf-8")
        with mock.patch.object(records, "read_bytes", side_effect=OSError("busy")):
            self.assertEqual(self.read(), ([], 0))
        self.assertEqual(self.read(), ([{"n": 1}], 1))
        self.file.write_bytes(b"\xff\n")
        self.assertEqual((self.read(), self.file in records.held_rows.found), (([], 0), False))
        self.file.write_text('{"n": 1}\n', encoding="utf-8")
        self.assertEqual((self.read(), self.file in records.held_rows.found), (([{"n": 1}], 1), True))
        self.file.unlink()
        self.assertEqual((self.read(), self.file in records.held_rows.found), (([], 0), False))
        self.file.write_text('{"n": 1}\n', encoding="utf-8")
        linked = self.file.with_name("linked")
        linked.symlink_to(self.file)
        self.assertEqual(list(records.read_rows(linked)), records.read_jsonl(linked))

    def test_a_file_that_grows_while_it_is_read_is_read_again(self):
        self.file.write_text('{"n": 1}\n', encoding="utf-8")
        whole = records.read_bytes

        def slow(path: Path, limit: int | None) -> bytes:
            data = whole(path, limit)
            with path.open("a", encoding="utf-8") as handle:
                handle.write('{"n": 2}\n')
            return data

        with mock.patch.object(records, "read_bytes", slow):
            self.assertEqual(self.read()[0], [{"n": 1}])
        self.assertEqual(self.read()[0], [{"n": 1}, {"n": 2}])

    def test_only_the_last_files_are_held(self):
        for number in range(records.HELD_FILES + 1):
            file = self.file.with_name(f"{number}.jsonl")
            file.write_text("{}\n", encoding="utf-8")
            records.read_rows(file)
        self.assertLessEqual(len(records.held_rows.found), records.HELD_FILES)


class TestDerived(unittest.TestCase):
    def test_a_result_is_kept_for_the_same_rows_and_the_same_other_objects_alone(self):
        rows, count, other = records.Rows([{"n": 1}]), Counted(len), object()
        self.assertEqual([records.derived(rows, "count", count, other) for _ in range(3)], [1, 1, 1])
        self.assertEqual(count.calls, 1)
        records.derived(rows, "count", count, object())
        records.derived(records.Rows(rows), "count", count, other)
        records.derived(list(rows), "count", count, other)
        records.derived(list(rows), "count", count, other)
        self.assertEqual(count.calls, 5)


class TestLedgerRows(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ledger = ledger.Ledger(Path(tmp.name) / "asks.json")

    def test_rows_stand_until_a_change_and_every_change_shows_in_the_next_ones(self):
        first = self.ledger.add({"status": "pending", "n": 1})["id"]
        second = self.ledger.add({"status": "pending", "n": 2})["id"]
        changes = {
            "note": lambda: self.ledger.note(first, {"n": 3}),
            "change": lambda: self.ledger.change(first, {"n": 4}),
            "decide": lambda: self.ledger.decide(first, {"status": "approved"}),
            "once": lambda: self.ledger.once(second, "marks", "a", 1),
            "add": lambda: self.ledger.add({"status": "pending", "n": 5}),
            "batch": lambda: self.ledger.batch(lambda _rows: None, {second: {"n": 6}}, [{"status": "pending"}]),
            "remove": lambda: self.ledger.remove(first),
            "keep": lambda: self.ledger.keep(lambda record: record["id"] == second),
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                before = self.ledger.rows()
                self.assertIs(self.ledger.rows(), before)
                old = json.dumps(before)
                change()
                self.assertEqual(json.dumps(before), old)
                self.assertEqual({row["id"]: row for row in self.ledger.rows()}, self.ledger.items)
                self.assertEqual(self.ledger.rows(), self.ledger.listed())
                self.assertEqual(self.ledger.pending(), [row for row in self.ledger.listed() if row["status"] == "pending"])

    def test_a_listed_record_is_a_copy_its_reader_may_change(self):
        self.ledger.add({"status": "pending", "n": 1})
        for listing in (self.ledger.listed, self.ledger.pending):
            listing()[0]["n"] = 2
            self.assertEqual(self.ledger.rows()[0]["n"], 1)


class TestStatePasses(HubCase):
    def grown(self, rows: list[dict]) -> None:
        with (self.council / "news.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(self.jsonl(rows))

    def test_the_page_reads_parse_the_news_once_per_change(self):
        now = time.time()
        self.write_council({"news.jsonl": self.jsonl([{"ts": now - number, "from": f"Agent {number}", "to": [], "text": "x"} for number in range(50, 0, -1)])})
        hub, parsed = self.httpd.hub, Counted(records.parse_line)
        with mock.patch.object(records, "parse_line", parsed):
            def reads() -> tuple[int, int]:
                before = parsed.calls
                state = hub.state(now - 60, time.time(), time.time(), 0)
                hub.match_cards()
                hub.events({})
                return len(state["radio"]), parsed.calls - before

            self.assertEqual(reads(), (50, 50))
            self.assertEqual(reads(), (50, 0))
            self.grown([{"ts": now, "from": "New", "to": [], "text": "y"}])
            self.assertEqual(reads(), (51, 51))

    def test_the_routing_log_is_parsed_once_per_change_and_is_empty_without_it(self):
        def session(name: str, is_open: bool) -> str:
            return json.dumps({"kind": "session", "agent": name, "open": is_open, "url": "https://claude.ai/code/session_01abc"}) + "\n"

        log = self.council / routing.DECISIONS
        log.write_text(session("One", True), encoding="utf-8")
        hub, parsed = self.httpd.hub, Counted(routing.routing_lines)
        with mock.patch.object(routing, "routing_lines", parsed):
            self.assertEqual([list(hub.cloud_view()) for _ in range(3)], [["One"]] * 3)
            self.assertEqual(parsed.calls, 1)
            with log.open("a", encoding="utf-8") as handle:
                handle.write(session("Two", True) + session("One", False))
            self.assertEqual((list(hub.cloud_view()), len(hub.routing_decisions()), parsed.calls), (["Two"], 3, 2))
            log.unlink()
            self.assertEqual((hub.cloud_view(), hub.routing_decisions(), log in routing.held_decisions.found), ({}, [], False))

    def test_a_state_asks_each_name_once_and_each_reader_window_once(self):
        now = time.time()
        rows = {f"work/t{number}": {"requirement": f"r{number}", "worker": "Same Worker", "status": "open"} for number in range(40)}
        self.write_council({"rasci.json": json.dumps(rows), "news.jsonl": self.jsonl([{"ts": now - 5, "from": "One", "to": [], "text": "x"}])})
        shown, inline = Counted(register.shown_name), Counted(view.inline)
        with mock.patch.object(register, "shown_name", shown), mock.patch.object(view, "inline", inline):
            register.renamed(rows, Directory([]), now)
            self.assertLessEqual(shown.calls, 2)
            self.httpd.hub.state(now - view.RADIO_WINDOW, now, now, 0)
            self.assertEqual(inline.calls, 1)
            self.httpd.hub.state(now - 5 * view.RADIO_WINDOW, now - 3 * view.RADIO_WINDOW, now, 0)
            self.assertEqual(inline.calls, 3)

    def test_one_reader_pass_over_two_windows_answers_like_a_pass_over_each(self):
        now = time.time()
        day = view.RADIO_WINDOW
        news = records.Rows([{"ts": now - age, "from": "One", "to": [], "class": "broadcast", "text": str(age)} for age in (5 * day, 2 * day, day + 1, day - 1, 3600, 5)])
        hub = self.httpd.hub
        for window in ((now - day, now), (now - 3 * day, now), (now - 3600, now - 60), (now - 6 * day, now - day), (now - 6 * day, now - 3 * day)):
            with self.subTest(window=window):
                self.assertEqual(hub.inlined_twice(news, window, now), (hub.inlined(news, window, now), hub.inlined(news, (now - day, now), now)))

    def test_an_error_in_one_reader_window_leaves_the_other_whole(self):
        now = time.time()
        day = view.RADIO_WINDOW

        def failing(*args: object) -> dict[float, dict]:
            begin, end = args[-2]
            if begin <= now - 7200 <= end:
                raise ValueError("a row nobody can read")
            return {now - 60: {"readers": [], "acks": []}}

        with mock.patch.object(view, "inline", failing):
            self.assertEqual(self.httpd.hub.inlined_twice(records.Rows([]), (now - 3600, now), now), ({now - 60: {"readers": [], "acks": []}}, {}))
            self.assertEqual(self.httpd.hub.inlined_twice(records.Rows([]), (now - day, now), now), ({}, {}))

    def test_signs_of_life_are_read_again_only_for_changed_records_or_names(self):
        epochs = Counted(agentlife.epoch)
        news = records.Rows([{"from": "Radio", "ts": float(number)} for number in range(1, 30)])
        empty = [records.Rows([]) for _ in range(3)]
        names = Directory([])

        def newest(rows: list[dict], directory: Directory) -> dict[str, float]:
            return agentlife.newest(agentlife.Signs({}, rows, *empty, queue=[], changes=[]), directory)

        with mock.patch.object(agentlife, "epoch", epochs):
            first = newest(news, names)
            self.assertEqual((list(first.values()), epochs.calls), ([29.0], 29))
            self.assertEqual((newest(news, names), epochs.calls), (first, 29))
            newest(news, Directory([]))
            self.assertEqual(epochs.calls, 58)
            self.assertEqual(list(newest(records.Rows([*news, {"from": "Radio", "ts": 99.0}]), names).values()), [99.0])

    def test_only_rows_in_the_window_are_asked_for_their_class(self):
        radio = mock.Mock(NEVER=0.0)
        radio.kind = Counted(lambda row: row["class"])
        news = records.Rows([{"ts": float(number), "from": "One", "to": [], "class": "broadcast"} for number in range(1, 101)])
        receipts.readers_and_acks(radio, news, (91.0, 100.0), {}, Directory([]), {})
        self.assertEqual(radio.kind.calls, 10)

    def test_the_newest_row_of_a_kind_is_found_without_a_table_scan(self):
        audit = self.httpd.hub.audit
        audit.extend("ask", "hub", [("a", {}), ("b", {})])
        audit.append("job", "hub", "c", {})
        newest = audit.rows()[-1]["seq"]
        self.assertEqual((audit.last_seq("job"), audit.last_seq("ask"), audit.last_seq("job", newest), audit.last_seq("none")), (newest, newest - 1, 0, 0))
        with audit.reading() as db:
            plan = " ".join(row["detail"] for row in db.execute("EXPLAIN QUERY PLAN SELECT MAX(seq) FROM audit WHERE kind = 'ask' AND seq < 9"))
        self.assertIn("SEARCH", plan)
        self.assertNotIn("SCAN", plan)

    def test_the_state_and_the_deck_copy_no_ledger_that_grows_with_every_day(self):
        self.request("feat: one", "")
        self.create_ask(ASK)
        hub = self.httpd.hub
        grown = {id(getattr(hub, name)): name for name in ("jobs", "reviews", "asks", "decisions", "messages")}
        copied: list[str] = []
        whole = ledger.Ledger.copied

        def counted(store: ledger.Ledger, wanted: object) -> list[dict]:
            if id(store) in grown:
                copied.append(grown[id(store)])
            return whole(store, wanted)

        now = time.time()
        with mock.patch.object(ledger.Ledger, "copied", counted):
            hub.match_cards()
            hub.state(now - 60, now, now, 0)
        self.assertEqual(copied, [])

    def test_the_event_stream_copies_no_ledger_and_checks_each_command_once(self):
        commands = [f"rm -rf build-{number} && sudo reboot" for number in range(3)]
        for command in (*commands, commands[0]):
            self.create_ask({**ASK, "command": command})
        hub, checked = self.httpd.hub, Counted(timeline.signing.warnings)
        timeline.warned.cache_clear()
        with mock.patch.object(timeline.signing, "warnings", checked), mock.patch.object(ledger.Ledger, "copied", side_effect=AssertionError("a whole ledger was copied")) as copied:
            first = [row for row in hub.events({})["events"] if row["kind"] == "ask"]
            self.assertEqual([row for row in hub.events({})["events"] if row["kind"] == "ask"], first)
        self.assertEqual((len(first), checked.calls, copied.call_count), (4, 3, 0))
        self.assertEqual([row["ref"]["warnings"] for row in first], [timeline.signing.warnings(row["text"]) for row in first])
        self.assertTrue(all(row["ref"]["warnings"] for row in first))

    def test_readers_at_the_same_time_get_the_same_rows(self):
        self.create_ask(ASK)
        found: list[object] = []
        threads = [threading.Thread(target=lambda: found.append(self.httpd.hub.asks.rows())) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertTrue(all(rows is found[0] for rows in found))


if __name__ == "__main__":
    unittest.main()
