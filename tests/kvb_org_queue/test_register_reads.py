from __future__ import annotations

import argparse
import contextlib
import fcntl
import io
import json
import os
import unittest
import unittest.mock
from pathlib import Path

from kvb_org_queue.support import (
    QUEUE,
    Commands,
    _load,
    everywhere,
    history_row,
    stored,
)


class TestRegisterReads(Commands, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(unittest.mock.patch.dict(os.environ, {"KVB_QUEUE_SYS": str(self.base / "cool-sys")}))
        self.queue = _load(QUEUE)
        self.enterContext(everywhere(self.queue, "HISTORIES", (self.base / "history.jsonl", self.base / "kept.jsonl")))
        me = os.getpid()
        self.write_store([stored(1, "waiting", (me, self.queue.identity(me)), (None, None))])

    def listed(self) -> list[dict]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.queue.cmd_list(argparse.Namespace(json=True, trace=False)), 0)
        return json.loads(out.getvalue())

    def lock_free(self) -> bool:
        with open(self.queue.LOCK, "a", encoding="utf-8") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return False
            fcntl.flock(handle, fcntl.LOCK_UN)
        return True

    def test_one_list_reads_the_merged_register_once(self):
        rasci = self.queue.sibling("rasci")
        with unittest.mock.patch.object(rasci, "merged", wraps=rasci.merged) as merged:
            rows = self.listed()
        self.assertEqual([row["id"] for row in rows], ["test-1"])
        self.assertEqual(merged.call_count, 1, merged.call_args_list)

    def test_a_list_learns_and_reads_the_register_while_the_queue_lock_is_free(self):
        rasci = self.queue.sibling("rasci")
        free: list[tuple[str, bool]] = []
        real_learned, real_merged = self.queue.learned, rasci.merged

        def learned(cfg: dict, now: float, patience: float) -> tuple[dict, dict]:
            free.append(("learned", self.lock_free()))
            return real_learned(cfg, now, patience)

        def merged(include_done: bool) -> dict:
            free.append(("merged", self.lock_free()))
            return real_merged(include_done)

        with everywhere(self.queue, "learned", side_effect=learned), unittest.mock.patch.object(rasci, "merged", side_effect=merged):
            self.listed()
        self.assertEqual(free, [("learned", True), ("merged", True)])

    def test_a_register_read_that_raises_falls_back_to_arrival_order_after_the_prune(self):
        rasci = self.queue.sibling("rasci")
        with unittest.mock.patch.object(rasci, "merged", side_effect=RuntimeError("register gone")):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.queue.cmd_list(argparse.Namespace(json=False, trace=False))
        self.assertIn("register gone", out.getvalue())
        self.assertEqual([e["id"] for e in self.entries()], ["test-1"])


class TestHistoryMirror(Commands, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.queue = _load(QUEUE)
        self.kept_file = self.base / "kept" / "queue-history.jsonl"
        self.rows = [history_row(seq) for seq in range(3)]

    def read_paths(self) -> tuple[list[tuple[Path, ...]], list[dict]]:
        self.queue.ROWS.clear()
        history = self.queue.history
        with (
            everywhere(self.queue, "HISTORIES", (self.history_file, self.kept_file)),
            unittest.mock.patch.object(history, "read", wraps=history.read) as read,
        ):
            rows = self.queue.history_rows()
        return [tuple(call.args[0]) for call in read.call_args_list], rows

    def test_a_fully_mirrored_kept_copy_is_not_parsed_and_the_rows_stay_the_same(self):
        self.write_history(self.history_file, [*self.rows, history_row(9)])
        self.write_history(self.kept_file, self.rows)
        paths, rows = self.read_paths()
        self.assertEqual(paths, [(self.history_file,)])
        self.assertEqual(rows, self.queue.history.read((self.history_file, self.kept_file)))

    def test_a_kept_copy_with_rows_the_root_lost_or_a_cut_line_is_still_merged(self):
        self.write_history(self.history_file, self.rows[1:])
        for kept in (self.rows, self.rows[1:]):
            with self.subTest(kept=len(kept)):
                self.write_history(self.kept_file, kept)
                if len(kept) == 2:
                    self.kept_file.write_bytes(self.kept_file.read_bytes().rstrip(b"\n"))
                paths, rows = self.read_paths()
                self.assertEqual(paths, [(self.history_file, self.kept_file)])
                self.assertEqual(rows, self.queue.history.read((self.history_file, self.kept_file)))

    def test_a_missing_root_history_reads_the_kept_copy(self):
        self.write_history(self.kept_file, self.rows)
        paths, rows = self.read_paths()
        self.assertEqual(paths, [(self.history_file, self.kept_file)])
        self.assertEqual([row["id"] for row in rows], ["r0", "r1", "r2"])


if __name__ == "__main__":
    unittest.main()
