"""Exercise requirement 282 on a host with the runner user set up: a `make compose-up` Docker job the operator signed in
the hub ends green on kvb-runner's rootless daemon while docker.service is inactive, and this agent shell reaches no
Docker socket.

Environment:
    KVB_RUNNER_E2E_JOB: the hub job id of a signed row
        `kvb-docker-job --repo <git dir> --tree <sha> --commit <sha> -- make compose-up`;
        without it the test is skipped, since only the operator's passkey signs a tree.
    KVB_RUNNER_E2E_MINUTES: how long the job may take, 30 by default.
"""

from __future__ import annotations

import grp
import json
import os
import pwd
import subprocess
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
JOBS = Path.home() / ".local" / "state" / "kvb-orchestrator" / "jobs.json"
RUNNER = "kvb-runner"
ENDED = ("done", "failed", "refused")


def runner_uid() -> int | None:
    try:
        return pwd.getpwnam(RUNNER).pw_uid
    except KeyError:
        return None


@unittest.skipUnless(os.environ.get("KVB_RUNNER_E2E_JOB") and runner_uid() is not None, "no runner user or no signed Docker job named in KVB_RUNNER_E2E_JOB")
class TestRootlessRunnerHost(unittest.TestCase):
    def test_every_root_step_is_done_and_the_agent_shell_reaches_no_docker_socket(self):
        done = subprocess.run(["make", "--no-print-directory", "runner-check"], cwd=REPO_ROOT, capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0, done.stdout)
        states = subprocess.run(["systemctl", "is-active", "docker.service", "docker.socket"], capture_output=True, text=True, check=False).stdout.split()
        self.assertEqual(states, ["inactive", "inactive"])
        docker_gid = grp.getgrnam("docker").gr_gid if "docker" in {group.gr_name for group in grp.getgrall()} else None
        self.assertNotIn(docker_gid, os.getgroups())
        self.assertFalse(os.access(f"/run/user/{runner_uid()}", os.X_OK))

    def test_the_signed_compose_up_job_ends_green_on_the_rootless_daemon(self):
        job_id = os.environ["KVB_RUNNER_E2E_JOB"]
        deadline = time.monotonic() + 60 * float(os.environ.get("KVB_RUNNER_E2E_MINUTES", "30"))
        record: dict = {}
        while time.monotonic() < deadline:
            record = json.loads(JOBS.read_text(encoding="utf-8")).get(job_id, {})
            if record.get("status") in ENDED:
                break
            time.sleep(10)
        self.assertEqual((record.get("status"), record.get("code")), ("done", 0), record.get("output", "")[-2000:])
        self.assertTrue(record["command"].startswith("kvb-docker-job "))
        states = subprocess.run(["systemctl", "is-active", "docker.service"], capture_output=True, text=True, check=False).stdout.strip()
        self.assertEqual(states, "inactive")


if __name__ == "__main__":
    unittest.main()
