from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from _git_witness import program, witness
from test_rasci import RASCI, REPO_ROOT

REBOOT = REPO_ROOT / "skills" / "kvb-org-rasci" / "scripts" / "reboot_check.py"
spec = importlib.util.spec_from_file_location("kvb_test_reboot_check", REBOOT)
reboot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reboot)

BEFORE = "2000-01-01T00:00:00+00:00"
AFTER = "2099-01-01T00:00:00+00:00"
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


class RebootCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.home = self.base / "home"
        self.root = self.base / "council"
        sessions = self.home / ".claude" / "sessions"
        sessions.mkdir(parents=True)
        self.root.mkdir()
        (sessions / "s1.json").write_text(json.dumps({"sessionId": "s1", "name": "One"}), encoding="utf-8")

    def env(self) -> dict[str, str]:
        return {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(self.home), "AGENTS_COUNCIL_ROOT": str(self.root)}

    def write(self, name: str, data: object) -> None:
        (self.root / name).write_text(json.dumps(data), encoding="utf-8")

    def run_script(self, script: Path, *args: str, stdin: str = "") -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(script), *args], input=stdin, capture_output=True, text=True, env=self.env(), cwd=self.base, check=False, timeout=120)


class TestAudit(RebootCase):
    def test_only_running_tasks_started_before_the_boot_are_listed_and_the_worker_filter_narrows_them(self):
        self.write("rasci.json", {
            "work/old": {"status": "running", "worker": "One", "start": BEFORE, "roles": {}},
            "work/new": {"status": "running", "worker": "One", "start": AFTER, "roles": {}},
            "work/done": {"status": "done", "worker": "One", "start": BEFORE, "end": BEFORE, "roles": {}},
            "work/other": {"status": "running", "worker": "Two", "start": BEFORE, "roles": {}},
        })
        done = self.run_script(RASCI, "audit", "--since-boot")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([line.split("\t")[1] for line in done.stdout.splitlines()], ["work/old", "work/other"])
        narrowed = self.run_script(RASCI, "audit", "--since-boot", "--worker", "One")
        self.assertEqual([line.split("\t")[1] for line in narrowed.stdout.splitlines()], ["work/old"])

    def test_nothing_before_the_boot_says_so(self):
        self.write("rasci.json", {"work/new": {"status": "running", "worker": "One", "start": AFTER, "roles": {}}})
        self.assertEqual(self.run_script(RASCI, "audit", "--since-boot").stdout.strip(), reboot.NOTHING)

    def test_audit_without_since_boot_is_a_usage_error(self):
        self.assertEqual(self.run_script(RASCI, "audit").returncode, 2)


class TestBrokenStore(RebootCase):
    def test_a_queue_nobody_can_read_after_the_boot_is_named_and_a_missing_one_is_nothing(self):
        self.assertIn("nothing left behind for One", self.run_script(REBOOT, "run", "--agent", "One").stdout)
        (self.root / "queue.json").write_text('{"entries": [', encoding="utf-8")
        done = self.run_script(REBOOT, "run", "--agent", "One")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(f"unread\t{self.root / 'queue.json'}\t", done.stdout)


