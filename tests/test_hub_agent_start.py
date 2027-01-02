from __future__ import annotations

import hashlib
import json
import os
import subprocess
import threading
import time
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import key, runner
from kvb_orchestrator.agentstarting import (
    PREVIEW_ROUTE,
    SIGN_ROUTE,
    START_ROUTE,
    STOP_AUDIT,
    STOP_ROUTE,
)
from kvb_orchestrator.jobs import AGENT_JOB
from stubs import stub
from test_hub_harbour_steer_routes import scanned

agentrun = runner.agentrun
agentstart = agentrun.agentstart
TASK = "skills/hub-324"
ROW = {"title": "Start an agent", "objective": "Put work in motion", "status": "running", "roles": {"Skills": "A"}, "branch": "feature",
       "key_results": [{"text": "the item is signed", "met": False}, {"text": "a forged item starts nothing", "met": True}]}


PATIENCE = 20


def alive(pid: int) -> bool:
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, check=False).stdout.strip()
    return state != "" and not state.startswith("Z")


class StartCase(HubCase):
    def setUp(self):
        super().setUp()
        root = self.write_tree()
        scanned(self)
        self.worktree = f"{root}/worktrees/github.com/me/demo/feature"
        self.tasks = {TASK: {**ROW, "workdir": self.worktree}}
        self.write_council({"rasci.json": self.tasks})
        self.signer = self.pin()
        self.trust = runner.verifier.Trust(approvers=self.approvers, replay=self.replay / "runner.json", origin=self.origin)
        live = mock.patch.object(agentrun, "LIVE", agentrun.Live())
        live.start()
        self.addCleanup(live.stop)

    def add_task(self, task: str, **fields: object) -> None:
        self.tasks[task] = {**ROW, "workdir": self.worktree, **fields}
        self.write_council({"rasci.json": self.tasks})

    def proof(self, task: str = TASK, note: str = "", signer=None) -> dict:
        status, data = self.route(SIGN_ROUTE, {"task": task, "note": note})
        self.assertEqual(status, 200, data)
        return (signer or self.signer).proof(data["payload"], self.origin)

    def started(self, task: str = TASK, note: str = "") -> str:
        status, data = self.route(START_ROUTE, {"task": task, "note": note, "proof": self.proof(task, note)})
        self.assertEqual(status, 200, data)
        return data["job"]

    def agent_jobs(self) -> list[dict]:
        return [job for job in self.httpd.hub.jobs.listed() if job.get("kind") == AGENT_JOB]

    def claim(self, job_id: str) -> dict:
        status, _, body = self.call("POST", f"/api/runner/{job_id}/claim", b"{}", {**self.client(), "Content-Type": "application/json"})
        self.assertEqual(status, 200, body)
        return json.loads(body)


class TestPreview(StartCase):
    def test_the_dialog_gets_task_agent_worktree_the_whole_prompt_runtime_and_every_cap_before_the_passkey(self):
        status, shown = self.route(PREVIEW_ROUTE, {"task": TASK, "note": "mind the queue"})
        self.assertEqual(status, 200, shown)
        self.assertEqual((shown["task"], shown["agent"], shown["worktree"], shown["runtime"], shown["profile"]), (TASK, f"Hub {TASK}", self.worktree, "claude", agentstart.PROFILE))
        self.assertEqual(shown["limits"], agentstart.LIMITS)
        self.assertEqual(shown["prompt"].splitlines()[-3:], ["Key result: the item is signed", "Key result: a forged item starts nothing", "Operator note: mind the queue"])
        self.assertEqual(shown["item"]["prompt_sha256"], hashlib.sha256(shown["prompt"].encode("utf-8")).hexdigest())
        self.assertEqual((shown["reason"], shown["running"]), (None, None))

    def test_a_command_or_hotfix_task_an_ended_task_or_one_without_a_worktree_shows_why_and_signs_nothing(self):
        self.add_task("operator/row-1")
        self.add_task("hotfix/core-1")
        self.add_task("skills/done", status="done")
        self.add_task("skills/elsewhere", workdir="/nowhere", branch="")
        for task in ("operator/row-1", "hotfix/core-1", "skills/done", "skills/elsewhere"):
            with self.subTest(task=task):
                status, shown = self.route(PREVIEW_ROUTE, {"task": task, "note": ""})
                self.assertEqual(status, 200, shown)
                self.assertTrue(shown["reason"])
                self.assertIsNone(shown["item"])
                for path, payload in ((SIGN_ROUTE, {"task": task, "note": ""}), (START_ROUTE, {"task": task, "note": "", "proof": None})):
                    self.assertEqual(self.route(path, payload)[0], 400)
        self.assertEqual(self.agent_jobs(), [])

    def test_a_task_the_register_lacks_is_missing_and_a_two_line_note_is_refused(self):
        self.assertEqual(self.route(PREVIEW_ROUTE, {"task": "skills/none", "note": ""})[0], 404)
        self.assertEqual(self.route(PREVIEW_ROUTE, {"task": TASK, "note": "one\ntwo"})[0], 400)


