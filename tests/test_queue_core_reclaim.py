from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

from kvb_org_queue.support import _load

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "kvb-org-queue" / "scripts"
HOST = list(range(20))
CFG = {"load_limits": {}, "slot_need_gb": {"quality-high": 15, "test": 15}}


def running(entry_id: str, kind: str, cores: list[int], child: int | None) -> dict:
    return {"id": entry_id, "kind": kind, "status": "active", "cores": cores, "child": child, "aliases": [f"skills: {kind}"]}


def waiting(entry_id: str, kind: str) -> dict:
    return {"id": entry_id, "kind": kind, "status": "waiting", "aliases": [f"skills: {kind}"]}


class TestShrunk(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shrunk = staticmethod(_load(SCRIPTS / "corespan.py").shrunk)

    def test_the_largest_surplus_gives_first_and_no_job_drops_below_its_min(self):
        jobs = [("a", list(range(4)), 2), ("b", list(range(4, 12)), 1), ("c", [12, 13], 2)]
        self.assertEqual(self.shrunk(jobs, 9), {"b": [4], "a": [0, 1]})

    def test_negative_control_nothing_shrinks_while_every_surplus_together_frees_too_few(self):
        self.assertEqual(self.shrunk([("a", list(range(4)), 2), ("c", [12, 13], 2)], 3), {})


class TestClaimed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.queue = _load(SCRIPTS / "queue.py")

    def claimed(self, entries: list[dict], records: list[dict], cfg: dict) -> tuple[list[int], str | None, list]:
        kinds = self.queue.steered({}, records, cfg["load_limits"])
        mine = entries[-1]
        with mock.patch.object(self.queue.cores, "online", return_value=HOST):
            budget = self.queue.budget_of(cfg, kinds, HOST)
            return self.queue.claimed(cfg, entries, mine, {e["id"]: e.get("verdict") for e in entries[:-1]}, budget)

    def test_a_gate_first_in_line_shrinks_a_test_job_at_8_and_starts_on_its_floor(self):
        entries = [running("t", "test", list(range(8)), 4242), waiting("q", "quality-high")]
        given, reason, shrunk = self.claimed(entries, [], CFG)
        self.assertEqual([given, reason, shrunk, entries[0]["cores"]], [list(range(5, 17)), None, [(4242, list(range(8)), list(range(5)))], list(range(5))])

    def test_negative_control_a_gate_behind_a_waiting_job_shrinks_nothing(self):
        entries = [running("t", "test", list(range(8)), 4242), waiting("g", "quality-high"), waiting("q", "quality-high")]
        given, _, shrunk = self.claimed(entries, [], CFG)
        self.assertEqual([given, shrunk, entries[0]["cores"]], [[], [], list(range(8))])

    def test_a_gate_behind_a_job_that_waits_on_ram_shrinks_a_test_job(self):
        ahead = {**waiting("g", "quality-high"), "verdict": "would reach 95 % RAM > target 90 %"}
        entries = [running("t", "test", list(range(8)), 4242), ahead, waiting("q", "quality-high")]
        given, _, shrunk = self.claimed(entries, [], CFG)
        self.assertEqual([given, shrunk], [list(range(5, 17)), [(4242, list(range(8)), list(range(5)))]])

    def test_negative_control_a_gate_behind_a_job_that_waits_on_cores_shrinks_nothing(self):
        for told in ({"verdict": "would reach 95 % RAM > target 90 %", "reason": "needs 12 free cores, 9 of the 17 budget cores are free"}, {"verdict": None, "reason": "settles: the last grant was 2 s ago"}):
            with self.subTest(told=told):
                entries = [running("t", "test", list(range(8)), 4242), {**waiting("g", "quality-high"), **told}, waiting("q", "quality-high")]
                self.assertEqual(self.claimed(entries, [], CFG)[2], [])

    def test_free_cores_stay_for_a_ready_gate_ahead_until_it_takes_them(self):
        gate = {**waiting("g", "quality-high"), "reason": "settles: the last grant was 2 s ago"}
        entries = [running("t", "test", list(range(12)), 4242), {**gate, "verdict": None}, waiting("s", "test")]
        given, reason, shrunk = self.claimed(entries, [], CFG)
        self.assertFalse(given or shrunk)
        self.assertIn("kept for the floor of a job ahead", reason)
        entries[1]["verdict"] = "would reach 95 % RAM > target 90 %"
        self.assertTrue(set(self.claimed(entries, [], CFG)[0]).isdisjoint(range(12)))
        self.assertTrue(self.claimed(entries, [], CFG)[0])

    def test_negative_control_a_gate_whose_floor_is_the_whole_budget_shrinks_nothing_behind_a_waiting_job(self):
        entries = [running("t", "test", list(range(8)), 4242), waiting("g", "test"), waiting("q", "quality-high")]
        given, _, shrunk = self.claimed(entries, [], {**CFG, "load_limits": {"core_ceiling": 60}})
        self.assertEqual([given, shrunk, entries[0]["cores"]], [[], [], list(range(8))])

    def test_negative_control_a_job_at_its_own_min_keeps_its_cores(self):
        record = {"id": "o1", "scope": "test", "repository": None, "job": "t", "field": "cores_min", "value": 8, "expires": None}
        entries = [running("t", "test", list(range(8)), 4242), waiting("q", "quality-high")]
        given, reason, shrunk = self.claimed(entries, [record], CFG)
        self.assertEqual([given, reason, shrunk, entries[0]["cores"]], [[], "needs 12 free cores, 9 of the 17 budget cores are free", [], list(range(8))])

    def test_eight_operator_rows_keep_neither_a_gate_nor_the_test_behind_it_waiting(self):
        for kind, starts in (("operator", True), ("review", False)):
            with self.subTest(kind=kind):
                rows = [running(f"o{at}", kind, [2 * at, 2 * at + 1], 4000 + at) for at in range(8)]
                gate, test = waiting("g", "quality-high"), waiting("s", "test")
                given = self.claimed([*rows, gate], [], CFG)[0]
                self.assertEqual(len(given) >= 12, starts)
                if starts:
                    gate.update(status="active", cores=given, child=5000)
                behind = self.claimed([*rows, gate, test], [], CFG)[0]
                self.assertEqual([bool(behind), set(behind) & set(given)], [starts, set()])

    def test_a_job_whose_command_has_not_started_gives_no_core_back(self):
        entries = [running("t", "test", list(range(8)), None), waiting("q", "quality-high")]
        self.assertEqual(self.claimed(entries, [], CFG)[2], [])


if __name__ == "__main__":
    unittest.main()