class TestFindings(unittest.TestCase):
    def test_failed_rows_of_the_agent_and_every_restart_failure_are_listed(self):
        tasks = {
            "operator/mine": {"status": "stopped", "failed": {"why": "exit 1"}, "sessions": {"One": "s1"}},
            "operator/restart": {"status": "stopped", "failed": {"why": "the runner restarted while this job ran; run the row again"}, "sessions": {"Two": "s2"}},
            "operator/theirs": {"status": "stopped", "failed": {"why": "exit 1"}, "sessions": {"Two": "s2"}},
            "operator/open": {"status": "queued", "sessions": {"One": "s1"}},
        }
        self.assertEqual([line.split("\t")[1] for line in reboot.failed_rows(tasks, "One", "s1")], ["operator/mine", "operator/restart"])

    def test_queue_jobs_of_the_agent_enqueued_before_the_boot_are_dead_and_later_ones_are_not(self):
        store = {"entries": [
            {"id": "a", "status": "waiting", "name": "One", "enqueued": 10, "cmd": "make test"},
            {"id": "b", "status": "active", "session": "s1", "enqueued": 10},
            {"id": "c", "status": "waiting", "name": "One", "enqueued": 500},
            {"id": "d", "status": "waiting", "name": "Two", "enqueued": 10},
        ]}
        self.assertEqual([line.split("\t")[1] for line in reboot.dead_jobs(store, "One", "s1", 100)], ["a", "b"])
        self.assertEqual(reboot.dead_jobs({"entries": "x"}, "One", "s1", 100), [])

    def test_the_mark_of_an_agent_lies_in_its_log_directory_with_a_safe_name(self):
        self.assertEqual(reboot.mark_of(Path("/r"), "Stage 2.0"), Path("/r/logs/Stage 2.0/reboot-check.json"))
        self.assertEqual(reboot.mark_of(Path("/r"), "../x"), Path("/r/logs/_x/reboot-check.json"))

    def test_a_tree_with_unstaged_work_is_listed_and_a_clean_pushed_one_is_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            env = {**os.environ, **GIT_ENV}
            subprocess.run(["git", "init", "-q", str(tree)], check=True, env=env)
            (tree / "f").write_text("a", encoding="utf-8")
            subprocess.run(["git", "add", "f"], cwd=tree, check=True, env=env)
            subprocess.run(["git", "commit", "-qm", "c"], cwd=tree, check=True, env=env)
            (tree / "f").write_text("b", encoding="utf-8")
            line = reboot.tree_line(tree)
        self.assertIn("unstaged=1", line)
        self.assertIn("push state unknown", line)
        self.assertIsNone(reboot.tree_line(Path("/nonexistent-tree")))

    def test_a_look_at_a_tree_starts_no_program_its_settings_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            base, tree, env = Path(tmp), Path(tmp) / "tree", {**os.environ, **GIT_ENV}
            subprocess.run(["git", "init", "-q", str(tree)], check=True, env=env)
            (tree / "f").write_text("a", encoding="utf-8")
            subprocess.run(["git", "add", "f"], cwd=tree, check=True, env=env)
            subprocess.run(["git", "commit", "-qm", "c"], cwd=tree, check=True, env=env)
            seen = witness(tree, base)
            for name in ("filter.probe.clean", "filter.probe.process"):
                subprocess.run(["git", "config", "--local", name, str(program(base))], cwd=tree, check=True, env=env)
            (tree / ".git" / "info" / "attributes").write_text("* filter=probe diff=probe\n", encoding="utf-8")
            (tree / "f").write_text("b", encoding="utf-8")
            line = reboot.tree_line(tree)
            self.assertFalse(seen.exists())
        self.assertIn("staged=0\tunstaged=1", line)

    def test_unstaged_counts_every_change_of_the_whole_tree_and_no_untouched_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree, env = Path(tmp), {**os.environ, **GIT_ENV}
            subprocess.run(["git", "init", "-q", str(tree)], check=True, env=env)
            (tree / "below").mkdir()
            for name in ("kept", "changed", "deleted", "zz-last", "sp ace\n\u00fc", "below/kept"):
                (tree / name).write_text("a", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=tree, check=True, env=env)
            self.assertEqual(reboot.unstaged(tree / "below"), 0)
            (tree / "changed").write_text("bb", encoding="utf-8")
            (tree / "deleted").unlink()
            self.assertEqual(reboot.unstaged(tree / "below"), 2)
            (tree / "zz-last").write_text("bb", encoding="utf-8")
            self.assertEqual(reboot.unstaged(tree), 3)


class TestHook(RebootCase):
    def test_a_link_in_place_of_the_mark_or_its_folder_is_never_written_through(self):
        event = json.dumps({"session_id": "s1", "hook_event_name": "SessionStart"})
        logs, outside = self.root / "logs", self.base / "outside"
        outside.mkdir()
        (outside / "mine").write_text("mine", encoding="utf-8")
        (logs / "One").mkdir(parents=True)
        (logs / "One" / reboot.MARK).symlink_to(outside / "mine")
        self.assertEqual(self.run_script(REBOOT, "hook", stdin=event).returncode, 0)
        self.assertEqual((outside / "mine").read_text(encoding="utf-8"), "mine")
        (logs / "One").rename(logs / "was")
        (logs / "One").symlink_to(outside)
        self.assertEqual(self.run_script(REBOOT, "hook", stdin=event).returncode, 0)
        self.assertEqual([path.name for path in outside.iterdir()], ["mine"])

    def test_a_pipe_in_place_of_the_mark_does_not_hold_the_session_up(self):
        mark = self.root / "logs" / "One" / reboot.MARK
        mark.parent.mkdir(parents=True)
        os.mkfifo(mark)
        event = json.dumps({"session_id": "s1", "hook_event_name": "SessionStart"})
        self.assertEqual(self.run_script(REBOOT, "hook", stdin=event).returncode, 0)
        self.assertTrue(mark.is_file())

    def test_the_hook_reports_once_per_boot_and_stays_silent_on_the_second_start(self):
        self.write("rasci.json", {"operator/mine": {"status": "stopped", "failed": {"why": "exit 1"}, "sessions": {"One": "s1"}, "roles": {}}})
        event = json.dumps({"session_id": "s1", "hook_event_name": "SessionStart"})
        first = self.run_script(REBOOT, "hook", stdin=event)
        self.assertEqual(first.returncode, 0, first.stderr)
        context = json.loads(first.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("operator/mine", context)
        self.assertTrue((self.root / "logs" / "One" / reboot.MARK).is_file())
        second = self.run_script(REBOOT, "hook", stdin=event)
        self.assertEqual((second.returncode, second.stdout), (0, ""))

    def test_a_broken_event_never_fails_the_session_start(self):
        done = self.run_script(REBOOT, "hook", stdin="{not json")
        self.assertEqual((done.returncode, done.stdout), (0, ""))

    def test_run_reports_whatever_the_last_check_and_names_an_empty_result(self):
        done = self.run_script(REBOOT, "run", "--agent", "One")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), "reboot check: nothing left behind for One")


if __name__ == "__main__":
    unittest.main()