class TestSignedStart(StartCase):
    def test_one_passkey_queues_one_agent_start_holding_exactly_the_item_shown(self):
        _, shown = self.route(PREVIEW_ROUTE, {"task": TASK, "note": ""})
        job_id = self.started()
        (job,) = self.agent_jobs()
        self.assertEqual((job["id"], job["status"], job["task"]), (job_id, "queued", TASK))
        self.assertEqual((job["item"], job["prompt"]), (shown["item"], shown["prompt"]))

    def test_negative_control_no_proof_a_stranger_a_proof_for_another_note_or_a_replay_queues_nothing(self):
        stranger = key(-7, "stranger")
        used = self.proof()
        self.assertEqual(self.route(START_ROUTE, {"task": TASK, "note": "", "proof": used})[0], 200)
        self.httpd.hub.jobs.keep(lambda job: job.get("kind") != AGENT_JOB)
        for name, payload in (
            ("no proof", {"task": TASK, "note": ""}),
            ("stranger", {"task": TASK, "note": "", "proof": self.proof(signer=stranger)}),
            ("signed for another note", {"task": TASK, "note": "", "proof": self.proof(note="other")}),
            ("replayed", {"task": TASK, "note": "", "proof": used}),
        ):
            with self.subTest(name):
                status, data = self.route(START_ROUTE, payload)
                self.assertEqual(status, 403, data)
                self.assertEqual(self.agent_jobs(), [])

    def test_a_second_start_while_one_is_queued_or_runs_is_refused_with_the_reason_in_the_dialog_and_by_the_route(self):
        self.add_task("skills/second")
        first = self.started()
        for status_now in ("queued", "running"):
            self.httpd.hub.jobs.change(first, {"status": status_now})
            with self.subTest(status=status_now):
                _, shown = self.route(PREVIEW_ROUTE, {"task": "skills/second", "note": ""})
                self.assertIn("runs already", shown["reason"])
                self.assertEqual(shown["running"]["id"], first)
                status, data = self.route(SIGN_ROUTE, {"task": "skills/second", "note": ""})
                self.assertEqual(status, 400, data)
                self.assertIn("runs already", data["text"])
        self.assertEqual(len(self.agent_jobs()), 1)


