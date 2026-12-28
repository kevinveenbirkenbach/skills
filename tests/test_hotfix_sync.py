from __future__ import annotations

import contextlib
import fcntl
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path

from _hotfix_support import LOCK_BASE, REPO_ROOT, HotfixCase, gate_locks
from stubs import STUBS, stub

GATE = REPO_ROOT / "skills" / "kvb-check-gate" / "scripts" / "gate.py"
RUN_LOCK = "kvb-gate-run.lock"
SYNC_LOCK = "kvb-gate-sync.lock"


def gate_lock(worktree: Path, name: str) -> Path:
    LOCK_BASE.mkdir(mode=0o700, exist_ok=True)
    gate_locks(worktree).mkdir(mode=0o700, exist_ok=True)
    return gate_locks(worktree) / name


class TestHotfix(HotfixCase):
    def contains(self, repo: Path, sha: str) -> bool:
        return subprocess.run(
            ["git", "merge-base", "--is-ancestor", sha, "HEAD"], cwd=repo, env=self.env, capture_output=True,
            check=False,
        ).returncode == 0

    def test_sync_merges_main_then_the_base_chain_and_skips_contained_refs(self):
        hooks = self.work / ".git" / "hooks"
        for hook in ("pre-merge-commit", "commit-msg"):
            stub("exit/1.sh", hooks / hook)
        result = self.sync(self.work, "work/side")
        self.assertEqual(self.merges(result), [["merged", "origin/main"], ["merged", "line"]])
        self.assertEqual(result.stdout.splitlines()[1].split("\t")[2], self.head(self.work))
        for name in ("db.txt", "line2.txt", "side.txt"):
            self.assertTrue((self.work / name).is_file(), name)
        self.assertEqual(self.git(self.work, "rev-list", "--count", "--merges", "HEAD").strip(), "2")
        self.assertEqual(self.git(self.work, "log", "--merges", "--format=%(trailers:key=Created-with,valueonly)").split(),
                         ["https://s.veen.world/skills"] * 2)
        self.assertEqual(self.merges(self.sync(self.work, "work/side")), [["contained", "origin/main"],
                                                                            ["contained", "line"]])

        result = self.sync(self.feature, "work/feature")
        self.assertEqual((result.returncode, result.stdout), (0, f"merged\torigin/main\t{self.fix}\n"), result.stderr)

    def fake_flow(self, flow: dict) -> None:
        fake = stub("skills/hotfix/pkgmgr/print-flow.sh", self.base / "bin" / "pkgmgr")
        fake.with_name("pkgmgr.json").write_text(json.dumps(flow), encoding="utf-8")
        self.env["PATH"] = f"{fake.parent}:/usr/bin:/bin"
        (self.work / ".git" / "pkgmgr").mkdir()
        (self.work / ".git" / "pkgmgr" / "flow.yml").write_text("read by pkgmgr only\n", encoding="utf-8")

    def test_sync_starts_no_pkgmgr_without_a_flow_file(self):
        fake = stub("skills/hotfix/pkgmgr/mark-ran.sh", self.base / "bin" / "pkgmgr")
        self.env["PATH"] = f"{fake.parent}:/usr/bin:/bin"
        self.assertEqual(self.merges(self.sync(self.work, "work/side")), [["merged", "origin/main"], ["merged", "line"]])
        self.assertFalse(fake.with_name("pkgmgr.ran").exists())

    def test_sync_merges_the_pull_list_of_the_merge_flow_after_the_base_chain(self):
        self.commit(self.feature, "feat.txt", "feat\n", "feature work")
        self.fake_flow({"source": "file", "pull": ["origin/main", "feature"], "push": ["line"], "warnings": []})
        result = self.sync(self.work, "work/side")
        self.assertEqual(self.merges(result), [["merged", "origin/main"], ["merged", "line"], ["merged", "feature"]])
        self.assertTrue((self.work / "feat.txt").is_file())

    def test_sync_refuses_an_invalid_merge_flow_before_any_merge(self):
        self.fake_flow({"source": "invalid", "pull": [], "push": [], "warnings": ["pkgmgr/flow.yml ignored: not a mapping"]})
        before = self.head(self.work)
        result = self.sync(self.work, "work/side")
        self.assertEqual((result.returncode, result.stdout), (2, ""))
        self.assertIn("is invalid", result.stderr)
        self.assertIn("not a mapping", result.stderr)
        self.assertEqual(self.head(self.work), before)

    def test_the_base_chain_follows_only_open_rows_of_this_repository(self):
        self.git(self.other, "branch", "line")
        gone = self.base / "gone"
        self.rasci("set", "work/gui", "--branch", "line", "--base", "feature", "--workdir", str(self.other))
        self.rasci("set", "work/old", "--branch", "line", "--base", "fix/db", "--workdir", str(self.work),
                   "--status", "done")
        self.rasci("set", "work/ghost", "--branch", "line", "--base", "feature", "--workdir", str(gone))
        result = self.sync(self.work, "work/side")
        self.assertEqual(self.merges(result), [["merged", "origin/main"], ["merged", "line"]])
        self.assertIn(f"work/ghost: workdir {gone} is no git repository, its base is not followed", result.stderr)

    def test_a_chain_row_without_workdir_counts_when_its_branch_resolves_here(self):
        self.rasci("set", "work/line", "--workdir", "", "--base", "feature")
        self.assertEqual(self.merges(self.sync(self.work, "work/side")),
                         [["merged", "origin/main"], ["merged", "line"], ["contained", "feature"]])
        self.rasci("set", "work/up", "--branch", "nowhere", "--base", "main")
        self.rasci("set", "work/side", "--base", "nowhere")
        before = self.head(self.work)
        result = self.sync(self.work, "work/side")
        self.assertEqual((result.returncode, result.stdout), (2, ""))
        self.assertIn("work/up records no workdir and its branch nowhere resolves neither as nowhere nor as "
                      f"origin/nowhere in {self.work}; record it with `rasci.py set work/up --workdir <dir>`",
                      result.stderr)
        self.assertEqual(self.head(self.work), before)

    def test_a_base_merges_from_whichever_of_origin_and_local_contains_the_other(self):
        self.git(self.work, "push", "-q", "origin", "line")
        upstream = self.git(self.work, "commit-tree", "line^{tree}", "-p", "line", "-m", "upstream").strip()
        self.git(self.work, "push", "-q", "origin", f"{upstream}:refs/heads/line")
        self.assertEqual(self.merges(self.sync(self.work, "work/side")),
                         [["merged", "origin/main"], ["merged", "origin/line"]])
        self.assertTrue(self.contains(self.work, upstream))

        ahead = self.git(self.work, "commit-tree", f"{upstream}^{{tree}}", "-p", upstream, "-m", "ahead").strip()
        self.git(self.work, "update-ref", "refs/heads/line", ahead)
        self.assertEqual(self.merges(self.sync(self.work, "work/side")),
                         [["contained", "origin/main"], ["merged", "line"]])

        apart = self.git(self.work, "commit-tree", f"{upstream}^{{tree}}", "-p", upstream, "-m", "apart").strip()
        self.git(self.work, "push", "-q", "origin", f"{apart}:refs/heads/line")
        before = self.head(self.work)
        result = self.sync(self.work, "work/side")
        self.assertEqual((result.returncode, result.stdout), (2, ""))
        self.assertIn("line and origin/line have diverged", result.stderr)
        self.assertEqual(self.head(self.work), before)

        self.git(self.work, "branch", "-D", "line")
        self.assertEqual(self.merges(self.sync(self.work, "work/side")),
                         [["contained", "origin/main"], ["merged", "origin/line"]])
        self.assertTrue(self.contains(self.work, apart))

    def test_sync_aborts_the_first_conflicting_merge_with_exit_4(self):
        line = self.base / "line"
        self.git(self.work, "worktree", "add", "-q", str(line), "line")
        self.commit(line, "side.txt", "other\n", "clashing line work")
        result = self.sync(self.work, "work/side")
        self.assertEqual(result.returncode, 4, result.stderr)
        self.assertEqual([row.split("\t")[0] for row in result.stdout.splitlines()], ["merged", "conflict"])
        self.assertEqual(result.stdout.splitlines()[1], "conflict\tline\tside.txt")
        self.assertIn("merging line conflicts in side.txt; merge aborted", result.stderr)
        self.assertFalse((self.work / ".git" / "MERGE_HEAD").exists())
        self.assertEqual(self.git(self.work, "status", "--porcelain", "--untracked-files=no"), "")
        self.assertTrue(self.contains(self.work, self.fix))
        self.assertFalse(self.contains(self.work, self.head(line)))

    def test_a_merge_failing_without_a_conflict_exits_2_with_gits_message(self):
        before = self.head(self.work)
        (self.work / "db.txt").write_text("untracked\n", encoding="utf-8")
        result = self.sync(self.work, "work/side")
        self.assertEqual((result.returncode, result.stdout), (2, ""))
        self.assertIn("untracked working tree files would be overwritten by merge", result.stderr)
        (self.work / "db.txt").unlink()
        self.git(self.work, "config", "commit.gpgsign", "true")
        self.git(self.work, "config", "gpg.program", "false")
        result = self.sync(self.work, "work/side")
        self.assertEqual((result.returncode, result.stdout), (2, ""))
        self.assertIn("gpg failed to sign the data", result.stderr)
        self.assertFalse((self.work / ".git" / "MERGE_HEAD").exists())
        self.assertEqual(self.git(self.work, "status", "--porcelain", "--untracked-files=no"), "")
        self.assertEqual(self.head(self.work), before)

    def test_sync_needs_the_tasks_branch_checked_out(self):
        before = self.head(self.work)
        self.git(self.work, "switch", "-q", "--detach")
        result = self.sync(self.work, "work/side")
        self.assertEqual(result.returncode, 2)
        self.assertIn(f"{self.work} has a detached HEAD checked out, work/side works on sidetree", result.stderr)
        self.git(self.work, "switch", "-q", "line")
        line = self.head(self.work)
        result = self.sync(self.work, "work/side")
        self.assertEqual(result.returncode, 2)
        self.assertIn(f"{self.work} has line checked out, work/side works on sidetree", result.stderr)
        self.assertEqual((self.git(self.work, "rev-parse", "sidetree").strip(), self.head(self.work)), (before, line))
        self.rasci("set", "work/loose")
        self.assertIn("work/loose records no branch", self.sync(self.work, "work/loose").stderr)

    def test_sync_refuses_while_a_gate_or_a_busy_process_holds_the_worktree(self):
        before = self.head(self.work)
        with open(gate_lock(self.work, RUN_LOCK), "a", encoding="utf-8") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            result = self.sync(self.work, "work/side")
        self.assertEqual(result.returncode, 2)
        self.assertIn(f"a gate.py run or hold holds {self.work}", result.stderr)
        git_lock = Path(self.git(self.work, "rev-parse", "--absolute-git-dir").strip()) / RUN_LOCK
        with open(git_lock, "a", encoding="utf-8") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            lock.write("4242\tgate.py hold -- make deploy\n")
            lock.flush()
            result = self.sync(self.work, "work/side")
        self.assertEqual(result.returncode, 2)
        self.assertIn(f"a gate.py run or hold or another sync holds the git dir lock of {self.work} "
                      "(last recorded pid 4242: gate.py hold -- make deploy, possibly stale)", result.stderr)
        config = self.base / "config.json"
        config.write_text(json.dumps({"busy_processes": ["sleep"]}), encoding="utf-8")
        self.env["AGENTS_COUNCIL_CONFIG"] = str(config)
        deploy = subprocess.Popen(["sleep", "60"], cwd=self.work)
        self.addCleanup(deploy.wait)
        self.addCleanup(deploy.kill)
        result = self.sync(self.work, "work/side")
        self.assertEqual(result.returncode, 2)
        self.assertIn(f"a busy process (watch.py busy_processes) runs in {self.work}", result.stderr)
        self.assertEqual(self.head(self.work), before)
        deploy.kill()
        deploy.wait()
        self.assertEqual(self.sync(self.work, "work/side").returncode, 0)

    def wait_for(self, path: Path, process: subprocess.Popen) -> None:
        deadline = time.monotonic() + 30
        while not path.exists():
            if process.poll() is not None:
                self.fail(f"exited {process.returncode} before {path} appeared: {process.stderr.read()}")
            self.assertLess(time.monotonic(), deadline, f"{path} never appeared")
            time.sleep(0.05)

    def kill(self, pid: int) -> None:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)

    def lock_free(self, lock: Path) -> bool:
        with open(lock, "a", encoding="utf-8") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return False
            return True

    def test_sync_refuses_while_an_orphan_of_gate_py_hold_runs_where_no_process_check_sees_it(self):
        before = self.head(self.work)
        pid_file, cwd_file = self.base / "deploy.pid", self.base / "deploy.pid.cwd"
        holder = subprocess.Popen(
            [sys.executable, str(GATE), "hold", "--repo", str(self.work), "--",
             "sh", str(STUBS / "skills" / "gate-hold-record-pid.sh"), str(pid_file)],
            env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
        )
        self.addCleanup(holder.stderr.close)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        self.wait_for(pid_file, holder)
        deploy = int(pid_file.read_text(encoding="utf-8"))
        self.addCleanup(self.kill, deploy)
        self.assertEqual(cwd_file.read_text(encoding="utf-8").strip(), str(self.work))
        holder.kill()
        holder.wait()
        result = self.sync(self.work, "work/side")
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn(f"a gate.py run or hold holds {self.work} (pid {holder.pid}: "
                      f"gate.py hold --repo {self.work} -- sh", result.stderr)
        self.assertEqual(self.head(self.work), before)
        lock = gate_lock(self.work, RUN_LOCK)
        os.kill(deploy, signal.SIGKILL)
        deadline = time.monotonic() + 30
        while not self.lock_free(lock):
            self.assertLess(time.monotonic(), deadline, "the killed deploy kept the lock")
            time.sleep(0.05)
        self.assertEqual(self.sync(self.work, "work/side").returncode, 0)

    def test_sync_fetches_before_the_locks_and_holds_them_through_every_merge_and_abort(self):
        line = self.base / "line"
        self.git(self.work, "worktree", "add", "-q", str(line), "line")
        self.commit(line, "side.txt", "other\n", "clashing line work")
        lock = gate_lock(self.work, RUN_LOCK)
        git_lock = self.work / ".git" / RUN_LOCK
        calls, git_calls = self.base / "lock-states.log", self.base / "git-dir-states.log"
        wrapper = stub("skills/hotfix/git/lock-probe.py", self.base / "bin" / "git")
        traced = {
            **self.env, "PATH": f"{wrapper.parent}:{self.env['PATH']}",
            "STUB_REAL_GIT": shutil.which("git", path=self.env["PATH"]),
            "STUB_LOCKS": os.pathsep.join((f"{lock}={calls}", f"{git_lock}={git_calls}")),
        }
        result = self.hotfix("sync", "--repo", str(self.work), "--task", "work/side", env=traced)
        self.assertEqual(result.returncode, 4, result.stderr)
        for log, path in ((calls, lock), (git_calls, git_lock)):
            with self.subTest(lock=str(path)):
                states = [entry.split(" ", 1) for entry in log.read_text(encoding="utf-8").splitlines()]
                commands = [command.split(" ")[2] + (" --abort" if command.endswith("--abort") else "")
                            for _, command in states]
                self.assertEqual(commands, ["fetch", "merge", "merge", "merge --abort"])
                self.assertEqual([state for state, _ in states], ["free", "held", "held", "held"], states)
                self.assertTrue(self.lock_free(path))
        for path in (lock.with_name(SYNC_LOCK), lock, git_lock):
            held = path.read_text(encoding="utf-8").splitlines()[-1].partition("\t")[2]
            self.assertEqual(held, f"hotfix.py sync --repo {self.work} --task work/side")

    def test_sync_and_update_keep_git_maintenance_off(self):
        wrapper = stub("skills/hotfix/git/log-calls.sh", self.base / "bin" / "git")
        calls = self.base / "bin" / "git.calls"
        traced = {
            **self.env, "PATH": f"{wrapper.parent}:{self.env['PATH']}",
            "STUB_REAL_GIT": shutil.which("git", path=self.env["PATH"]),
        }
        self.assertEqual(self.hotfix("sync", "--repo", str(self.work), "--task", "work/side", env=traced).returncode, 0)
        result = self.hotfix("update", "lint", "--status", "merged", "--sha", self.fix, env=traced)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = calls.read_text(encoding="utf-8").splitlines()
        self.assertTrue(any(line.startswith("-c maintenance.auto=false merge ") for line in lines), lines)
        self.assertEqual([line for line in lines if not line.startswith("-c maintenance.auto=false ")], [])
        fetches = [line for line in lines if " fetch " in f" {line} "]
        self.assertEqual(len(fetches), 2, lines)
        self.assertTrue(all("--no-auto-maintenance" in line for line in fetches), fetches)

    def test_sync_needs_a_clean_tree_and_names_the_default_branch_explicitly(self):
        before = self.head(self.work)
        (self.work / "side.txt").write_text("changed\n", encoding="utf-8")
        result = self.sync(self.work, "work/side")
        self.assertEqual(result.returncode, 2)
        self.assertIn("tracked files are dirty, commit them first: side.txt", result.stderr)
        self.assertEqual(self.head(self.work), before)
        (self.work / "side.txt").write_text("side\n", encoding="utf-8")
        (self.work / "notes.txt").write_text("untracked\n", encoding="utf-8")

        self.git(self.work, "remote", "set-head", "origin", "-d")
        result = self.sync(self.work, "work/side")
        self.assertEqual(result.returncode, 2)
        self.assertIn("pass --default <branch>", result.stderr)
        self.assertEqual(self.head(self.work), before)
        self.assertEqual(self.sync(self.work, "work/side", "--default", "main").returncode, 0)
        self.git(self.work, "remote", "set-head", "origin", "main")
        result = self.sync(self.work, "work/side", "--default", "line")
        self.assertEqual(result.returncode, 2)
        self.assertIn("origin/HEAD names main, --default says line", result.stderr)


if __name__ == "__main__":
    unittest.main()
