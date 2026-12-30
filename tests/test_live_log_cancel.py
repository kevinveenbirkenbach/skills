from __future__ import annotations

import json
import shutil
import subprocess
import time
import unittest
from unittest import mock

from hub_case import HubCase
from hub_support import HUB, bare_proof, key, runner
from kvb_orchestrator.jobcancel import CANCEL_ROUTE, CANCEL_SIGN_ROUTE

TEMPLATES = HUB / "templates"
COMMAND = "make deploy"
TOKEN = "ghp_" + "A1b2C3d4" * 5
SLEEPER = "printf 'begin\\n'; sleep 30"
LINES = r"""
const LiveLog = require(process.argv[1]);
const Ansi = require(process.argv[2]);
console.log(JSON.stringify(LiveLog.lines(process.argv[3], Ansi.parse)));
"""


def back_lines(output: str) -> list[str]:
    """Returns:
        LiveLog.lines() of output: the lines the card's back shows.
    """
    done = subprocess.run(["node", "-e", LINES, str(TEMPLATES / "livelog.js"), str(TEMPLATES / "ansi.js"), output], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


class LiveCase(HubCase):
    def register(self, slug: str, command: str) -> None:
        row = {"title": command, "workdir": str(self.outside), "description": "deploy", "check": "manual", "status": "queued", "roles": {"Operator": "R", "Skills": "A"}}
        self.write_council({"rasci.json": {f"operator/{slug}": row}})

    def queued(self, slug: str, command: str) -> str:
        fields = {"task": f"operator/{slug}", "command": command, "directory": str(self.outside), "sha256": "", "status": "queued", "proof": bare_proof(f"operator/{slug}"), "head": "", "shown": None}
        return self.httpd.hub.jobs.add({**fields, "code": None, "output": "", "created_ts": time.time(), "started": None, "finished": None, "dismissed": False})["id"]

    def runner_post(self, path: str, payload: dict) -> tuple[int, dict]:
        status, _, body = self.call("POST", path, json.dumps(payload).encode(), {**self.client(), "Content-Type": "application/json"})
        return status, json.loads(body) if status < 300 else {}

    def console(self, slug: str) -> dict:
        return next(item for item in self.snapshot()["inbox"] if item["id"] == f"operator/{slug}")["job"]

    def cancel_proof(self, job_id: str, signer) -> dict:
        status, _, body = self.post_json(CANCEL_SIGN_ROUTE, {"id": job_id}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        return signer.proof(json.loads(body)["payload"], self.origin)

    def cancel(self, job_id: str, signed: dict) -> tuple[int, bytes]:
        """Args:
            signed: {} for a body without a proof, else {"proof": ...}.
        """
        status, _, body = self.post_json(CANCEL_ROUTE, {"id": job_id, **signed}, self.guard(self.host))
        return status, body


@unittest.skipUnless(shutil.which("node"), "no node")
class TestLiveLog(LiveCase):
    def test_the_back_follows_the_growing_output_and_masks_a_token(self):
        self.register("deploy", COMMAND)
        job = self.queued("deploy", COMMAND)
        self.assertEqual(self.runner_post(f"/api/runner/{job}/claim", {})[0], 200)
        written: list[str] = []
        for step, line in enumerate(("step one", f"push with {TOKEN}", *(f"line {n}" for n in range(43)))):
            written.append(line)
            if step not in (0, 1, 44):
                continue
            self.assertEqual(self.runner_post(f"/api/runner/{job}/report", {"output": "".join(f"{one}\n" for one in written), "code": None, "refused": False})[0], 200)
            shown = back_lines(self.console("deploy")["output"])
            with self.subTest(step=step):
                self.assertEqual(shown[-1], "push with ***" if step == 1 else line)
                self.assertNotIn(TOKEN, json.dumps(shown))
        self.assertEqual(len(shown), 40)
        self.assertEqual(shown[0], "line 3")

    def test_negative_control_the_raw_output_holds_the_token_the_back_never_shows(self):
        self.register("deploy", COMMAND)
        job = self.queued("deploy", COMMAND)
        self.runner_post(f"/api/runner/{job}/claim", {})
        self.runner_post(f"/api/runner/{job}/report", {"output": f"push with {TOKEN}\n", "code": None, "refused": False})
        self.assertIn(TOKEN, json.dumps(back_lines(self.httpd.hub.jobs.get(job)["output"])))
        self.assertEqual(back_lines(self.console("deploy")["output"]), ["push with ***"])
        self.assertNotIn(TOKEN, json.dumps(self.snapshot()))


class TestSignedCancel(LiveCase):
    def setUp(self):
        super().setUp()
        self.signer = self.pin()
        self.register("deploy", COMMAND)
        self.first, self.second = self.queued("deploy", COMMAND), self.queued("other", COMMAND)
        for job in (self.first, self.second):
            self.runner_post(f"/api/runner/{job}/claim", {})

    def beat(self, job_id: str) -> dict:
        return self.runner_post(f"/api/runner/{job_id}/report", {"output": "", "code": None, "refused": False})[1]

    def test_a_signed_cancel_reaches_the_runner_once(self):
        status, body = self.cancel(self.first, {"proof": self.cancel_proof(self.first, self.signer)})
        self.assertEqual(status, 200, body)
        self.assertIs(self.beat(self.first).get("cancel"), True)
        self.assertNotIn("cancel", self.beat(self.first))
        self.assertNotIn("cancel", self.beat(self.second))

    def test_negative_control_a_cancel_without_a_valid_signature_changes_nothing(self):
        stranger = key(-7, "stranger")
        for name, job_id, signed in (
            ("no proof", self.first, {}),
            ("null proof", self.first, {"proof": None}),
            ("signed for the other job", self.first, {"proof": self.cancel_proof(self.second, self.signer)}),
            ("unpinned key", self.first, {"proof": self.cancel_proof(self.first, stranger)}),
        ):
            with self.subTest(name):
                status, body = self.cancel(job_id, signed)
                self.assertEqual(status, 403, body)
                self.assertNotIn("cancel", self.beat(job_id))
                self.assertEqual(self.httpd.hub.jobs.get(job_id)["status"], "running")

    def test_a_job_that_no_longer_runs_or_is_no_command_is_a_conflict(self):
        self.httpd.hub.jobs.change(self.second, {"status": "done"})
        change = self.httpd.hub.jobs.add({"task": "work/x", "command": "set", "directory": "", "sha256": "", "status": "running", "proof": None, "kind": "task", "argv": [], "code": None, "output": "", "created_ts": time.time(), "started": time.time(), "finished": None})["id"]
        for job_id in (self.second, change):
            for route, payload in ((CANCEL_SIGN_ROUTE, {"id": job_id}), (CANCEL_ROUTE, {"id": job_id, "proof": None})):
                with self.subTest(job=job_id, route=route):
                    status, _, body = self.post_json(route, payload, self.guard(self.host))
                    self.assertEqual(status, 409, body)


class TestCancelRunner(LiveCase):
    def setUp(self):
        super().setUp()
        for patch in (mock.patch.object(runner, "BEAT", 0.2), mock.patch.object(runner, "refusal", return_value=None)):
            patch.start()
            self.addCleanup(patch.stop)
        self.host_runner = runner.Host(shell=str(self.shell), operator=None, council=None, markers=self.state / runner.MARKERS, session=dict)
        self.trust = runner.verifier.Trust(approvers=self.approvers, replay=self.replay / "runner.json", origin=self.origin)

    def cycle(self, rows: runner.Rows) -> None:
        forged = runner.Forge(sample=None, gh=None, audit=self.state / runner.AUDIT, sources=None, confirm=runner.github_actions.notifier(None, runner.CONFIRM_SECONDS))
        scripts = runner.Scripts(register=None, gates=None, queue=None, schedules=None, radio=None, notes=None)
        runner.cycle(runner.hub_api.base_url(self.port), self.trust, scripts, self.host_runner, forged, rows)

    def test_the_signed_cancel_stops_the_running_row_and_an_unsigned_one_does_not(self):
        signer = self.pin()
        self.register("deploy", SLEEPER)
        rows = runner.Rows(1)
        self.addCleanup(rows.join)
        job = self.queued("deploy", SLEEPER)
        self.cycle(rows)
        self.settle(lambda: "begin" in self.httpd.hub.jobs.get(job)["output"])
        self.assertEqual(self.cancel(job, {})[0], 403)
        time.sleep(1.0)
        self.assertEqual(self.httpd.hub.jobs.get(job)["status"], "running")
        status, body = self.cancel(job, {"proof": self.cancel_proof(job, signer)})
        self.assertEqual(status, 200, body)
        self.settle(lambda: self.httpd.hub.jobs.get(job)["status"] != "running")
        ended = self.httpd.hub.jobs.get(job)
        self.assertEqual(ended["status"], "failed")
        self.assertTrue(ended["output"].endswith(runner.CANCELLED), ended["output"])
        self.assertNotEqual(ended["code"], 0)


if __name__ == "__main__":
    unittest.main()
