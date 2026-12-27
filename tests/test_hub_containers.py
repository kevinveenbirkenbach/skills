from __future__ import annotations

import json
import time

from hub_case import HubCase
from kvb_orchestrator import jobs
from kvb_orchestrator.containers import CONTAINERS_POST, CONTAINERS_ROUTE

JOB = "0123456789abcdef"
SAMPLE = [
    {"id": "1" * 12, "name": "job-app-1", "image": "postgres:16@sha256:" + "a" * 64, "state": "running", "status": "Up 3 seconds", "job": JOB, "logs": ["ready", "listening on 5432"]},
    {"id": "2" * 12, "name": "other", "image": "busybox", "state": "exited", "status": "Exited (0)", "job": "", "logs": []},
]


class TestContainerView(HubCase):
    def view(self) -> dict:
        status, _, body = self.get(CONTAINERS_ROUTE)
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def test_the_runners_sample_is_served_read_only_and_only_the_runner_posts_it(self):
        self.assertEqual(self.view(), {"at": None, "containers": [], "reported": 0})
        self.assertEqual(self.post_json(CONTAINERS_POST, {"containers": SAMPLE}, self.guard(self.host))[0], 403)
        status, _, body = self.post_json(CONTAINERS_POST, {"containers": SAMPLE}, self.client())
        self.assertEqual((status, json.loads(body)), (200, {"kept": 2}))
        shown = self.view()
        self.assertEqual(shown["containers"], SAMPLE)
        self.assertLessEqual(shown["at"], time.time())

    def test_a_malformed_sample_keeps_the_one_before(self):
        self.post_json(CONTAINERS_POST, {"containers": SAMPLE}, self.client())
        for changed in ({"id": "zz"}, {"job": "../x"}, {"logs": ["\x1b[31mred"]}, {"logs": ["x"] * 41}, {"exec": "sh"}, {"name": "n" * 129}):
            with self.subTest(changed=sorted(changed)):
                status, _, _ = self.post_json(CONTAINERS_POST, {"containers": [{**SAMPLE[0], **changed}]}, self.client())
                self.assertNotEqual(status, 200)
        self.assertNotEqual(self.post_json(CONTAINERS_POST, {"containers": SAMPLE * 13}, self.client())[0], 200)
        self.assertEqual(self.view()["containers"], SAMPLE)

    def test_no_route_starts_stops_or_execs_a_container(self):
        self.post_json(CONTAINERS_POST, {"containers": SAMPLE}, self.client())
        for path in (CONTAINERS_ROUTE, f"{CONTAINERS_ROUTE}/{'1' * 12}/start", f"{CONTAINERS_ROUTE}/{'1' * 12}/stop", f"{CONTAINERS_ROUTE}/{'1' * 12}/exec", f"{CONTAINERS_ROUTE}/{'1' * 12}/logs"):
            with self.subTest(path=path):
                self.assertIn(self.post_json(path, {"cmd": ["sh"]}, self.guard(self.host))[0], (404, 405))
        self.assertEqual(self.view()["containers"], SAMPLE)


class TestRestartScope(HubCase):
    def running(self, command: str) -> dict:
        now = time.time()
        fields = {"task": "operator/x", "command": command, "directory": "/r", "sha256": "", "proof": None, "code": None, "output": "", "created_ts": now, "finished": None, "dismissed": False, "head": ""}
        return self.httpd.hub.jobs.add({**fields, "status": "running", "started": now})

    def restart(self, payload: dict) -> list[str]:
        status, _, body = self.post_json("/api/runner/restart", payload, self.client())
        self.assertEqual(status, 200, body)
        return json.loads(body)["failed"]

    def test_each_runners_restart_fails_only_the_jobs_it_claims(self):
        docker = self.running("kvb-docker-job --repo /r/.git --tree " + "a" * 40 + " --commit " + "b" * 40 + " -- make compose-up")
        plain = self.running("make test")
        self.assertEqual(self.restart({"scope": "docker"}), [docker["id"]])
        self.assertEqual(self.httpd.hub.jobs.get(plain["id"])["status"], "running")
        self.assertEqual(self.restart({}), [plain["id"]])
        self.assertEqual({self.httpd.hub.jobs.get(job["id"])["output"] for job in (docker, plain)}, {jobs.RESTARTED})
        self.assertNotEqual(self.post_json("/api/runner/restart", {"scope": "all"}, self.client())[0], 200)
