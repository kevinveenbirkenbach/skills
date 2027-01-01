from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import docker_support as fixture
from docker_support import docker_jobs
from hub_case import HubCase
from hub_support import runner
from kvb_orchestrator import admitting
from kvb_orchestrator.queuelist.rows import queue_job

ARGV = ["make", "compose-up"]
DOCKER = "kvb-docker-job --repo /r/.git --tree " + "a" * 40 + " --commit " + "b" * 40 + " -- make compose-up"
SPEC = docker_jobs.Spec("/r/.git", "a" * 40, "b" * 40, None, "", "", ARGV)
PROGRESS = {"output": "", "code": None, "refused": False}


def asking(replies: list[object]) -> tuple[list[tuple[str, dict]], object]:
    """Returns:
        (the asks made, an admit that answers each ask with the next reply,
        raising it when it is an exception).
    """
    asked: list[tuple[str, dict]] = []
    queue = iter(replies)

    def admit(job_id: str, payload: dict) -> dict:
        asked.append((job_id, payload))
        reply = next(queue)
        if isinstance(reply, Exception):
            raise reply
        return reply

    return asked, admit


class TestAdmissionClient(unittest.TestCase):
    def admission(self, replies: list[object], clock: object = time.monotonic) -> tuple[str | None, list, list]:
        asked, admit = asking(replies)
        waits: list[float] = []
        docker = docker_jobs.Docker(workspaces=Path("/w"), policy=Path("/p"), review=dict, admit=admit)
        found = docker_jobs.admission({"id": fixture.JOB_ID}, SPEC, docker, waits.append, clock)
        return found, asked, waits

    def test_the_runner_waits_through_asked_and_held_and_starts_on_the_grant(self):
        found, asked, waits = self.admission([{"state": "asked"}, {"state": "held"}, {"state": "granted"}])
        self.assertIsNone(found)
        self.assertEqual(asked, [(fixture.JOB_ID, {"workdir": "/r"})] * 3)
        self.assertEqual(waits, [docker_jobs.BEAT] * 2)

    def test_a_runner_without_a_grant_refuses_to_start(self):
        docker = docker_jobs.Docker(workspaces=Path("/w"), policy=Path("/p"), review=dict)
        self.assertEqual(docker_jobs.admission({"id": fixture.JOB_ID}, SPEC, docker), docker_jobs.UNADMITTED)
        ended, _, _ = self.admission([{"state": "ended", "reason": "its queue hold ended without a grant: exit 3"}])
        self.assertEqual(ended, "no queue slot: its queue hold ended without a grant: exit 3")
        odd, _, _ = self.admission([{"state": "maybe"}])
        self.assertTrue(odd.startswith("no queue slot: "), odd)
        refused, _, _ = self.admission([urllib.error.HTTPError("http://h/a", 409, "Conflict", {}, io.BytesIO(b""))])
        self.assertTrue(refused.startswith("the hub refused the admission"), refused)

    def test_a_hub_silent_past_the_lost_limit_ends_the_wait(self):
        ticks = iter([0.0, 10.0, docker_jobs.LOST_SECONDS + 1])
        found, asked, waits = self.admission([OSError("refused"), OSError("refused")], lambda: next(ticks))
        self.assertEqual((found, len(asked), waits), (docker_jobs.LOST_HUB, 2, [docker_jobs.BEAT]))

    def test_the_workdir_is_the_review_worktree_else_the_repository_above_its_git_dir(self):
        self.assertEqual(docker_jobs.workdir_of(SPEC), "/r")
        self.assertEqual(docker_jobs.workdir_of(SPEC._replace(repo="/srv/bare.git")), "/srv/bare.git")
        self.assertEqual(docker_jobs.workdir_of(SPEC._replace(worktree="/home/op/wt")), "/home/op/wt")


