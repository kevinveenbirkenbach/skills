from __future__ import annotations

import json
import threading
import time
import unittest
import unittest.mock

from kvb_org_queue import support as fixtures
from queue_support import Polls

STATE = {"cpu": {"target": 80.0, "at": 5.0}, "ram": {"target": 70.0, "at": 5.0}}


class Writes(fixtures.Commands, unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.queue = fixtures._load(fixtures.QUEUE)

    def written(self, name: str) -> tuple[int, int]:
        """Returns:
            The inode and the modification time of the state file name, one
            of which changes with every write.
        """
        info = (self.root / name).stat()
        return info.st_ino, info.st_mtime_ns


class TestUnchangedFiles(Writes):
    def test_a_store_nobody_changed_is_not_written_again(self) -> None:
        with self.queue.store() as data:
            data["seq"] = 7
        kept = self.written("queue.json")
        with self.queue.store() as data:
            self.assertEqual(data["seq"], 7)
        self.assertEqual(self.written("queue.json"), kept)
        with self.queue.store() as data:
            data["seq"] = 8
        self.assertNotEqual(self.written("queue.json"), kept)
        self.assertEqual(self.queue.read_store()["seq"], 8)

    def test_a_store_that_is_no_text_is_refused_as_one_that_is_no_json(self) -> None:
        codes = []
        for broken in (b"{", b"\xff\xfe{}"):
            (self.root / "queue.json").write_bytes(broken)
            with self.assertRaises(SystemExit) as refused, self.queue.store():
                pass
            codes.append(refused.exception.code)
            self.assertEqual((self.root / "queue.json").read_bytes(), broken)
        self.assertEqual(codes[0], codes[1])

    def test_a_target_that_stands_is_not_written_again(self) -> None:
        self.queue.keep_target(STATE)
        kept = self.written("limits-target.json")
        self.queue.keep_target(json.loads(json.dumps(STATE)))
        self.assertEqual(self.written("limits-target.json"), kept)
        self.queue.keep_target({**STATE, "ram": {"target": 71.0, "at": 6.0}})
        self.assertNotEqual(self.written("limits-target.json"), kept)


class TestPass(Polls, Writes):
    def test_a_pass_on_many_cores_leaves_a_store_the_next_reader_does_not_write_again(self) -> None:
        self.start_polls()
        self.keep({"seq": 2, "entries": [self.stored(1, "active"), self.stored(2, "waiting")]})
        watch, busy = self.queue.watch, {core: float(core) for core in range(12)}
        with unittest.mock.patch.object(watch, "load", return_value=(1.0, 20.0)), unittest.mock.patch.object(watch, "core_busy", return_value=busy):
            self.queue.polled(self.queue.config(), "deploy-2", set(), None)
        kept = self.written("queue.json")
        self.assertEqual(len(self.store()["sample"]["busy"]), 12)
        with self.queue.store():
            pass
        self.assertEqual(self.written("queue.json"), kept)


class TestLoadHistory(Writes):
    LIMIT = 4000
    JOBS = 4
    ROWS = 120

    def lines(self) -> list[dict]:
        return [json.loads(text) for text in (self.root / "load-history.jsonl").read_text(encoding="utf-8").splitlines()]

    def test_jobs_that_log_at_once_keep_the_file_below_its_upper_size_and_lose_no_new_line(self) -> None:
        sizes: list[int] = []

        def job(name: int) -> None:
            for row in range(self.ROWS):
                self.queue.cores.append(self.root, {"job": name, "row": row})
                sizes.append((self.root / "load-history.jsonl").stat().st_size)

        with unittest.mock.patch.object(self.queue.cores, "HISTORY_BYTES", self.LIMIT):
            jobs = [threading.Thread(target=job, args=(name,)) for name in range(self.JOBS)]
            for one in jobs:
                one.start()
            for one in jobs:
                one.join()
        self.assertLess(max(sizes), self.LIMIT + 100)
        kept = self.lines()
        self.assertGreater(len(kept), self.LIMIT // 200)
        for name in range(self.JOBS):
            rows = [line["row"] for line in kept if line["job"] == name]
            self.assertEqual(rows, list(range(self.ROWS))[-len(rows):] if rows else [])

    def test_a_line_logged_while_another_job_cuts_the_file_is_kept(self) -> None:
        cutting, replace = threading.Event(), self.queue.cores.nofollow().replace

        def slow(*args: object) -> None:
            if threading.current_thread() is cuts:
                cutting.set()
                time.sleep(0.3)
            replace(*args)

        with unittest.mock.patch.object(self.queue.cores, "HISTORY_BYTES", 200), unittest.mock.patch.object(self.queue.cores.nofollow(), "replace", slow):
            cuts = threading.Thread(target=self.queue.cores.append, args=(self.root, {"job": "cuts", "row": "x" * 200}))
            cuts.start()
            self.assertTrue(cutting.wait(30))
            self.queue.cores.append(self.root, {"job": "logs", "row": 0})
            cuts.join()
        self.assertIn({"job": "logs", "row": 0}, self.lines())

    def test_a_history_grown_without_a_limit_shrinks_to_its_newest_lines_with_the_next_one(self) -> None:
        old = "".join(json.dumps({"job": "old", "row": row}) + "\n" for row in range(1000))
        (self.root / "load-history.jsonl").write_text(old, encoding="utf-8")
        with unittest.mock.patch.object(self.queue.cores, "HISTORY_BYTES", self.LIMIT):
            self.queue.cores.append(self.root, {"job": "new", "row": 0})
        kept = self.lines()
        self.assertEqual([line["job"] for line in kept[-2:]], ["old", "new"])
        self.assertLessEqual((self.root / "load-history.jsonl").stat().st_size, self.LIMIT // 2)

    def test_a_history_that_is_a_link_is_never_followed_and_the_job_runs_on(self) -> None:
        aim = self.base / "elsewhere"
        aim.write_text("kept\n", encoding="utf-8")
        (self.root / "load-history.jsonl").symlink_to(aim)
        self.queue.cores.append(self.root, {"job": "new", "row": 0})
        self.assertEqual(aim.read_text(encoding="utf-8"), "kept\n")


if __name__ == "__main__":
    unittest.main()
