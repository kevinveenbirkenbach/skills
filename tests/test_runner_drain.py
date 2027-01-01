from __future__ import annotations

import contextlib
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from hub_support import (
    LOGIN_SHELL_STUB,
    REPO_ROOT,
    bare_proof,
    own_scratch,
    runner,
)
from stubs import STUBS, stub
from test_hub_runner_restart import FakeHub

drain = runner.drain
RUNNING = "a" * 16
WAITING = "b" * 16
QUEUED = "c" * 16
GRANTED = "d" * 16
SLOT = "e" * 16
BARE = {"command": "true", "directory": "/"}


class DrainCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.approvals = self.base / "approvals"
        self.approvals.mkdir(mode=0o700)
        self.state = self.base / "state"
        self.markers = self.state / drain.MARKERS
        self.markers.mkdir(parents=True)

    def process(self) -> subprocess.Popen:
        sleeper = subprocess.Popen(["sleep", "120"])
        self.addCleanup(sleeper.wait)
        self.addCleanup(sleeper.kill)
        return sleeper

    def gone(self) -> int:
        done = subprocess.Popen(["true"])
        done.wait()
        return done.pid

    def marker(self, job_id: str, pid: int) -> None:
        (self.markers / f"{job_id}.json").write_text(json.dumps({"pid": pid, "job": job_id, "task": f"operator/{job_id[0]}", "started": 0}), encoding="utf-8")

    def stamp(self, job_id: str, text: str) -> None:
        path = drain.stamp_of(self.approvals, job_id)
        path.parent.mkdir(mode=0o700, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def flag(self) -> dict | None:
        path = self.approvals / drain.FLAG
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


class TestSurvey(DrainCase):
    def test_a_running_row_blocks_and_a_queue_waiting_row_does_not(self):
        other = self.process()
        for job_id in (RUNNING, WAITING, QUEUED, GRANTED):
            self.marker(job_id, os.getpid())
        self.stamp(WAITING, '{"pid": null}')
        self.stamp(QUEUED, '{"pid": null}')
        self.stamp(GRANTED, json.dumps({"pid": other.pid}))
        self.assertEqual(drain.survey(self.approvals, self.state, set()), ([f"operator/a, job {RUNNING}", f"operator/d, job {GRANTED}"], [f"operator/b, job {WAITING}", f"operator/c, job {QUEUED}"]))

    def test_negative_control_a_queue_waiting_row_of_todays_runner_counts_as_running(self):
        self.marker(WAITING, os.getpid())
        self.assertEqual(drain.survey(self.approvals, self.state, set()), ([f"operator/b, job {WAITING}"], []))
        home = self.base / "home"
        hub_state = home / ".local" / "state" / "kvb-orchestrator" / drain.MARKERS
        hub_state.mkdir(parents=True)
        (hub_state / f"{WAITING}.json").write_text((self.markers / f"{WAITING}.json").read_text(encoding="utf-8"), encoding="utf-8")
        env = {**os.environ, "HOME": str(home), "AGENTS_COUNCIL_ROOT": str(self.base / "council")}
        env.pop("XDG_STATE_HOME", None)
        done = subprocess.run(["bash", str(REPO_ROOT / "scripts" / "orchestrator.sh"), "idle"], env=env, capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn(f"a hub row runs (operator/b, job {WAITING})", done.stderr)

    def test_a_row_whose_runner_is_gone_counts_neither_way(self):
        self.marker(RUNNING, self.gone())
        self.marker(WAITING, self.gone())
        self.stamp(WAITING, '{"pid": null}')
        self.assertEqual(drain.survey(self.approvals, self.state, set()), ([], []))

    def test_the_installs_own_row_never_counts_and_an_unreadable_stamp_runs(self):
        self.marker(RUNNING, os.getpid())
        self.stamp(RUNNING, json.dumps({"pid": os.getpid()}))
        self.assertEqual(drain.survey(self.approvals, self.state, drain.lineage(os.getpid())), ([], []))
        self.assertEqual(drain.survey(self.approvals, self.state, set()), ([f"operator/a, job {RUNNING}"], []))
        self.stamp(RUNNING, "half a stamp")
        self.assertEqual(drain.survey(self.approvals, self.state, drain.lineage(os.getpid())), ([f"operator/a, job {RUNNING}"], []))

    def test_a_docker_slot_waits_until_granted_and_runs_while_its_hold_lives(self):
        hold = self.process()
        self.stamp(SLOT, '{"pid": null}')
        self.assertEqual(drain.survey(self.approvals, self.state, set()), ([], [f"Docker job, job {SLOT}"]))
        self.stamp(SLOT, json.dumps({"pid": hold.pid}))
        self.assertEqual(drain.survey(self.approvals, self.state, set()), ([f"Docker job, job {SLOT}"], []))
        self.stamp(SLOT, json.dumps({"pid": self.gone()}))
        self.assertEqual(drain.survey(self.approvals, self.state, set()), ([], []))


class TestFlag(DrainCase):
    def test_a_second_install_is_refused_while_the_first_lives_and_takes_over_once_it_crashed(self):
        first = self.process()
        self.assertIsNone(drain.take(self.approvals, first.pid, time.time()))
        self.assertEqual(((self.approvals / drain.FLAG).stat().st_mode & 0o777, self.flag()["pid"]), (0o600, first.pid))
        refused = drain.take(self.approvals, os.getpid(), time.time())
        self.assertTrue(refused.startswith(f"skills: another install drains the runner (pid {first.pid}, since "), refused)
        self.assertEqual(self.flag()["pid"], first.pid)
        first.kill()
        first.wait()
        self.assertIsNone(drain.take(self.approvals, os.getpid(), time.time()))
        self.assertEqual(self.flag()["pid"], os.getpid())

    def test_clear_drops_only_the_flag_of_its_own_install(self):
        first = self.process()
        drain.take(self.approvals, first.pid, time.time())
        drain.clear(self.approvals, os.getpid())
        self.assertEqual(self.flag()["pid"], first.pid)
        drain.clear(self.approvals, first.pid)
        self.assertIsNone(self.flag())

    def test_the_runner_drains_while_the_install_lives_and_the_runner_drops_a_crashed_installs_flag(self):
        install = self.process()
        drain.take(self.approvals, install.pid, time.time())
        self.assertEqual(drain.state(self.approvals, time.time()), drain.DRAINING)
        install.kill()
        install.wait()
        self.assertIsNone(drain.state(self.approvals, time.time()))
        self.assertIsNone(self.flag())

    def test_a_hung_install_holds_for_the_limit_and_a_reused_pid_holds_never(self):
        drain.take(self.approvals, os.getpid(), time.time())
        self.assertEqual(drain.state(self.approvals, time.time() + drain.LIMIT - 60), drain.DRAINING)
        self.assertIsNone(drain.state(self.approvals, time.time() + drain.LIMIT + 1))
        drain.take(self.approvals, os.getpid(), time.time())
        flag = self.flag()
        (self.approvals / drain.FLAG).write_text(json.dumps({**flag, "start": flag["start"] + 1}), encoding="utf-8")
        self.assertIsNone(drain.state(self.approvals, time.time()))

    def test_an_unreadable_flag_holds_until_the_limit_after_it_was_written(self):
        (self.approvals / drain.FLAG).write_text("{", encoding="utf-8")
        self.assertEqual(drain.state(self.approvals, time.time()), drain.DRAINING)
        self.assertTrue(drain.take(self.approvals, os.getpid(), time.time()).endswith("is no drain flag; remove it once no install runs"))
        old = time.time() - drain.LIMIT - 1
        os.utime(self.approvals / drain.FLAG, (old, old))
        self.assertIsNone(drain.state(self.approvals, time.time()))

    def test_a_flag_in_a_folder_others_can_write_is_never_trusted(self):
        (self.approvals / drain.FLAG).write_text(json.dumps({"pid": os.getpid(), "start": drain.started(os.getpid()), "at": time.time()}), encoding="utf-8")
        self.assertEqual(drain.state(self.approvals, time.time()), drain.DRAINING)
        self.approvals.chmod(0o770)
        self.assertIsNone(drain.state(self.approvals, time.time()))
        self.assertEqual(drain.gate(self.approvals, QUEUED), {})
        with self.assertRaises(runner.verifier.Refused):
            drain.take(self.approvals, os.getpid(), time.time())

    def test_the_restart_request_holds_the_runner_until_its_next_start_drops_it(self):
        self.assertEqual(drain.swap(self.approvals, self.state, time.time()), 1)
        self.assertIsNone(drain.state(self.approvals, time.time()))
        self.marker(WAITING, os.getpid())
        self.stamp(WAITING, '{"pid": null}')
        with contextlib.redirect_stdout(io.StringIO()) as told:
            self.assertEqual(drain.swap(self.approvals, self.state, time.time()), 0)
        self.assertIn(f"the runner holds 1 hub rows (operator/b, job {WAITING})", told.getvalue())
        self.assertEqual(drain.state(self.approvals, time.time()), drain.SWAPPING)
        drain.resume(self.approvals)
        self.assertIsNone(drain.state(self.approvals, time.time()))
        self.assertFalse((self.approvals / drain.STAMPS).exists())


class TestGate(DrainCase):
    def test_a_held_row_carries_the_gate_and_its_stamp_says_it_waits(self):
        host = runner.Host("/bin/sh", operator=None, council=None, markers=self.markers, queue=Path("/skills/queue.py"), drain=self.approvals)
        prepared = runner.desktop.Prepared("true", {"PATH": "/usr/bin"})
        _, env = runner.held({"id": QUEUED, "task": "operator/c", "queue_kind": "operator", **BARE}, host, prepared)
        self.assertEqual((env[drain.FLAG_ENV], env[drain.STAMP_ENV]), (str(self.approvals / drain.FLAG), str(drain.stamp_of(self.approvals, QUEUED))))
        self.assertEqual(json.loads(drain.stamp_of(self.approvals, QUEUED).read_text(encoding="utf-8")), {"pid": None})
        _, bare = runner.held({"id": WAITING, "task": "operator/b", "queue_kind": "operator", **BARE}, host._replace(drain=None), prepared)
        self.assertNotIn(drain.FLAG_ENV, bare)
        self.assertFalse(drain.stamp_of(self.approvals, WAITING).exists())

    def test_a_row_the_queue_grants_during_the_drain_starts_only_once_the_drain_ended(self):
        install = self.process()
        drain.take(self.approvals, install.pid, time.time())
        ran = self.base / "ran"
        shell = stub(LOGIN_SHELL_STUB, self.base / "shell")
        env = {runner.ROW_COMMAND: f'touch "{ran}"', runner.ROW_SHELL: str(shell), runner.ROW_PATH: "/usr/bin:/bin", "PATH": f"{runner.ROW_DIR}:/usr/bin:/bin", **drain.gate(self.approvals, QUEUED)}
        row = subprocess.Popen([runner.ROW_WRAPPER, QUEUED], env=env)
        self.addCleanup(row.wait)
        self.addCleanup(row.kill)
        time.sleep(2.5)
        self.assertEqual((row.poll(), ran.exists(), json.loads(drain.stamp_of(self.approvals, QUEUED).read_text(encoding="utf-8"))), (None, False, {"pid": None}))
        drain.clear(self.approvals, install.pid)
        self.assertEqual(row.wait(15), 0)
        self.assertTrue(ran.exists())
        self.assertEqual(json.loads(drain.stamp_of(self.approvals, QUEUED).read_text(encoding="utf-8")), {"pid": row.pid})

    def test_the_hub_hears_of_a_docker_grant_only_outside_the_drain(self):
        grant = self.base / "slot.grant"
        hold = self.process()
        self.assertFalse(drain.admitted(self.approvals, SLOT, grant, hold.pid, time.time()))
        grant.touch()
        install = self.process()
        drain.take(self.approvals, install.pid, time.time())
        self.assertFalse(drain.admitted(self.approvals, SLOT, grant, hold.pid, time.time()))
        self.assertFalse(drain.stamp_of(self.approvals, SLOT).exists())
        drain.clear(self.approvals, install.pid)
        self.assertTrue(drain.admitted(self.approvals, SLOT, grant, hold.pid, time.time()))
        self.assertEqual(json.loads(drain.stamp_of(self.approvals, SLOT).read_text(encoding="utf-8")), {"pid": hold.pid})


class TestServe(DrainCase):
    def setUp(self):
        super().setUp()
        own_scratch(self)
        self.shell = stub(LOGIN_SHELL_STUB, self.base / "login-shell")
        self.enterContext(mock.patch.dict(os.environ, {"SHELL": str(self.shell)}))
        self.enterContext(mock.patch.object(runner, "refusal", return_value=None))
        self.enterContext(mock.patch.object(runner.shown_files, "settled", side_effect=lambda path, _: runner.filemarks.mark_of(path, False)))

    def hub(self, jobs: list[dict]) -> FakeHub:
        hub = FakeHub(jobs, 200)
        threading.Thread(target=hub.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(hub.server_close)
        self.addCleanup(hub.shutdown)
        return hub

    def arguments(self, hub: FakeHub, *extra: str) -> list[str]:
        return ["--port", str(hub.server_address[1]), "--approvers", str(self.base / "approvers.json"), "--replay", str(self.approvals / "replay.json"), "--state", str(self.state), *extra]

    def job(self, job_id: str, command: str) -> dict:
        return {"id": job_id, "task": f"operator/{job_id[0]}", "command": command, "directory": str(self.base), "sha256": "", "shown": None, "proof": bare_proof(f"operator/{job_id[0]}")}

    def test_a_draining_runner_claims_no_row_and_claims_it_once_the_drain_ended(self):
        hub = self.hub([self.job(QUEUED, "true")])
        install = self.process()
        drain.take(self.approvals, install.pid, time.time())
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(runner.serve(runner.arguments(self.arguments(hub, "--interval", "0.1", "--once")), None), 0)
        self.assertIn(("POST", runner.RESTART), hub.seen)
        self.assertNotIn(("POST", f"/api/runner/{QUEUED}/claim"), hub.seen)
        drain.clear(self.approvals, install.pid)
        with contextlib.redirect_stderr(io.StringIO()):
            runner.serve(runner.arguments(self.arguments(hub, "--interval", "0.1", "--once")), None)
        self.assertIn(("POST", f"/api/runner/{QUEUED}/claim"), hub.seen)
        self.assertEqual([body["code"] for job_id, body in hub.reports if job_id == QUEUED and body["code"] is not None], [0])

    def once(self, jobs: list[dict]) -> str:
        """Returns:
            What a runner that polls a hub with these jobs once prints.
        """
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            runner.serve(runner.arguments(self.arguments(self.hub(jobs), "--interval", "0.1", "--once")), None)
        return stderr.getvalue()

    def test_a_job_the_runner_cannot_read_is_told_with_its_reason(self):
        self.assertRegex(self.once([{"task": "operator/x"}]), r"runner: the waiting rows are not run: KeyError: 'id'; the next cycle tries it again")
        self.assertNotIn("not run", self.once([self.job(QUEUED, "true")]))

    def test_a_fault_of_one_step_is_told_once_until_it_changes_and_ends_no_other_step(self):
        steps, faults, ran = runner.runnercall.Steps(), iter(["a", "a", "b", None, "b"]), []

        def step() -> None:
            fault = next(faults)
            if fault is not None:
                raise ValueError(fault)

        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            for _ in range(5):
                steps.run("first", step)
                steps.run("second", lambda: ran.append(1))
        self.assertEqual([line.split(";")[0] for line in stderr.getvalue().splitlines()], ["runner: first: ValueError: a", "runner: first: ValueError: b", "runner: first: ValueError: b"])
        self.assertEqual(len(ran), 5)

    def test_a_runner_asked_to_restart_keeps_its_running_row_and_its_result_and_exits_once_it_ended(self):
        release = self.base / "release"
        hub = self.hub([self.job(RUNNING, f"{sys.executable} {STUBS / 'hub' / 'runner' / 'row-await.py'} {release} 60")])
        ended: list[int] = []
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            serving = threading.Thread(target=lambda: ended.append(runner.serve(runner.arguments(self.arguments(hub, "--interval", "1")), None)), daemon=True)
            serving.start()
            deadline = time.monotonic() + 20
            while ("POST", f"/api/runner/{RUNNING}/claim") not in hub.seen and time.monotonic() < deadline:
                time.sleep(0.05)
            hub.jobs[:] = []
            with drain.locked(self.approvals, False) as folder:
                runner.verifier.write_at(folder, drain.SWAP, {"at": time.time()})
            serving.join(3)
            self.assertTrue(serving.is_alive())
            release.touch()
            serving.join(20)
        self.assertEqual((serving.is_alive(), ended), (False, [0]))
        self.assertEqual([body["code"] for job_id, body in hub.reports if job_id == RUNNING and body["code"] is not None], [0])
        self.assertIn("runner: no row and no hold left; it restarts on the newly installed code", stderr.getvalue())


class TestCli(DrainCase):
    def test_the_wait_names_the_running_row_and_ends_once_it_ended(self):
        self.marker(RUNNING, os.getpid())
        self.marker(WAITING, os.getpid())
        self.stamp(WAITING, '{"pid": null}')
        install = subprocess.Popen(["sleep", "120"])
        self.addCleanup(install.wait)
        self.addCleanup(install.kill)
        client = str(runner.ROW_DIR / "drain.py")
        self.assertEqual(subprocess.run([sys.executable, "-B", client, "set", str(self.approvals), str(self.state), str(install.pid)], check=False).returncode, 0)
        waiter = subprocess.Popen([sys.executable, "-B", client, "wait", str(self.approvals), str(self.state), str(install.pid)], stdout=subprocess.PIPE, text=True)
        self.addCleanup(waiter.wait)
        self.addCleanup(waiter.kill)
        first = waiter.stdout.readline()
        self.assertEqual(first, f"skills: draining the runner: waits for 1 running hub rows (operator/a, job {RUNNING}); 1 waiting in the queue stay queued\n")
        (self.markers / f"{RUNNING}.json").unlink()
        self.assertEqual(waiter.wait(15), 0)
        self.assertEqual(waiter.stdout.read(), "skills: drained the runner; 1 hub rows waiting in the queue stay queued\n")

    def test_the_wait_stops_once_its_install_no_longer_holds_the_drain(self):
        self.marker(RUNNING, os.getpid())
        install = self.process()
        drain.take(self.approvals, install.pid, time.time())
        waiter = subprocess.Popen([sys.executable, "-B", str(runner.ROW_DIR / "drain.py"), "wait", str(self.approvals), str(self.state), str(install.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        self.addCleanup(waiter.wait)
        self.addCleanup(waiter.kill)
        time.sleep(1.5)
        self.assertIsNone(waiter.poll())
        install.send_signal(signal.SIGKILL)
        install.wait()
        self.assertEqual(waiter.wait(15), 1)
        self.assertIn("the drain ended before the running hub rows did", waiter.stderr.read())


if __name__ == "__main__":
    unittest.main()
