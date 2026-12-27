from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from docker_support import docker_jobs
from hub_case import HubCase
from hub_support import runner
from stubs import stub

FIRST = "operator/docker-a"
GATE = "gate/main"
SECOND = "operator/docker-b"
RUN_SECONDS = 0.3


class TestDockerJobsQueueWithAGate(HubCase):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.queue_dir = self.base / "queue"
        self.queue_dir.mkdir()
        (self.queue_dir / "line.jsonl").touch()
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.queue = stub("hub/fifo-queue.py", self.base / "skills" / "queue.py")
        self.enterContext(mock.patch.dict(os.environ, {"STUB_QUEUE_DIR": str(self.queue_dir)}))
        self.enterContext(mock.patch.object(runner, "BEAT", 0.05))
        self.host = runner.Host("/bin/sh", operator=None, council=self.council, markers=self.base / "markers", queue=self.queue)
        self.url = runner.hub_api.base_url(self.port)
        self.holds = runner.Rows(runner.HOLDS)
        self.granted: dict[str, tuple[str | None, float]] = {}

    def command(self) -> str:
        return f"kvb-docker-job --repo {self.repo}/.git --tree {'a' * 40} --commit {'b' * 40} -- make compose-up"

    def job(self, task: str) -> str:
        now = time.time()
        fields = {"task": task, "command": self.command(), "directory": str(self.base), "sha256": "", "proof": None, "code": None, "output": "", "created_ts": now, "finished": None,
                  "dismissed": False, "head": "", "session": "sid-1"}
        return self.httpd.hub.jobs.add({**fields, "status": "running", "started": now})["id"]

    def rootless(self, job_id: str, task: str) -> threading.Thread:
        """Returns:
            The started thread of the rootless runner's side of one Docker
            job: it asks the hub until the grant, records when it came, runs
            RUN_SECONDS and reports the end, which ends the job's hold.
        """
        docker = docker_jobs.Docker(workspaces=self.base / "workspaces", policy=self.base / "policy.json", review=dict,
                                    admit=lambda asked, payload: runner.call(self.url, f"/api/runner/{asked}/admit", payload))

        def work() -> None:
            found = docker_jobs.admission({"id": job_id}, docker_jobs.parse(self.command()), docker, lambda _seconds: time.sleep(0.05))
            self.granted[task] = (found, time.time())
            if found is None:
                time.sleep(RUN_SECONDS)
                runner.call(self.url, f"/api/runner/{job_id}/report", {"output": "ok", "code": 0, "refused": False})

        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        return thread

    def line(self) -> list[str]:
        return [json.loads(row)["task"] for row in (self.queue_dir / "line.jsonl").read_text(encoding="utf-8").splitlines()]

    def asked(self) -> list[str]:
        return [entry["id"] for entry in self.httpd.hub.admission_list()["admissions"]]

    def until(self, check: Callable[[], bool], what: str) -> None:
        deadline = time.monotonic() + 30
        while not check():
            self.assertLess(time.monotonic(), deadline, what)
            time.sleep(0.05)

    def test_two_docker_jobs_and_a_gate_run_in_queue_order_and_the_runner_waits_for_its_grant(self):
        first_job = self.job(FIRST)
        first = self.rootless(first_job, FIRST)
        self.until(lambda: self.asked() == [first_job], "the first Docker job asks the hub")
        runner.admit_cycle(self.url, self.host, self.holds)
        self.until(lambda: self.line() == [FIRST], "the operator's runner holds the first slot")
        gate = subprocess.Popen([sys.executable, str(self.queue), "hold", "--kind=test", f"--task={GATE}", "--", sys.executable, "-c", f"import time; time.sleep({RUN_SECONDS})"],
                                stdin=subprocess.DEVNULL)
        self.addCleanup(gate.kill)
        self.until(lambda: self.line() == [FIRST, GATE], "the gate queues behind it")
        second_job = self.job(SECOND)
        second = self.rootless(second_job, SECOND)
        self.until(lambda: self.asked() == [second_job], "the second Docker job asks the hub")
        runner.admit_cycle(self.url, self.host, self.holds)
        self.until(lambda: self.line() == [FIRST, GATE, SECOND], "the second slot queues behind the gate")
        first.join(30)
        second.join(30)
        self.assertEqual(gate.wait(30), 0)
        self.holds.join()
        runs = [json.loads(row) for row in (self.queue_dir / "runs.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(row["kind"], row["task"]) for row in runs if row["event"] == "start"], [("docker", FIRST), ("test", GATE), ("docker", SECOND)])
        gate_end = next(row["at"] for row in runs if row["event"] == "end" and row["task"] == GATE)
        self.assertEqual([self.granted[task][0] for task in (FIRST, SECOND)], [None, None])
        self.assertGreater(self.granted[SECOND][1], gate_end)
        self.assertEqual(self.asked(), [])
        self.assertEqual(sorted(self.httpd.hub.jobs.get(job_id)["status"] for job_id in (first_job, second_job)), ["done", "done"])
