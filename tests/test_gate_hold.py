from __future__ import annotations

import contextlib
import fcntl
import io
import os
import signal
import subprocess
import sys
import time
import unittest

from _gate_support import RUN_LOCK, SCRIPT, SYNC_LOCK, WorktreeLockCase, load_gate
from stubs import STUBS

SYNC_HOLDER = "4242\thotfix.py sync --task t\n"
COUNTING_CHILD = (
    "import os, signal, sys, time\n"
    "got = []\n"
    "signal.signal(signal.SIGINT, lambda signum, frame: got.append(signum))\n"
    "with open(sys.argv[1] + '.tmp', 'w', encoding='utf-8') as out:\n"
    "    out.write(str(os.getpid()))\n"
    "os.replace(sys.argv[1] + '.tmp', sys.argv[1])\n"
    "while not got:\n"
    "    time.sleep(0.05)\n"
    "time.sleep(0.5)\n"
    "sys.exit(10 + len(got))\n"
)


class TestWorktreeLock(WorktreeLockCase):
    def test_a_lock_or_command_that_cannot_start_ends_the_hold_non_zero(self):
        marker = self.root / "ran"
        locks = self.lock(RUN_LOCK).parent
        locks.chmod(0o500)
        self.addCleanup(locks.chmod, 0o700)
        unwritable = self.gate("hold", "--repo", str(self.repo), "--", "touch", str(marker))
        locks.chmod(0o700)
        missing = self.gate("hold", "--repo", str(self.repo), "--", str(self.root / "no-such-command"))
        for result, message in (
            (unwritable, f"gate: cannot open the worktree lock {locks / RUN_LOCK}: Permission denied"),
            (missing, "gate: cannot start"),
        ):
            with self.subTest(message):
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(message, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
        self.assertFalse(marker.exists())

    def lock_free(self) -> bool:
        return self.free(self.lock(RUN_LOCK))

    def test_a_busy_worktree_makes_run_and_hold_exit_75_naming_the_holder(self):
        with open(self.lock(RUN_LOCK), "a", encoding="utf-8") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            lock.write("4242\tgate.py hold -- make deploy\n")
            lock.flush()
            run = self.run_targets("test-a", extra=())
            hold = self.gate("hold", "--repo", str(self.repo), "--", "true")
        for result in (run, hold):
            with self.subTest(command=result.args[2]):
                self.assertEqual(result.returncode, 75, result.stderr)
                self.assertIn(f"another gate.py run or hold holds {self.repo} (pid 4242: gate.py hold -- make deploy)",
                              result.stderr)
        self.assertEqual(self.run_targets("test-a", extra=()).returncode, 0)
        self.assertIn(f"\tgate.py run --repo {self.repo} --target test-a\n",
                      self.lock(RUN_LOCK).read_text(encoding="utf-8"))

    def test_hold_passes_the_commands_own_exit_codes_through(self):
        for code in (1, 2, 3, 75):
            with self.subTest(code=code):
                result = self.gate("hold", "--repo", str(self.repo), "--", "sh", "-c", f"exit {code}")
                self.assertEqual(result.returncode, code)

    def test_hold_forwards_signals_to_the_command_and_waits_for_it(self):
        for name, signum, group, code in (
            ("SIGINT to the process group, as Ctrl-C sends it", signal.SIGINT, True, 11),
            ("SIGTERM to hold only", signal.SIGTERM, False, 128 + signal.SIGTERM),
            ("SIGHUP to hold only", signal.SIGHUP, False, 128 + signal.SIGHUP),
        ):
            with self.subTest(name):
                pid_file = self.root / f"child-{signum}.pid"
                holder = subprocess.Popen(
                    [sys.executable, str(SCRIPT), "hold", "--repo", str(self.repo), "--",
                     sys.executable, "-c", COUNTING_CHILD, str(pid_file)],
                    env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                    text=True, start_new_session=True,
                )
                self.addCleanup(holder.stderr.close)
                self.addCleanup(holder.wait)
                self.addCleanup(holder.kill)
                deadline = time.monotonic() + 30
                while not pid_file.exists():
                    self.assertIsNone(holder.poll())
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(0.05)
                child = int(pid_file.read_text(encoding="utf-8"))
                self.addCleanup(self.kill, child)
                (os.killpg if group else os.kill)(holder.pid, signum)
                returned = holder.wait(timeout=30)
                self.kill(child)
                err = holder.stderr.read()
                self.assertEqual(returned, code, err)
                self.assertNotIn("Traceback", err)
                self.assertTrue(self.lock_free())

    def test_hold_runs_the_command_in_the_worktree_under_the_lock(self):
        probe = (
            "import fcntl, os, sys\n"
            "with open(sys.argv[1], 'a', encoding='utf-8') as lock:\n"
            "    try:\n"
            "        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
            "    except BlockingIOError:\n"
            "        print('held', os.getcwd())\n"
            "sys.exit(5)\n"
        )
        result = self.gate("hold", "--repo", str(self.repo), "--", sys.executable, "-c", probe, str(self.lock(RUN_LOCK)))
        self.assertEqual((result.returncode, result.stdout), (5, f"held {self.repo}\n"), result.stderr)
        self.assertTrue(self.lock_free())
        result = self.gate("hold", "--repo", str(self.repo), "--", "sh", "-c", "kill -TERM $$")
        self.assertEqual(result.returncode, 128 + signal.SIGTERM)
        self.assertEqual(self.gate("hold", "--repo", str(self.repo)).returncode, 2)

    def test_an_orphan_of_a_hold_keeps_both_locks(self):
        pid_file = self.root / "deploy.pid"
        git_lock = self.repo / ".git" / RUN_LOCK
        git_lock.touch(mode=0o600)
        holder = subprocess.Popen(
            [sys.executable, str(SCRIPT), "hold", "--repo", str(self.repo), "--",
             "sh", str(STUBS / "skills" / "gate-hold-record-pid.sh"), str(pid_file)],
            env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        deadline = time.monotonic() + 30
        while not pid_file.exists():
            self.assertIsNone(holder.poll())
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.05)
        deploy = int(pid_file.read_text(encoding="utf-8"))
        self.addCleanup(self.kill, deploy)
        holder.kill()
        holder.wait()
        self.assertFalse(self.free(git_lock), "the git dir lock died with the hold")
        result = self.run_targets("test-a", extra=())
        self.assertEqual(result.returncode, 75)
        self.assertIn(f"another gate.py run or hold holds {self.repo} (pid {holder.pid}: "
                      f"gate.py hold --repo {self.repo} -- sh {STUBS / 'skills' / 'gate-hold-record-pid.sh'}", result.stderr)
        self.kill(deploy)
        deadline = time.monotonic() + 30
        while not (self.lock_free() and self.free(git_lock)):
            self.assertLess(time.monotonic(), deadline, "the killed deploy kept a lock")
            time.sleep(0.05)
        self.assertEqual(self.run_targets("test-a", extra=()).returncode, 0)

    def kill(self, pid: int) -> None:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)

    def test_a_run_waits_for_a_running_sync_instead_of_failing(self):
        with (
            open(self.lock(SYNC_LOCK), "a", encoding="utf-8") as sync,
            open(self.lock(RUN_LOCK), "a", encoding="utf-8") as lock,
        ):
            fcntl.flock(sync, fcntl.LOCK_EX)
            sync.write(SYNC_HOLDER)
            sync.flush()
            fcntl.flock(lock, fcntl.LOCK_EX)
            run = subprocess.Popen(
                [sys.executable, str(SCRIPT), "run", "--repo", str(self.repo), "--target", "test-a",
                 "--log-dir", str(self.logs)],
                env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )
            self.addCleanup(run.wait)
            self.addCleanup(run.kill)
            self.assertEqual(
                run.stderr.readline(),
                f"gate: a hotfix.py sync merges in {self.repo} (pid 4242: hotfix.py sync --task t); waiting for it at "
                f"most {load_gate().SYNC_WAIT_SECONDS} s\n",
            )
        out, err = run.communicate(timeout=60)
        self.assertEqual(run.returncode, 0, err)
        self.assertTrue(out.startswith("green\ttest-a\t"), out)

    def test_a_sync_outlasting_the_wait_ends_it_with_75_naming_the_sync(self):
        gate = load_gate()
        gate.SYNC_WAIT_SECONDS = 1
        with open(self.lock(SYNC_LOCK), "a", encoding="utf-8") as sync:
            fcntl.flock(sync, fcntl.LOCK_EX)
            sync.write(SYNC_HOLDER)
            sync.flush()
            with (
                contextlib.redirect_stderr(io.StringIO()) as err,
                self.assertRaises(SystemExit) as raised,
                gate.worktree_lock(self.repo, ["gate.py", "hold"], []),
            ):
                self.fail("the worktree lock was taken during a sync")
        self.assertEqual(raised.exception.code, 75)
        self.assertIn(f"a hotfix.py sync still holds {self.repo} after 1 s (pid 4242: hotfix.py sync --task t)",
                      err.getvalue())
        self.assertTrue(self.lock_free())


if __name__ == "__main__":
    unittest.main()
