from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

from kvb_orchestrator import crons, queue_order, resources
from kvb_orchestrator.records import epoch, parse_line, read_regular
from test_hub_queue_controls import LEARNED
from test_hub_queue_overlay import ROWS, calls, fake_queue

QUEUE = """import pathlib
import sys
import time

here = pathlib.Path(__file__)
with here.with_suffix(".calls").open("a", encoding="utf-8") as calls:
    calls.write(" ".join(sys.argv[1:]) + "\\n")
if here.with_name("slow").exists():
    time.sleep(2)
if sys.argv[1:] == ["learned", "--json"]:
    sys.stdout.write(here.with_name("learned.json").read_text(encoding="utf-8"))
elif sys.argv[1:] == ["list", "--json"]:
    sys.stdout.write(here.with_name("rows.json").read_text(encoding="utf-8"))
else:
    sys.exit(2)
"""
QUICK = 1.5
SPANS = ((0, 1e10, 0), (150, 260, 0), (150, 260, 3600), (999, 1000, 0), (0, 120, 50))


def full_rows(path: Path, begin: float, end: float, width: float) -> list[dict]:
    """Returns:
        rows_between() as it read before its index: the whole file parsed.
    """
    try:
        lines = read_regular(path, resources.FILE_LIMIT).splitlines()
    except (OSError, ValueError):
        return []
    found = []
    for row in map(parse_line, lines):
        t = None if row is None else epoch(row.get("t"))
        if t is None or t > end:
            continue
        own = epoch(row.get("width"))
        if begin <= t + width or (own is not None and begin <= t + own):
            found.append(row)
    return found


def line(t: float, **extra: object) -> bytes:
    return (json.dumps({"t": t, **extra}) + "\n").encode()


