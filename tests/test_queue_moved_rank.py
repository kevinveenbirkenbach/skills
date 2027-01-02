"""A moved job stays before a job whose profile keeps its rank."""

from __future__ import annotations

import json
import os
import unittest

from kvb_org_queue.support import QUEUE, Commands, _load, everywhere, job, stored

KEEPS = {"name": "Background", "order": "keeps_rank", "admit": "queue", "others": "beside", "ring": {"colour": "#888888", "style": "dotted", "width": 1}}
LEADS = {**KEEPS, "name": "Front", "order": "leads"}


class TestMovedRank(Commands, unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.queue = _load(QUEUE)
        self.cfg["slot_limits"]["test"] = 0
        self.cfg["priority_profiles"] = [KEEPS, LEADS]
        self.write_config()
        me = (os.getpid(), self.queue.identity(os.getpid()))
        self.write_store([{**stored(n, "waiting", me, (None, None)), "code": self.queue.CODE} for n in (1, 2, 3)])
        self.told("move", "test-3", "--before", "test-2")

    def told(self, *argv: str) -> str:
        done = self.run_queue(*argv)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def line(self) -> list[tuple[str, str | None]]:
        rows = json.loads(self.told("list", "--json"))
        return [(row["id"], row["moved"]) for row in rows]

    def test_a_start_with_a_profile_that_keeps_the_rank_leaves_the_moved_job_ahead(self) -> None:
        self.told("override", "test-2", "--mode", "Background")
        self.assertEqual(self.line(), [("test-1", None), ("test-3", "test-2"), ("test-2", None)])
        moved = next(row for row in json.loads(self.told("list", "--json")) if row["id"] == "test-3")
        self.assertIn("moved before test-2", moved["trace"])

    def test_a_start_with_a_profile_that_leads_still_passes_the_moved_job(self) -> None:
        self.told("override", "test-2", "--mode", "Front")
        self.assertEqual(self.line(), [("test-2", None), ("test-1", None), ("test-3", None)])

    def test_a_barrier_on_the_moved_job_holds_the_one_that_keeps_its_rank_behind_it(self) -> None:
        self.told("override", "test-2", "--mode", "Background")
        self.told("barrier", "test-3")
        ahead = next(entry["barrier"]["ahead"] for entry in self.entries() if entry["id"] == "test-3")
        self.assertEqual(ahead, ["test-1"])

    def test_a_barrier_follows_the_priority_ladder_of_the_config(self) -> None:
        self.cfg["priority_ladder"] = [{"step": step, "on": step != "move"} for step in ("jump", "move", "hotfix", "profile", "rank", "agent", "order")]
        self.write_config()
        self.assertEqual([entry_id for entry_id, _ in self.line()], ["test-1", "test-2", "test-3"])
        self.told("barrier", "test-3")
        ahead = next(entry["barrier"]["ahead"] for entry in self.entries() if entry["id"] == "test-3")
        self.assertEqual(ahead, ["test-1", "test-2"])

    def test_the_drain_head_that_keeps_its_rank_stays_behind_the_moved_job(self) -> None:
        moved = job(3, workdir="/c", moved={"before": "j2", "ts": 1.0})
        head = job(2, workdir="/b", override={"mode": "Background", "ts": 2.0, "at": 0})
        line = [job(1, workdir="/a"), moved, head]
        with everywhere(self.queue, "register_view", return_value={}):
            for mode, wanted in ((("normal", None), ["j3", "j2", "j1"]), (("Front", "job"), ["j2", "j1", "j3"])):
                with self.subTest(mode=mode):
                    order = self.queue.promoted(line, "j2", {"j1": ("normal", None), "j2": mode, "j3": ("normal", None)})
                    self.assertEqual([entry["id"] for entry in order], wanted)

    def test_the_ladder_keeps_the_moved_job_ahead_too(self) -> None:
        ladder = [{"step": step, "on": True} for step in ("hotfix", "profile", "move", "rank", "agent", "order")]
        moved = job(3, workdir="/c", moved={"before": "j2", "ts": 1.0})
        line = [job(1, workdir="/a"), job(2, workdir="/b", override={"mode": "Background", "ts": 2.0, "at": 0}), moved]
        with everywhere(self.queue, "register_view", return_value={}):
            order = self.queue.laddered(line, {}, {}, {entry["id"]: ("normal", None) for entry in line}, "fifo", ladder)
        self.assertEqual([entry["id"] for entry in order], ["j1", "j3", "j2"])


if __name__ == "__main__":
    unittest.main()
