from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unittest

from _watch_support import PRINTF, WatchCase, _load


class TestWatchCommands(WatchCase):
    def test_cache_trim_evicts_least_recently_used_first(self):
        old, new = self.cache / "old", self.cache / "new"
        old.write_bytes(b"x" * 4096)
        new.write_bytes(b"y" * 4096)
        os.utime(old, (1_000_000, 1_000_000))
        os.utime(new, (2_000_000, 2_000_000))
        st = os.statvfs(self.base)
        self.cfg["cache_budget_percent"] = (4096 + 100) / (st.f_blocks * st.f_frsize) * 100
        self._write_config()
        self.assertEqual(self._run("cleanup", "--caches").returncode, 0)
        self.assertFalse(old.exists())
        self.assertTrue(new.exists())

    def _mark_cleaned(self) -> list[str]:
        return [sys.executable, "-c", "import sys; open(sys.argv[1], 'a').write('x')", str(self.base / "cleaned-{project}")]

    def test_full_cleanup_reaches_only_marked_running_worktrees_with_a_compose_project(self):
        marked, foreign, odd = self.base / "marked", self.base / "foreign", self.base / "odd"
        for tree in (marked, foreign, odd):
            tree.mkdir()
        for tree in (marked, odd):
            (tree / "Makefile").write_text("", encoding="utf-8")
        self.cfg["worktrees_command"] = (
            f"{PRINTF} '%s\\t%s\\n' {marked} stack-a {foreign} stack-b {marked} stack-a {odd} 'x;touch y' {odd}"
        )
        self.cfg["worktree_cleanup"] = [self._mark_cleaned()]
        self._write_config()
        self.assertEqual(self._run("cleanup", "--full").returncode, 0)
        self.assertEqual(sorted(p.name for p in self.base.glob("cleaned-*")), ["cleaned-stack-a"])
        self.assertEqual((self.base / "cleaned-stack-a").read_text(encoding="utf-8"), "x")

    def test_full_cleanup_skips_a_worktree_where_a_busy_process_runs(self):
        idle, gated = self.base / "idle", self.base / "gated"
        for tree in (idle, gated):
            (tree / "sub").mkdir(parents=True)
            (tree / "Makefile").write_text("", encoding="utf-8")
        gate = subprocess.Popen(["sleep", "60"], cwd=gated / "sub")
        self.addCleanup(gate.wait)
        self.addCleanup(gate.kill)
        self.cfg["worktrees_command"] = f"{PRINTF} '%s\\t%s\\n' {idle} idle {gated} gated"
        self.cfg["worktree_cleanup"] = [self._mark_cleaned()]
        self._write_config()
        self.assertEqual(self._run("cleanup", "--full").returncode, 0)
        self.assertTrue((self.base / "cleaned-idle").exists())
        self.assertFalse((self.base / "cleaned-gated").exists())

    def test_the_worktrees_command_runs_without_a_shell_so_a_separator_starts_nothing(self):
        planted = self.base / "planted"
        self.cfg["worktrees_command"] = f"{shutil.which('true')} ; {shutil.which('touch')} {planted}"
        self.cfg["worktree_cleanup"] = [self._mark_cleaned()]
        self._write_config()
        self.assertEqual(self._run("cleanup", "--full").returncode, 0)
        self.assertFalse(planted.exists())

    def test_cache_trim_deletes_nothing_through_a_directory_swapped_after_the_walk(self):
        watch = _load()
        sub = self.cache / "sub"
        sub.mkdir()
        (sub / "f").write_bytes(b"x" * 4096)
        _, victims = self._victims()
        (victims / "f").write_bytes(b"v")
        walk = watch.cache_files

        def swapped(dirs: list[str]) -> list:
            files = walk(dirs)
            sub.rename(self.cache / "moved")
            sub.symlink_to(victims)
            return files

        watch.cache_files = swapped
        self.cfg["cache_budget_percent"] = 0
        watch.trim_caches(self.cfg)
        self.assertEqual(os.listdir(victims), ["f"])

    def test_cache_trim_counts_a_hard_linked_file_once(self):
        watch = _load()
        (self.cache / "big").write_bytes(b"x" * 65536)
        for index in range(100):
            os.link(self.cache / "big", self.cache / f"link{index}")
        kept = self.cache / "kept"
        kept.write_bytes(b"x" * 4096)
        os.utime(kept, (0, 0))
        self.cfg["cache_budget_percent"] = 100 * 1e6 / watch.disk(self.cfg)[1] / watch.GB
        watch.trim_caches(self.cfg)
        self.assertTrue(kept.exists())

    def test_cache_trim_skips_a_missing_cache_root_and_trims_the_others(self):
        watch = _load()
        old = self.cache / "old"
        old.write_bytes(b"x" * 4096)
        os.utime(old, (0, 0))
        self.cfg["cache_dirs"] = [str(self.base / "missing"), str(old), str(self.cache)]
        self.cfg["cache_budget_percent"] = 0
        watch.trim_caches(self.cfg)
        self.assertFalse(old.exists())

    def test_cache_trim_counts_the_blocks_a_sparse_file_holds(self):
        watch = _load()
        with (self.cache / "sparse").open("wb") as handle:
            handle.truncate(10**12)
        kept = self.cache / "kept"
        kept.write_bytes(b"x" * 4096)
        os.utime(kept, (0, 0))
        watch.trim_caches(self.cfg)
        self.assertTrue(kept.exists())

    def test_cleanup_survives_a_stale_lock_link_and_removes_nothing(self):
        _, victims = self._victims()
        self.root.mkdir()
        lock = self.root / "cleanup.lock"
        lock.symlink_to(victims)
        os.utime(victims, (0, 0))
        os.utime(lock, (0, 0), follow_symlinks=False)
        result = self._run("cleanup", "--caches")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(victims.is_dir())
        self.assertTrue(lock.is_symlink())


if __name__ == "__main__":
    unittest.main()