class TestIndexedRows(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "samples.jsonl"

    def same(self, data: bytes) -> None:
        with self.path.open("ab") as handle:
            handle.write(data)
        for span in SPANS:
            with self.subTest(span=span, size=self.path.stat().st_size):
                self.assertEqual(resources.rows_between(self.path, *span), full_rows(self.path, *span))

    def rewrite(self, data: bytes) -> None:
        self.path.write_bytes(b"")
        self.same(data)

    def test_every_read_returns_the_rows_of_a_whole_parse_through_appends_rewrites_and_bad_bytes(self):
        self.same(line(100) + line(300, width=900) + b"not json\n\n[1]\n" + line(200) + b'{"t": 250}\r{"t": 251}\n')
        self.same(b'{"t": 260, "cut')
        self.same(b'": 1}\n' + line(5, width=86400))
        self.same(line(270, cpu="\u00e9") + b'{"t": 280}')
        self.same(b"\xc3")
        self.same(b"\xa9\n")
        self.rewrite(line(110) + line(120))
        self.rewrite(line(130) + line(140))
        self.same(b"\xff\n" + line(150))
        replacement = self.path.with_name("replacement")
        replacement.write_bytes(line(160) + line(255, width=10))
        os.replace(replacement, self.path)
        self.same(line(990))
        self.rewrite(line(170))
        self.path.unlink()
        self.assertEqual(resources.rows_between(self.path, 0, 1e10, 0), [])

    def test_a_read_after_an_append_parses_only_the_new_line_and_the_rows_it_returns(self):
        self.path.write_bytes(b"".join(line(t) for t in range(1, 401)))
        resources.rows_between(self.path, 399, 1e10, 0)
        with self.path.open("ab") as handle:
            handle.write(line(401))
        with unittest.mock.patch.object(resources, "parse_line", wraps=resources.parse_line) as parsed:
            rows = resources.rows_between(self.path, 399, 1e10, 0)
        self.assertEqual([row["t"] for row in rows], [399, 400, 401])
        self.assertLessEqual(parsed.call_count, 4)


class TestTailHistory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "queue-history.jsonl"
        self.history = crons.History(self.path)

    def same(self, data: bytes, ns: int) -> None:
        with self.path.open("ab") as handle:
            handle.write(data)
        os.utime(self.path, ns=(ns, ns))
        self.assertEqual(self.history.rows(), crons.queue_live.read_history(self.path))

    def test_the_rows_equal_a_whole_read_through_appends_cut_lines_rewrites_and_bad_bytes(self):
        self.same(b'{"id": "a-1"}\nbad\n[2]\n{"id": "a-2"}\r{"id": "a-3"}\n', 1)
        self.same(b'{"id": "a-4", "cu', 2)
        self.same(b't": "\xc3', 3)
        self.same(b'\xa9"}\n\xff\n{"id": "a-5"}\n', 4)
        self.path.write_bytes(b'{"id": "b-1"}\n{"id": "b-2"}\n{"id": "b-3"}\n{"id": "b-4"}\n{"id": "b-5"}\n')
        self.same(b"", 5)
        self.path.write_bytes(b'{"id": "c-1"}\n{"id": "c-2"}\n{"id": "c-3"}\n{"id": "c-4"}\n{"id": "c-5"}\n')
        self.same(b"", 6)
        self.path.write_bytes(b'{"id": "d-1"}\n')
        self.same(b'{"id": "d-2"}\n', 7)

    def test_an_append_parses_only_the_appended_bytes_and_keeps_the_rows_before(self):
        self.path.write_bytes(b"".join(f'{{"id": "a-{n}"}}\n'.encode() for n in range(500)))
        before = self.history.rows()
        appended = b'{"id": "b-1"}\n'
        with self.path.open("ab") as handle:
            handle.write(appended)
        with unittest.mock.patch.object(crons.queue_live, "history_rows", wraps=crons.queue_live.history_rows) as parsed:
            rows = self.history.rows()
        self.assertEqual(sum(len(call.args[0]) for call in parsed.call_args_list), len(appended))
        self.assertEqual(rows, [*before, {"id": "b-1"}])
        self.assertIsNot(rows, before)


class TestRevalidatedQueue(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        script = fake_queue(base / "skills", QUEUE, ROWS)
        (script.parent / "learned.json").write_text(json.dumps(LEARNED), encoding="utf-8")
        self.order = queue_order.QueueOrder(script=script, council=base, home=base)
        self.addCleanup(self.join)

    def join(self) -> None:
        for thread in (self.order.learned_refresh, self.order.order_refresh):
            if thread is not None:
                thread.join()

    def slow(self, name: str, data: object) -> None:
        (self.order.script.parent / name).write_text(json.dumps(data), encoding="utf-8")
        (self.order.script.parent / "slow").touch()

    def test_an_old_learned_view_comes_at_once_while_one_background_run_reads_the_next(self):
        first = self.order.learned(1000.0)
        changed = {**LEARNED, "budget_percent": {"ram": 50, "cpu": 100}}
        self.slow("learned.json", changed)
        started = time.monotonic()
        self.assertIs(self.order.learned(1000.0 + queue_order.LEARNED_SECONDS), first)
        self.assertIs(self.order.learned(1000.0 + queue_order.LEARNED_SECONDS + 1), first)
        self.assertLess(time.monotonic() - started, QUICK)
        self.join()
        self.assertEqual(self.order.learned(1000.0 + queue_order.LEARNED_SECONDS + 2)["learned"]["budget_percent"], changed["budget_percent"])
        self.assertEqual(len(calls(self.order.script)), 4)

    def test_old_queue_rows_come_at_once_for_a_new_window_or_new_live_ids_and_stale_waits_for_its_run(self):
        one, two = frozenset({"q-1"}), frozenset({"q-1", "q-2"})
        rows = self.order.get
        self.assertEqual(rows(one, 1000.0), ROWS)
        self.slow("rows.json", ROWS[:1])
        started = time.monotonic()
        self.assertEqual(rows(one, 1000.0 + queue_order.ORDER_SECONDS), ROWS)
        self.assertEqual(rows(two, 1000.0 + queue_order.ORDER_SECONDS), ROWS)
        self.assertLess(time.monotonic() - started, QUICK)
        self.join()
        self.assertEqual(rows(one, 1000.0 + queue_order.ORDER_SECONDS), ROWS[:1])
        (self.order.script.parent / "slow").unlink()
        (self.order.script.parent / "rows.json").write_text(json.dumps(ROWS[1:]), encoding="utf-8")
        self.order.stale()
        self.assertEqual(rows(one, 1000.0 + queue_order.ORDER_SECONDS), ROWS[1:])


if __name__ == "__main__":
    unittest.main()