class TestLease(unittest.TestCase):
    def test_the_hubs_stop_and_a_silent_hub_cancel_the_job_with_the_reason(self):
        why = "its queue hold ended while it ran: exit 3"
        lease = docker_jobs.Lease(lambda _result: {"status": "running", "cancel": True, "why": why})
        self.assertEqual(lease(PROGRESS)["why"], why)
        self.assertEqual(lease.ended, why)
        ticks = iter([0.0, 5.0, docker_jobs.LOST_SECONDS + 1])
        silent = docker_jobs.Lease(lambda _result: {}, lambda: next(ticks))
        self.assertEqual(silent(PROGRESS), {})
        self.assertEqual(silent(PROGRESS), {"cancel": True, "why": docker_jobs.LOST_HUB})
        self.assertEqual(silent.ended, docker_jobs.LOST_HUB)

    def test_a_granted_job_runs_on_and_its_final_report_passes_through(self):
        finals: list[dict] = []
        lease = docker_jobs.Lease(lambda result: finals.append(result) or {"status": "running"})
        self.assertEqual(lease(PROGRESS), {"status": "running"})
        lease({"output": "done", "code": 0, "refused": False})
        self.assertIsNone(lease.ended)
        self.assertEqual(finals[-1]["code"], 0)

    def test_the_runner_notes_why_the_hub_stopped_the_job(self):
        self.assertEqual(runner.cancel_asked({"cancel": True, "why": "lost the hub"}), "stopped: lost the hub\n")
        self.assertEqual(runner.cancel_asked({"cancel": True}), runner.CANCELLED)
        self.assertIsNone(runner.cancel_asked({"status": "running"}))


