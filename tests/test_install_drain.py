from __future__ import annotations

import json
import os
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from hub_support import REPO_ROOT, runner
from test_orchestrator_migration import HOST_SCRIPTS, SCRIPT, STUB

drain = runner.drain
NAME = "kvb-orchestrator"
RUNNER = f"{NAME}-runner.service"
RESTART = ["systemctl", "--user", "restart", RUNNER]
RUNNING = "a" * 16
WAITING = ("b" * 16, "c" * 16, "e" * 16)


class TestInstallDrain(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "home"
        stubs = self.root / "bin"
        stubs.mkdir()
        (stubs / "stub").write_text(STUB, encoding="utf-8")
        (stubs / "stub").chmod(0o755)
        for tool in ("docker", "claude", "systemctl", "systemd-run"):
            (stubs / tool).symlink_to("stub")
        self.calls = self.root / "stub.json"
        self.calls.write_text(json.dumps({"calls": [], "images": [], "mcp": {}, "enabled": [RUNNER]}), encoding="utf-8")
        self.env = {**os.environ, "HOME": str(self.home), "PATH": f"{stubs}:{os.environ['PATH']}", "STUB_STATE": str(self.calls), "AGENTS_COUNCIL_ROOT": str(self.root / "council"),
                    "PKGMGR_REPO": str(self.root / "no-pkgmgr"), "KVB_MANAGED_SETTINGS": str(self.root / "no-managed-settings.json")}
        self.env.pop("XDG_STATE_HOME", None)
        for script in HOST_SCRIPTS:
            installed = self.home / ".claude" / "skills" / script
            installed.parent.mkdir(parents=True, exist_ok=True)
            installed.write_text((REPO_ROOT / "skills" / script).read_text(encoding="utf-8"), encoding="utf-8")
        self.installed = self.home / ".local" / "share" / NAME / "client" / "drain.py"
        self.installed.parent.mkdir(parents=True)
        self.installed.write_text("", encoding="utf-8")
        self.state = self.home / ".local" / "state" / NAME
        (self.state / drain.MARKERS).mkdir(parents=True)
        self.approvals = self.home / ".local" / "state" / f"{NAME}-approvals"
        self.approvals.mkdir(mode=0o700)
        self.log = self.root / "install.log"

    def marker(self, job_id: str, stamp: dict | None) -> None:
        (self.state / drain.MARKERS / f"{job_id}.json").write_text(json.dumps({"pid": os.getpid(), "job": job_id, "task": f"operator/{job_id[0]}", "started": 0}), encoding="utf-8")
        if stamp is not None:
            path = drain.stamp_of(self.approvals, job_id)
            path.parent.mkdir(mode=0o700, exist_ok=True)
            path.write_text(json.dumps(stamp), encoding="utf-8")

    def start(self) -> subprocess.Popen:
        with self.log.open("w", encoding="utf-8") as out:
            install = subprocess.Popen(["bash", str(SCRIPT), "install"], env=self.env, stdout=out, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(install.wait)
        self.addCleanup(lambda: install.poll() is None and install.kill())
        return install

    def run_install(self) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", str(SCRIPT), "install"], env=self.env, capture_output=True, text=True, timeout=180, check=False)

    def logged(self, words: str) -> str:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            text = self.log.read_text(encoding="utf-8")
            if words in text:
                return text
            time.sleep(0.1)
        self.fail(f"{words!r} never reached the install log: {self.log.read_text(encoding='utf-8')}")

    def stub_calls(self) -> list[list[str]]:
        return json.loads(self.calls.read_text(encoding="utf-8"))["calls"]

    def flag(self) -> dict | None:
        path = self.approvals / drain.FLAG
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def test_the_install_waits_for_the_running_row_only_then_installs_and_ends_the_drain(self):
        self.marker(RUNNING, None)
        for job_id in WAITING:
            self.marker(job_id, {"pid": None})
        install = self.start()
        self.logged(f"skills: draining the runner: waits for 1 running hub rows (operator/a, job {RUNNING}); 3 waiting in the queue stay queued")
        self.assertEqual((self.flag()["pid"], self.stub_calls()), (install.pid, []))
        time.sleep(1.5)
        self.assertEqual((install.poll(), self.stub_calls()), (None, []))
        (self.state / drain.MARKERS / f"{RUNNING}.json").unlink()
        self.assertEqual(install.wait(180), 0, self.log.read_text(encoding="utf-8"))
        text = self.log.read_text(encoding="utf-8")
        self.assertIn("skills: drained the runner; 3 hub rows waiting in the queue stay queued", text)
        self.assertIn(f"skills: the runner holds 3 hub rows (operator/b, job {WAITING[0]}; operator/c, job {WAITING[1]}; operator/e, job {WAITING[2]})", text)
        calls = self.stub_calls()
        self.assertIn(["docker", "compose", "--file", str(self.home / ".local" / "share" / NAME / "compose.yml"), "build"], calls)
        self.assertNotIn(RESTART, calls)
        self.assertEqual((self.flag(), (self.approvals / drain.SWAP).exists()), (None, True))
        self.assertEqual(sorted(path.name for path in (self.state / drain.MARKERS).iterdir()), [f"{job_id}.json" for job_id in WAITING])

    def test_a_runner_that_holds_no_row_is_restarted_by_the_install_at_once(self):
        done = self.run_install()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("skills: drained the runner; 0 hub rows waiting in the queue stay queued", done.stdout)
        self.assertIn(RESTART, self.stub_calls())
        self.assertEqual((self.flag(), (self.approvals / drain.SWAP).exists()), (None, False))

    def test_a_failed_install_ends_the_drain_and_says_so(self):
        state = json.loads(self.calls.read_text(encoding="utf-8"))
        self.calls.write_text(json.dumps({**state, "fail_build": True}), encoding="utf-8")
        done = self.run_install()
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("building the Orchestrator failed", done.stderr)
        self.assertIn("skills: the install failed (exit 1); the drain ended, the runner claims rows again", done.stderr)
        self.assertIsNone(self.flag())

    def test_a_signal_during_the_drain_ends_it_and_installs_nothing(self):
        self.marker(RUNNING, None)
        install = self.start()
        self.logged("skills: draining the runner: waits for 1 running hub rows")
        self.assertEqual(self.flag()["pid"], install.pid)
        install.send_signal(signal.SIGTERM)
        self.assertNotEqual(install.wait(30), 0)
        self.assertIsNone(self.flag())
        self.assertEqual(self.stub_calls(), [])
        self.assertTrue((self.state / drain.MARKERS / f"{RUNNING}.json").exists())

    def test_a_second_install_is_refused_while_the_first_drains_and_a_crashed_ones_flag_does_not_block(self):
        first = subprocess.Popen(["sleep", "120"])
        self.addCleanup(first.wait)
        self.addCleanup(first.kill)
        self.assertIsNone(drain.take(self.approvals, first.pid, time.time()))
        done = self.run_install()
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn(f"skills: another install drains the runner (pid {first.pid}, since ", done.stderr)
        self.assertEqual((self.flag()["pid"], self.stub_calls()), (first.pid, []))
        first.kill()
        first.wait()
        passed = self.run_install()
        self.assertEqual(passed.returncode, 0, passed.stderr)
        self.assertIsNone(self.flag())

    def test_an_install_run_as_a_hub_row_never_waits_for_its_own_row(self):
        self.marker(RUNNING, {"pid": os.getpid()})
        done = self.run_install()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(f"skills: the runner holds 1 hub rows (operator/a, job {RUNNING})", done.stdout)
        self.assertNotIn(RESTART, self.stub_calls())

    def test_bootstrap_an_installed_runner_without_the_drain_refuses_like_idle_before_any_call(self):
        self.installed.unlink()
        self.marker(WAITING[0], {"pid": None})
        done = self.run_install()
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn(f"a hub row runs (operator/b, job {WAITING[0]}): the install would stop the runner and kill it; run the install in a terminal once no row runs", done.stderr)
        self.assertEqual((self.flag(), self.stub_calls()), (None, []))
        self.installed.write_text("", encoding="utf-8")
        passed = self.run_install()
        self.assertEqual(passed.returncode, 0, passed.stderr)
        self.assertNotIn(RESTART, self.stub_calls())

    def owner(self) -> subprocess.Popen:
        owner = subprocess.Popen(["sleep", "120"])
        self.addCleanup(owner.wait)
        self.addCleanup(owner.kill)
        self.env["KVB_INSTALL_DRAIN_PID"] = str(owner.pid)
        return owner

    def test_an_install_inside_the_drain_of_make_install_joins_it_and_leaves_the_flag_to_its_owner(self):
        owner = self.owner()
        self.assertIsNone(drain.take(self.approvals, owner.pid, time.time()))
        self.marker(WAITING[0], {"pid": None})
        done = self.run_install()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(f"skills: the runner holds 1 hub rows (operator/b, job {WAITING[0]})", done.stdout)
        self.assertEqual((self.flag()["pid"], RESTART in self.stub_calls()), (owner.pid, False))

    def test_an_inherited_drain_its_owner_does_not_hold_stops_the_install_before_any_call(self):
        self.owner()
        done = self.run_install()
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("skills: the drain ended before the running hub rows did; the install stops", done.stderr)
        self.assertEqual((self.flag(), self.stub_calls()), (None, []))


if __name__ == "__main__":
    unittest.main()