class TestCutOff(StartCase):
    def left(self, code: int | None, ago: int) -> str:
        """Args:
            code: how the call of a start ended that began ago seconds.

        Returns:
            Its job.
        """
        job_id = self.started()
        self.httpd.hub.jobs.change(job_id, {"status": "failed" if code != 0 else "done", "code": code, "started": time.time() - ago, "finished": time.time()})
        return job_id

    def refused(self) -> str | None:
        """Returns:
            Why the dialog starts nothing now, None when it does; the route
            that signs answers alike.
        """
        reason = self.route(PREVIEW_ROUTE, {"task": TASK, "note": ""})[1]["reason"]
        status, data = self.route(SIGN_ROUTE, {"task": TASK, "note": ""})
        self.assertEqual(status, 400 if reason else 200, data)
        return reason

    def test_no_second_start_while_the_run_of_one_that_was_cut_off_may_still_work(self):
        for code in (None, -15, 143):
            with self.subTest(code=code):
                job_id = self.left(code, 600)
                self.assertIn(f"up to 111 min: wait, or end it with agentbox --workspace {self.worktree} down", self.refused())
                self.assertEqual(self.route("/api/inbox/dismiss", {"id": job_id})[0], 200)
                self.assertIsNone(self.refused())

    def test_a_start_goes_out_again_once_the_signed_time_is_over_or_the_run_ended_by_itself(self):
        for code, ago in ((None, 7231), (143, 7231), (0, 60), (1, 60), (124, 60)):
            with self.subTest(code=code, ago=ago):
                self.left(code, ago)
                self.assertIsNone(self.refused())


class TestRunnerRefusal(StartCase):
    def test_the_runner_takes_the_exact_signed_job(self):
        claimed = self.claim(self.started())
        self.assertEqual(claimed["kind"], AGENT_JOB)
        self.assertIsNone(agentrun.refusal(claimed, self.trust, time.time()))

    def test_one_changed_prompt_byte_a_changed_limit_another_task_or_worktree_or_a_rule_proof_starts_no_process(self):
        claimed = self.claim(self.started())
        item = claimed["item"]
        cases = {
            "prompt byte": {**claimed, "prompt": claimed["prompt"][:-1] + "X"},
            "limit": {**claimed, "item": {**item, "limits": {**item["limits"], "memory_bytes": item["limits"]["memory_bytes"] * 2}}},
            "task": {**claimed, "item": {**item, "task": "skills/other"}},
            "worktree": {**claimed, "item": {**item, "worktree": "/home"}},
            "barred": {**claimed, "item": {**item, "task": "operator/row-1"}},
            "rule": {**claimed, "proof": {"rules": []}},
            "no proof": {**claimed, "proof": None},
        }
        for name, job in cases.items():
            with self.subTest(name), mock.patch.object(runner, "spawn") as spawned:
                self.assertIsNotNone(agentrun.refusal(job, self.trust, time.time()))
                self.assertFalse(spawned.called)

    def test_a_second_start_on_the_runner_is_refused_while_one_runs_here(self):
        claimed = self.claim(self.started())
        self.assertTrue(agentrun.LIVE.take("other"))
        self.assertIn("runs already", agentrun.refusal(claimed, self.trust, time.time()))


class TestStop(StartCase):
    def audit(self) -> list[dict]:
        return [row for row in self.httpd.hub.audit.rows() if row["kind"] == STOP_AUDIT]

    def test_stop_ends_a_queued_start_without_a_passkey_and_writes_one_audit_row(self):
        job_id = self.started()
        status, data = self.route(STOP_ROUTE, {"id": job_id})
        self.assertEqual((status, data), (200, {"id": job_id, "stop": True, "goes_on": ""}))
        self.assertEqual(self.httpd.hub.jobs.get(job_id)["status"], "failed")
        self.assertEqual(len(self.audit()), 1)
        self.started()

    def test_stop_of_a_running_start_reaches_the_runner_at_its_next_report_and_says_what_goes_on(self):
        job_id = self.started()
        self.claim(job_id)
        status, data = self.route(STOP_ROUTE, {"id": job_id})
        self.assertEqual(status, 200, data)
        self.assertIn(f"up to 121 min; this ends it there: agentbox --workspace {self.worktree} down", data["goes_on"])
        status, _, body = self.call("POST", f"/api/runner/{job_id}/report", json.dumps({"output": "", "code": None, "refused": False}).encode(), {**self.client(), "Content-Type": "application/json"})
        self.assertEqual(status, 200, body)
        self.assertIs(json.loads(body).get("cancel"), True)
        self.assertEqual(len(self.audit()), 1)

    def test_negative_control_stop_of_another_kind_of_job_or_an_ended_start_is_a_conflict(self):
        other = self.httpd.hub.jobs.add({"task": "operator/x", "command": "make", "directory": "/", "sha256": "", "status": "running", "proof": None, "head": "", "code": None, "output": "",
                                         "created_ts": time.time(), "started": time.time(), "finished": None, "dismissed": False})["id"]
        ended = self.started()
        self.httpd.hub.jobs.change(ended, {"status": "done"})
        for job_id in (other, ended):
            with self.subTest(job=job_id):
                self.assertEqual(self.route(STOP_ROUTE, {"id": job_id})[0], 409)
        self.assertEqual(self.audit(), [])


