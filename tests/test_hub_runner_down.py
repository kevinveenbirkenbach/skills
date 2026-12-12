"""Exercise requirement 157: the hub flags a runner that stopped polling while jobs wait."""

from __future__ import annotations

import json
import time
import unittest

from hub_case import HubCase
from kvb_orchestrator import running

QUEUED = {"status": "queued"}
DONE = {"status": "done"}


class TestRunnerDownRule(unittest.TestCase):
    def test_down_only_with_a_queued_job_and_a_poll_older_than_a_minute(self):
        now = 1_000.0
        cases = [
            ([QUEUED], now - running.RUNNER_STALE - 1, True),
            ([QUEUED], now - running.RUNNER_STALE, False),
            ([QUEUED], now - 5, False),
            ([DONE], now - 3_600, False),
            ([], now - 3_600, False),
        ]
        for jobs, seen, down in cases:
            with self.subTest(jobs=jobs, age=now - seen):
                self.assertEqual(running.runner_down(jobs, seen, now), down)


class TestRunnerDownState(HubCase):
    def queue(self, task: str = "operator/push", status: str = "queued") -> dict:
        fields = {"task": task, "command": "true", "directory": "/", "sha256": "", "status": status, "proof": None}
        return self.httpd.hub.jobs.add({**fields, "code": None, "output": "", "created_ts": time.time(), "started": None, "finished": None})

    def test_a_runner_busy_with_a_long_job_is_not_down_while_its_beats_arrive(self):
        busy = self.queue("operator/long", "running")
        self.queue()
        self.httpd.hub.runner_seen.at = time.time() - running.RUNNER_STALE - 5
        self.assertTrue(self.snapshot()["runner_down"])
        beat = json.dumps({"output": "still running\n", "code": None, "refused": False}).encode()
        status, _, _ = self.call("POST", f"/api/runner/{busy['id']}/report", beat, {**self.client(), "Content-Type": "application/json"})
        self.assertEqual(status, 200)
        self.assertFalse(self.snapshot()["runner_down"])

    def test_the_state_says_down_until_the_runner_polls_again(self):
        self.assertFalse(self.snapshot()["runner_down"])
        self.queue()
        self.assertFalse(self.snapshot()["runner_down"])
        self.httpd.hub.runner_seen.at = time.time() - running.RUNNER_STALE - 5
        self.assertTrue(self.snapshot()["runner_down"])
        self.runner_jobs()
        self.assertFalse(self.snapshot()["runner_down"])


if __name__ == "__main__":
    unittest.main()
