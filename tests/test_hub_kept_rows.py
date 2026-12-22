from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from kvb_orchestrator import (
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

if __name__ == "__main__":
    unittest.main()
