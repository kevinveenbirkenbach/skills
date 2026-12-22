from __future__ import annotations

import json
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
    ledger,
    records,
)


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

    def test_a_failed_read_is_empty_and_is_tried_again(self):
        self.assertEqual(self.read(), ([], 0))
        self.file.write_bytes(b"\xff\n")
        self.assertEqual(self.read(), ([], 0))
        with mock.patch.object(records, "read_regular", side_effect=OSError("busy")):
            self.file.write_text('{"n": 1}\n', encoding="utf-8")
            self.assertEqual(self.read(), ([], 0))
        self.assertEqual(self.read(), ([{"n": 1}], 1))
        linked = self.file.with_name("linked")
        linked.symlink_to(self.file)
        self.assertEqual(list(records.read_rows(linked)), records.read_jsonl(linked))

    def test_a_file_that_grows_while_it_is_read_is_read_again(self):
        self.file.write_text('{"n": 1}\n', encoding="utf-8")
        whole = records.read_regular

        def slow(path: Path, limit: int | None) -> str:
            text = whole(path, limit)
            with path.open("a", encoding="utf-8") as handle:
                handle.write('{"n": 2}\n')
            return text

        with mock.patch.object(records, "read_regular", slow):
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
