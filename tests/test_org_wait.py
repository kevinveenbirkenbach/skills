from __future__ import annotations

import importlib.util
import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
WAIT = REPO_ROOT / "skills" / "kvb-ci-observe" / "scripts" / "wait.py"


def _load():
    spec = importlib.util.spec_from_file_location("org_wait", WAIT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


wait = _load()


class Clock:
    def __init__(self, actions):
        self.now, self.sleeps, self.actions = 0.0, [], list(actions)

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds
        if self.actions:
            action = self.actions.pop(0)
            if action:
                action()


class WaitCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)
        patch = mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": str(self.dir / "council"), "CLAUDE_CODE_REMOTE": ""})
        patch.start()
        self.addCleanup(patch.stop)
        (self.dir / "council").mkdir(mode=0o700)

    def council(self, name: str, data: dict) -> None:
        (self.dir / "council" / name).write_text(json.dumps(data), encoding="utf-8")

    def run_watch(self, probes, actions, timeout):
        clock, out = Clock(actions), io.StringIO()
        err = io.StringIO()
        with redirect_stderr(err):
            code = wait.watch(probes, 10, timeout, clock, out)
        return code, out.getvalue(), err.getvalue(), clock


class TestProbes(WaitCase):
    def test_queue_reports_status_and_absent(self):
        self.council("queue.json", {"entries": [{"id": "gate-1", "status": "waiting"}]})
        self.assertEqual(wait.read("queue:gate-1"), "waiting")
        self.assertEqual(wait.read("queue:gate-2"), "absent")

    def test_queue_without_store_is_absent(self):
        self.assertEqual(wait.read("queue:gate-1"), "absent")

    def test_row_reports_status_failed_and_absent(self):
        self.council("rasci.json", {"operator/push": {"status": "queued"}, "operator/bad": {"status": "stopped", "failed": {"why": "x"}}})
        self.assertEqual(wait.read("row:push"), "queued")
        self.assertEqual(wait.read("row:bad"), "stopped/failed")
        self.assertEqual(wait.read("row:none"), "absent")

    def test_log_counts_matching_lines_and_missing_is_zero(self):
        path = self.dir / "a.log"
        self.assertEqual(wait.read(f"log:{path}:ERROR"), "0")
        path.write_text("ok\nERROR 1\nERROR 2\n", encoding="utf-8")
        self.assertEqual(wait.read(f"log:{path}:^ERROR"), "2")

    def test_log_regex_may_hold_a_colon(self):
        path = self.dir / "a.log"
        path.write_text("a:b\nc\n", encoding="utf-8")
        self.assertEqual(wait.read(f"log:{path}:a:b"), "1")

    def test_ref_gives_the_commit_sha(self):
        repo = self.dir / "repo"
        repo.mkdir()
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], cwd=repo, check=True)
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(wait.read(f"ref:{repo}:main"), sha)
        self.assertEqual(wait.read(f"ref:{repo}:HEAD"), sha)
        with self.assertRaises(wait.Unreadable):
            wait.read(f"ref:{repo}:nope")
        with self.assertRaises(wait.Unreadable):
            wait.read(f"ref:{repo}:--all")

    def test_mtime_changes_and_missing_is_absent(self):
        path = self.dir / "f"
        self.assertEqual(wait.read(f"mtime:{path}"), "absent")
        path.write_text("x", encoding="utf-8")
        os.utime(path, ns=(1, 1_000))
        self.assertEqual(wait.read(f"mtime:{path}"), "1000")


class TestWatch(WaitCase):
    def test_timeout_exits_zero_and_prints_nothing(self):
        path = self.dir / "f"
        path.write_text("x", encoding="utf-8")
        code, out, err, clock = self.run_watch([f"mtime:{path}"], [], 35)
        self.assertEqual((code, out, err), (0, "", ""))
        self.assertEqual(clock.sleeps, [10, 10, 10])

    def test_change_exits_ten_with_exact_lines(self):
        log = self.dir / "a.log"
        log.write_text("ERROR\n", encoding="utf-8")
        self.council("queue.json", {"entries": [{"id": "gate-1", "status": "waiting"}]})

        def change():
            log.write_text("ERROR\nERROR\n", encoding="utf-8")

        code, out, _, clock = self.run_watch(
            ["queue:gate-1", f"log:{log}:ERROR", "row:x"], [None, change], 100
        )
        self.assertEqual(code, 10)
        self.assertEqual(out, f"log:{log}:ERROR: 1 -> 2\n")
        self.assertEqual(clock.sleeps, [10, 10])

    def test_every_changed_probe_prints_one_line(self):
        self.council("queue.json", {"entries": [{"id": "gate-1", "status": "waiting"}]})
        path = self.dir / "f"

        def change():
            self.council("queue.json", {"entries": []})
            path.write_text("x", encoding="utf-8")

        code, out, _, _ = self.run_watch(["queue:gate-1", f"mtime:{path}"], [change], 100)
        self.assertEqual(code, 10)
        lines = out.splitlines()
        self.assertEqual(lines[0], "queue:gate-1: waiting -> absent")
        self.assertRegex(lines[1], rf"^mtime:{path}: absent -> [0-9]+$")

    def test_unreadable_baseline_exits_three_with_one_stderr_line(self):
        code, out, err, clock = self.run_watch([f"ref:{self.dir}:main"], [], 100)
        self.assertEqual((code, out, clock.sleeps), (3, "", []))
        self.assertEqual(len(err.splitlines()), 1)
        self.assertTrue(err.startswith("wait: "))

    def test_probe_unreadable_after_baseline_counts_as_change(self):
        self.council("queue.json", {"entries": []})

        def corrupt():
            (self.dir / "council" / "queue.json").write_text("{", encoding="utf-8")

        code, out, _, _ = self.run_watch(["queue:gate-1"], [corrupt], 100)
        self.assertEqual((code, out), (10, "queue:gate-1: absent -> unreadable\n"))


class TestMain(WaitCase):
    def test_unknown_probe_is_a_usage_error(self):
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(wait.main(["--interval", "5", "--timeout", "50", "bogus:x"]), 2)
        self.assertIn("bogus:x", err.getvalue())

    def test_main_runs_the_watch(self):
        with mock.patch.object(wait, "watch", return_value=0) as run:
            self.assertEqual(wait.main(["--interval", "5", "--timeout", "50", "mtime:/x"]), 0)
        run.assert_called_once_with(["mtime:/x"], 5.0, 50.0, wait.time, wait.sys.stdout)

    def test_flags_are_required(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
            wait.main(["mtime:/x"])
        self.assertEqual(raised.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
