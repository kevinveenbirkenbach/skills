from __future__ import annotations

import unittest

from kvb_org_queue.support import HISTORY, NOW, QUEUE, _load, history_row

DAY = 86400
OWN = "repo: make test"
FEW = "repo: make build"


def rows() -> list[dict]:
    """Returns:
        Five runs of OWN (median 12 min), three of FEW (median 6 min), five
        deploys of another command (20 min), a hung run and one outside the
        window; every kept run has a median of 13 min.
    """
    own = [history_row(n, signature=OWN, minutes=float(10 + n)) for n in range(5)]
    few = [history_row(10 + n, kind="build", signature=FEW, minutes=float(4 + 2 * n)) for n in range(3)]
    deploys = [history_row(20 + n, kind="deploy", signature="repo: make deploy", minutes=20.0) for n in range(5)]
    hung = history_row(30, signature=OWN, minutes=999.0, hung={"still_min": 30})
    old = history_row(31, signature=OWN, minutes=999.0, end=NOW - 31 * DAY)
    return [*own, *few, *deploys, hung, old]


def entry(entry_id: str, kind: str, signature: str, status: str, enqueued: float, granted: float | None) -> dict:
    return {"id": entry_id, "kind": kind, "status": status, "enqueued": enqueued, "granted": granted, "aliases": [signature], "workdir": "/w", "cmd": "true"}


class TestEtaStepDown(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.history = _load(HISTORY)
        cls.queue = _load(QUEUE)
        cls.found = cls.history.durations(rows(), NOW)

    def test_the_eta_steps_down_from_its_own_runs_to_its_kind_to_every_finished_job(self):
        expected = self.history.expected
        self.assertEqual(expected(self.found, "test", (OWN,)), (12.0, "own"))
        self.assertEqual(expected(self.found, "build", (FEW,)), (6.0, "own-few"))
        self.assertEqual(expected(self.found, "deploy", ("repo: make deploy-x",)), (20.0, "kind"))
        self.assertEqual(expected(self.found, "gate", ("repo: make gate",)), (13.0, "all"))
        self.assertEqual(expected(self.found, "test", ("repo: pytest files=1", OWN)), (12.0, "own"))
        self.assertEqual(expected(self.history.durations([], NOW), "test", (OWN,)), (None, None))

    def test_negative_control_without_the_step_down_a_command_with_three_runs_has_no_eta(self):
        signatures, _ = self.history.learn(rows(), NOW, {"load_limits": {"cpu_percent": 95, "mem_percent": 85}})
        running = [(("build", (FEW,)), NOW - 60)]
        self.assertIsNone(self.history.eta(signatures, running, [], NOW))
        stepped = self.history.eta_by(lambda key: self.history.expected(self.found, *key)[0], running, [], NOW)
        self.assertAlmostEqual(stepped, 5.0)

    def test_each_job_gets_its_times_start_eta_run_and_source_from_fixed_timestamps(self):
        entries = [
            entry("test-1", "test", OWN, "active", NOW - 400, NOW - 300),
            entry("build-2", "build", FEW, "waiting", NOW - 100, None),
            entry("gate-3", "gate", "repo: make gate", "waiting", NOW - 50, None),
        ]
        timed = self.queue.timing_of(entries, ["build-2", "gate-3"], self.found, NOW)
        self.assertEqual(timed, {
            "test-1": {"enqueued": NOW - 400, "granted": NOW - 300, "start_eta_s": None, "run_s": 720, "eta_source": "own"},
            "build-2": {"enqueued": NOW - 100, "granted": None, "start_eta_s": 420, "run_s": 360, "eta_source": "own-few"},
            "gate-3": {"enqueued": NOW - 50, "granted": None, "start_eta_s": 780, "run_s": 780, "eta_source": "all"},
        })

    def test_a_job_without_any_history_has_no_run_and_no_source_and_a_job_behind_it_no_start(self):
        empty = self.history.durations([], NOW)
        entries = [entry("a-1", "test", OWN, "waiting", NOW - 10, None), entry("b-2", "test", OWN, "waiting", NOW - 5, None)]
        timed = self.queue.timing_of(entries, ["a-1", "b-2"], empty, NOW)
        self.assertEqual([(t["start_eta_s"], t["run_s"], t["eta_source"]) for t in timed.values()], [(0, None, None), (None, None, None)])


if __name__ == "__main__":
    unittest.main()