class TestRun(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.repo, self.commit, self.tree = fixture.agent_repo(self.base, fixture.compose(["@CWD@/data"], fixture.IMAGE))
        policy = fixture.write_policy(self.base / "etc" / "docker-policy.json", ["@workspace"], [fixture.IMAGE])
        self.docker_bin = fixture.fake_docker(self.base)
        self.log = self.base / "docker.log"
        self.enterContext(mock.patch.dict(os.environ, {"STUB_DOCKER_LOG": str(self.log)}))
        self.docker = docker_jobs.Docker(workspaces=self.base / "workspaces", policy=policy, review=dict, owner=os.getuid(), docker=str(self.docker_bin))
        self.job = fixture.row(fixture.JOB_ID, fixture.command(self.repo, self.tree, self.commit, ARGV), self.base, None)

    def test_no_grant_reports_failed_with_the_reason_and_starts_nothing(self):
        for job_id, admit in ((fixture.JOB_ID, None), (fixture.OTHER_ID, asking([{"state": "ended", "reason": "its queue hold ended without a grant: exit 3"}])[1])):
            with self.subTest(job_id=job_id):
                reports, ran = [], []
                found = docker_jobs.run({**self.job, "id": job_id}, self.docker._replace(admit=admit), reports.append, lambda staged, _report, ran=ran: ran.append(staged))
                self.assertIsNone(found)
                self.assertEqual(ran, [])
                self.assertEqual([(report["code"], report["refused"]) for report in reports], [(docker_jobs.NO_GRANT, False)])
                self.assertTrue(reports[0]["output"].startswith("failed: "), reports[0])

    def test_a_granted_job_runs_its_argv_in_the_checkout_under_a_lease(self):
        ran: list[tuple[dict, object]] = []
        docker = self.docker._replace(admit=asking([{"state": "granted"}])[1])
        code = docker_jobs.run(self.job, docker, [].append, lambda staged, report: ran.append((staged, report)) or 0)
        self.assertEqual(code, 0)
        staged, report = ran[0]
        self.assertEqual((staged["command"], staged["directory"]), ("make compose-up", str(self.base / "workspaces" / "jobs" / fixture.JOB_ID)))
        self.assertIsInstance(report, docker_jobs.Lease)

    def test_a_lease_the_hub_ended_stops_the_jobs_containers(self):
        workdir = self.base / "workspaces" / "jobs" / fixture.JOB_ID
        rows = [{"ID": "1" * 64, "Names": "job-app-1", "Image": fixture.IMAGE, "State": "running", "Labels": f"com.docker.compose.project.working_dir={workdir}"},
                {"ID": "2" * 64, "Names": "other", "Image": "busybox", "State": "running", "Labels": ""}]
        self.docker_bin.with_name("ps.jsonl").write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
        docker = self.docker._replace(admit=asking([{"state": "granted"}])[1])

        def execute(_staged: dict, report: object) -> int:
            report(PROGRESS)
            return -15

        with mock.patch.object(docker_jobs, "job_env", return_value={"STUB_DOCKER_LOG": str(self.log), "PATH": os.environ["PATH"]}):
            self.assertEqual(docker_jobs.run(self.job, docker, lambda _result: {"cancel": True, "why": "lost"}, execute), -15)
        stopped = [call["argv"] for call in map(json.loads, self.log.read_text(encoding="utf-8").splitlines()) if call["argv"][:1] == ["stop"]]
        self.assertEqual(stopped, [["stop", "1" * 12]])


class TestOperatorHold(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.host = runner.Host("/bin/sh", operator=None, council=Path("/council"), markers=self.base / "markers", queue=Path("/skills/queue.py"))
        self.admission = {"id": fixture.JOB_ID, "task": "operator/docker-a", "session": "sid-1", "workdir": str(self.base), "kind": "docker"}

    def test_the_hold_names_kind_docker_the_task_and_the_slot_wrapper_only(self):
        grant = self.base / "markers" / "x.grant"
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "s9", "PATH": "/usr/bin"}):
            argv, env = runner.admission_argv(self.admission, self.host, grant)
        self.assertEqual(argv, [sys.executable, "-I", "-B", "/skills/queue.py", "hold", "--kind=docker", "--task=operator/docker-a", "--session=sid-1", "--", runner.ADMIT_WRAPPER, fixture.JOB_ID])
        self.assertEqual((env[runner.ADMIT_GRANT], env["AGENTS_COUNCIL_ROOT"], env["PATH"], "CLAUDE_CODE_SESSION_ID" in env), (str(grant), "/council", f"{runner.ROW_DIR}:/usr/bin", False))

    def test_an_admission_queue_py_would_misread_is_refused(self):
        for changed in ({"workdir": str(self.base / "absent")}, {"workdir": "relative"}, {"id": "../x"}, {"task": "a\nb"}, {"session": "x" * 200}):
            with self.subTest(changed=changed):
                self.assertTrue(runner.admission_argv({**self.admission, **changed}, self.host, self.base / "g").startswith("refused: "))

    def test_the_slot_wrapper_writes_the_grant_and_ends_when_its_input_closes(self):
        grant = self.base / "grant"
        env = {"PATH": os.environ["PATH"], runner.ADMIT_GRANT: str(grant), "KVB_QUEUE_JOB": "docker-4"}
        done = subprocess.run([str(runner.ROW_DIR / runner.ADMIT_WRAPPER), fixture.JOB_ID], input=b"", env=env, capture_output=True, timeout=10, check=False)
        self.assertEqual((done.returncode, grant.read_text(encoding="utf-8")), (0, "docker-4\n"), done.stderr)

    def test_the_queue_tab_titles_a_held_slot_by_its_docker_job(self):
        row = queue_job({"id": "docker-4", "kind": "docker", "task": "operator/docker-a", "cmd": f"{runner.ADMIT_WRAPPER} {fixture.JOB_ID}", "status": "waiting"})
        self.assertEqual((row["title"], row["kind"], row["task"]), ("Docker job operator/docker-a", "docker", "operator/docker-a"))