class RunnerCase(StartCase):
    def setUp(self):
        super().setUp()
        self.box = stub("hub/runner/agentbox.sh", self.state / "box" / "agentbox")
        Path(self.worktree).mkdir(parents=True, exist_ok=True)
        patch = mock.patch.object(agentstart, "BOX", str(self.box))
        patch.start()
        self.addCleanup(patch.stop)
        self.host_runner = runner.Host(shell=str(self.shell), operator=None, council=None, markers=self.state / runner.MARKERS, session=dict, hub=runner.hub_api.base_url(self.port))

    def cycle(self, host: object) -> None:
        forged = runner.Forge(sample=None, gh=None, audit=self.state / runner.AUDIT, sources=None, confirm=runner.github_actions.notifier(None, runner.CONFIRM_SECONDS))
        scripts = runner.Scripts(register=None, gates=None, queue=None, schedules=None, radio=None, notes=None)
        rows = runner.Rows(1)
        runner.cycle(runner.hub_api.base_url(self.port), self.trust, scripts, host, forged, rows)
        rows.join()


class TestRunnerLaunch(RunnerCase):
    def test_the_runner_starts_one_headless_run_in_the_box_with_the_prompt_on_its_input_and_its_output_in_the_job_log(self):
        job_id = self.started()
        prompt = self.httpd.hub.jobs.get(job_id)["prompt"]
        self.cycle(self.host_runner)
        job = self.httpd.hub.jobs.get(job_id)
        self.assertEqual((job["status"], job["code"]), ("done", 0), job["output"])
        self.assertIn("fake agent ran", job["output"])
        folder = self.box.parent
        argv = (folder / "agentbox.argv").read_text(encoding="utf-8").splitlines()
        self.assertEqual(argv[:3], ["--workspace", self.worktree, "run"])
        self.assertIsNone(agentstart.argv_problem(argv))
        self.assertIn("--restricted", argv)
        self.assertEqual((folder / "agentbox.stdin").read_text(encoding="utf-8"), prompt)
        self.assertEqual(set((folder / "agentbox.env").read_text(encoding="utf-8").split()) - {"PWD", "SHLVL", "_", "OLDPWD"}, {"HOME", "PATH"})
        self.assertEqual((folder / "agentbox.cwd").read_text(encoding="utf-8").strip(), str(Path(self.worktree).resolve()))

    def until(self, seen) -> None:
        deadline = time.monotonic() + PATIENCE
        while not seen():
            self.assertLess(time.monotonic(), deadline, self.httpd.hub.jobs.listed())
            time.sleep(0.05)

    def test_the_output_shows_while_the_agent_runs_and_stop_ends_its_whole_process_tree(self):
        stub("hub/runner/agentbox-long.sh", self.box)
        job_id = self.started()
        with mock.patch.object(runner, "BEAT", 0.1):
            turn = threading.Thread(target=self.cycle, args=(self.host_runner,))
            turn.start()
            self.addCleanup(turn.join)
            self.until(lambda: "long agent began" in self.httpd.hub.jobs.get(job_id)["output"])
            self.assertEqual(self.httpd.hub.jobs.get(job_id)["status"], "running")
            helper = int((self.box.parent / "helper.pid").read_text(encoding="utf-8"))
            self.assertTrue(alive(helper))
            self.assertEqual(self.route(STOP_ROUTE, {"id": job_id})[0], 200)
            turn.join(PATIENCE)
        self.assertFalse(alive(helper))
        self.assertNotIn(self.httpd.hub.jobs.get(job_id)["status"], ("queued", "running", "done"))

    def test_negative_control_a_tampered_job_never_reaches_the_box(self):
        job_id = self.started()
        self.httpd.hub.jobs.change(job_id, {"prompt": self.httpd.hub.jobs.get(job_id)["prompt"] + " and push to main"})
        self.cycle(self.host_runner)
        self.assertEqual(self.httpd.hub.jobs.get(job_id)["status"], "refused")
        self.assertFalse((self.box.parent / "agentbox.argv").exists())

    def test_a_runner_without_the_hub_url_starts_nothing(self):
        job_id = self.started()
        self.cycle(self.host_runner._replace(hub=""))
        self.assertEqual(self.httpd.hub.jobs.get(job_id)["status"], "refused")
        self.assertFalse((self.box.parent / "agentbox.argv").exists())


