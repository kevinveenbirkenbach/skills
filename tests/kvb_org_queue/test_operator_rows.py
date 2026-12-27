from __future__ import annotations

import unittest

from kvb_org_queue.support import Passes, job

BAND = {"low": {"ram": 70, "cpu": 100}, "high": {"ram": 90, "cpu": 100}}
OPERATOR_ABSOLUTE = {"kind": "operator", "mode": "absolute"}
SKILLS_ABSOLUTE = {"agent": "Skills", "mode": "absolute"}


class TestOperatorRows(Passes, unittest.TestCase):
    def test_a_running_operator_row_is_no_absolute_job_an_absolute_entry_must_fit_beside(self):
        head = job(2, kind="quality-high", name="Skills", task="work/b")
        shares = {"j1": {"ram": 10, "cpu": 5}, "j2": {"ram": 85, "cpu": 10}}
        rules = [OPERATOR_ABSOLUTE, SKILLS_ABSOLUTE]
        row = job(1, kind="operator", status="active")
        self.assertIsNone(self.decide([row, head], rules=rules, band=BAND, footprints=shares)["j2"])
        absolute = job(1, name="Skills", status="active")
        self.assertIsNotNone(self.decide([absolute, head], rules=rules, band=BAND, footprints=shares)["j2"])

    def test_an_operator_row_neither_holds_nor_waits_in_its_workdir_line_but_keeps_its_stack_line(self):
        for running, waiting in ((job(1, kind="operator", status="active", workdir="/h"), job(2, workdir="/h")),
                                 (job(1, status="active", workdir="/h"), job(2, kind="operator", workdir="/h"))):
            with self.subTest(running=running["kind"], waiting=waiting["kind"]):
                self.assertIsNone(self.decide([running, waiting])["j2"])
        stacked = job(1, kind="operator", status="active", workdir="/s", claims=["/s", "stack:core"])
        self.assertIsNotNone(self.decide([stacked, job(2, workdir="/t", claims=["/t", "stack:core"])])["j2"])

    def test_a_drain_head_beside_only_operator_rows_starts_as_if_alone(self):
        row = job(1, kind="operator", status="active")
        head, later = job(2, kind="quality-high"), job(3, task="work/b")
        for short in ({"ram": 10, "cpu": 69}, {"ram": 60, "cpu": 10}):
            with self.subTest(short=short):
                shares = {"j1": {"ram": 1, "cpu": 1}, "j2": short, "j3": {"ram": 5, "cpu": 10}}
                verdicts = self.decide([row, head, later], footprints=shares, load={"ram": 20.0, "cpu": 40.0}, drain="j2")
                self.assertIsNone(verdicts["j2"])
        heavy = job(1, status="active")
        shares = {"j1": {"ram": 1, "cpu": 1}, "j2": {"ram": 10, "cpu": 69}, "j3": {"ram": 5, "cpu": 10}}
        self.assertIsNotNone(self.decide([heavy, head, later], footprints=shares, load={"ram": 20.0, "cpu": 40.0}, drain="j2")["j2"])


if __name__ == "__main__":
    unittest.main()