class TestHubAdmission(HubCase):
    def running(self, command: str = DOCKER, task: str = "operator/docker-a") -> str:
        now = time.time()
        fields = {"task": task, "command": command, "directory": "/r", "sha256": "", "proof": None, "code": None, "output": "", "created_ts": now, "finished": None, "dismissed": False, "head": "", "session": "sid-1"}
        return self.httpd.hub.jobs.add({**fields, "status": "running", "started": now})["id"]

    def post(self, path: str, payload: dict) -> tuple[int, dict]:
        status, _, body = self.post_json(path, payload, self.client())
        return status, json.loads(body) if body.startswith(b"{") else {}

    def admit(self, job_id: str) -> dict:
        status, found = self.post(f"/api/runner/{job_id}/admit", {"workdir": "/r"})
        self.assertEqual(status, 200, found)
        return found

    def beat(self, job_id: str, granted: bool) -> tuple[int, dict]:
        return self.post(f"{admitting.ADMISSIONS_ROUTE}/{job_id}/beat", {"granted": granted})

    def report(self, job_id: str) -> dict:
        status, found = self.post(f"/api/runner/{job_id}/report", PROGRESS)
        self.assertEqual(status, 200, found)
        return found

    def listed(self) -> list[dict]:
        status, _, body = self.call("GET", admitting.ADMISSIONS_ROUTE, None, self.client())
        self.assertEqual(status, 200, body)
        return json.loads(body)["admissions"]

    def test_the_hub_hands_the_asked_slot_to_the_operators_runner_and_grants_it_on_a_beat(self):
        job = self.running()
        self.assertEqual(self.admit(job), {"state": "asked"})
        self.assertEqual(self.listed(), [{"id": job, "kind": "docker", "task": "operator/docker-a", "session": "sid-1", "workdir": "/r"}])
        self.assertEqual(self.post(f"{admitting.ADMISSIONS_ROUTE}/{job}/hold", {})[0], 200)
        self.assertEqual(self.post(f"{admitting.ADMISSIONS_ROUTE}/{job}/hold", {})[0], 409)
        self.assertEqual((self.admit(job), self.listed()), ({"state": "held"}, []))
        self.assertEqual(self.report(job).get("why"), admitting.UNGRANTED)
        self.assertEqual(self.beat(job, False), (200, {"end": False, "state": "held"}))
        self.assertEqual(self.beat(job, True), (200, {"end": False, "state": "granted"}))
        self.assertEqual(self.admit(job), {"state": "granted"})
        self.assertNotIn("cancel", self.report(job))
        self.assertEqual(self.post(f"{admitting.ADMISSIONS_ROUTE}/{job}/end", {"reason": "exit 3: queue: docker-1 was cancelled"})[0], 200)
        why = "its queue hold ended while it ran: exit 3: queue: docker-1 was cancelled"
        self.assertEqual(self.admit(job), {"state": "ended", "reason": why})
        self.assertEqual((self.report(job)["cancel"], self.report(job)["why"]), (True, why))

    def test_only_a_running_docker_job_with_an_absolute_workdir_is_admitted(self):
        plain = self.running("make test", "operator/plain")
        self.assertEqual(self.post(f"/api/runner/{plain}/admit", {"workdir": "/r"})[0], 409)
        self.assertEqual(self.post(f"/api/runner/{'f' * 16}/admit", {"workdir": "/r"})[0], 404)
        self.assertEqual(self.post(f"/api/runner/{self.running()}/admit", {"workdir": "r"})[0], 400)
        self.assertNotIn("cancel", self.report(plain))

    def test_an_expired_hold_and_the_operators_cancel_end_the_admission(self):
        expiring, cancelled = self.running(), self.running(task="operator/docker-b")
        self.admit(expiring)
        self.post(f"{admitting.ADMISSIONS_ROUTE}/{expiring}/hold", {})
        self.beat(expiring, True)
        self.httpd.hub.docker_admissions.held[expiring]["beat"] -= admitting.LEASE + 1
        self.assertEqual(self.admit(expiring), {"state": "ended", "reason": admitting.EXPIRED})
        self.assertEqual(self.beat(expiring, True), (200, {"end": True, "reason": admitting.EXPIRED}))
        self.admit(cancelled)
        self.httpd.hub.job_cancels.put(cancelled)
        self.assertEqual(self.admit(cancelled), {"state": "ended", "reason": admitting.CANCELLED})

    def test_the_jobs_end_drops_its_admission_so_the_next_beat_ends_the_hold(self):
        job = self.running()
        self.admit(job)
        self.post(f"{admitting.ADMISSIONS_ROUTE}/{job}/hold", {})
        self.beat(job, True)
        self.assertEqual(self.post(f"/api/runner/{job}/report", {"output": "ok", "code": 0, "refused": False})[0], 200)
        self.assertEqual(self.beat(job, True)[0], 404)
        self.assertEqual(self.listed(), [])

    def test_a_running_docker_job_without_any_admission_is_told_to_stop(self):
        self.assertEqual(self.report(self.running())["why"], admitting.UNHELD)


if __name__ == "__main__":
    unittest.main()