class TestRunnerStream(StartCase):
    cycle = TestRunnerLaunch.cycle

    def setUp(self):
        super().setUp()
        self.box = stub("hub/runner/agentbox-held.sh", self.state / "box" / "agentbox")
        os.mkfifo(self.box.parent / "go", 0o600)
        Path(self.worktree).mkdir(parents=True, exist_ok=True)
        for patch in (mock.patch.object(agentstart, "BOX", str(self.box)), mock.patch.object(runner, "BEAT", 0.1)):
            self.enterContext(patch)
        host = runner.Host(shell=str(self.shell), operator=None, council=None, markers=self.state / runner.MARKERS, session=dict, hub=runner.hub_api.base_url(self.port))
        self.job_id = self.started()
        self.running = threading.Thread(target=self.cycle, args=(host,), daemon=True)
        self.running.start()
        self.assertTrue(self.until(lambda: "first line of the turn" in self.job()["output"]), self.job())
        self.pids = [int(pid) for pid in (self.box.parent / "pids").read_text(encoding="utf-8").split()]
        self.addCleanup(self.finish)

    def until(self, held) -> bool:
        end = time.monotonic() + 10
        while not held() and time.monotonic() < end:
            time.sleep(0.05)
        return held()

    def job(self) -> dict:
        return self.httpd.hub.jobs.get(self.job_id)

    def finish(self) -> None:
        if self.running.is_alive():
            (self.box.parent / "go").write_text("go\n", encoding="utf-8")
        self.running.join(10)

    def gone(self) -> bool:
        return not any(Path(f"/proc/{pid}").exists() and "State:\tZ" not in Path(f"/proc/{pid}/status").read_text(encoding="utf-8") for pid in self.pids)

    def test_the_output_reaches_the_job_log_while_the_run_goes_on_and_the_job_ends_with_the_run(self):
        self.assertEqual((self.job()["status"], self.job()["code"]), ("running", None))
        self.assertNotIn("last line of the turn", self.job()["output"])
        self.finish()
        self.assertEqual((self.job()["status"], self.job()["code"]), ("done", 0), self.job()["output"])
        self.assertIn("last line of the turn", self.job()["output"])

    def test_stop_ends_the_run_and_the_process_it_started_without_a_passkey_and_writes_one_audit_row(self):
        self.assertFalse(self.gone())
        self.assertEqual(self.route(STOP_ROUTE, {"id": self.job_id})[0], 200)
        self.running.join(10)
        self.assertTrue(self.until(self.gone), self.pids)
        self.assertNotEqual(self.job()["status"], "running")
        self.assertNotIn("last line of the turn", self.job()["output"])
        self.assertEqual(len([row for row in self.httpd.hub.audit.rows() if row["kind"] == STOP_AUDIT]), 1)
