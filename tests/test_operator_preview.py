from __future__ import annotations

import json
import os
import shutil
import time
import unittest
from pathlib import Path

from _operator_support import OperatorCase
from stubs import stub


class TestOperator(OperatorCase):
    def test_run_previews_pushed_commits_and_stops_a_failed_row(self):
        repo = self._repo("ahead", upstream=True)
        self._add("push", repo, "false", "branch ahead", f"pushed:{repo}")
        result = self._feed("y\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--no-pager --no-optional-locks log --oneline '@{u}..HEAD'", result.stdout)
        self.assertRegex(result.stdout, r"[0-9a-f]{7,} two")
        self.assertIn(f"failed operator/push: exit 1; listed as FAILED until added again or dismissed, the error went to One queued as a call; {self.WAKE}", result.stdout)
        self.assertEqual(self._open(), ["operator/push"])

    def test_run_preview_runs_no_command_a_repo_config_names(self):
        marker = self.base / "ran"
        trap = self._repo("trap", upstream=False)
        (trap / "keep").write_text("k", encoding="utf-8")
        self._git(trap, "add", "keep")
        self._git(trap, "commit", "-qm", "keep")
        self._git(trap, "config", "core.fsmonitor", f"touch {marker}")
        self._git(trap, "config", "diff.external", f"touch {marker}")
        hook = stub("skills/operator/touch-ran.sh", trap / ".git" / "hooks" / "post-index-change")
        future = time.time() + 1000
        os.utime(trap / "keep", (future, future))
        filtered = self._repo("filtered", upstream=False)
        self._git(filtered, "config", "filter.x.clean", f"touch {marker}")
        (filtered / ".gitattributes").write_text("* filter=x\n", encoding="utf-8")
        for repo in (trap, filtered):
            (repo / "one").write_text("changed", encoding="utf-8")
            self._add(repo.name, repo, "true", "r", "manual")
        result = self._feed("d\ns\nd\ns\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(" M one", result.stdout)
        self.assertIn("+changed", result.stdout)
        self.assertNotIn("?? 2", result.stdout)
        self.assertFalse(marker.exists())
        self.assertFalse(Path(f"{hook}.ran").exists())

    def test_run_preview_trusts_a_filter_of_the_system_and_the_global_config(self):
        system = self.base / "gitconfig"
        system.write_text('[filter "lfs"]\n\tclean = cat\n', encoding="utf-8")
        (self.home / ".gitconfig").write_text('[filter "own"]\n\tclean = cat\n', encoding="utf-8")
        self.env["GIT_CONFIG_SYSTEM"] = str(system)
        repo = self._repo("lfs", upstream=False)
        (repo / "one").write_text("changed", encoding="utf-8")
        self._add("lfs", repo, "true", "r", "manual")
        result = self._feed("s\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(" M one", result.stdout)
        self.assertNotIn("(nothing to compare)", result.stdout)

    def test_run_preview_stays_off_when_git_cannot_name_the_scope_of_a_filter(self):
        marker = self.base / "ran"
        (self.bin / "git.real").symlink_to(shutil.which("git"))
        stub("skills/operator/git-no-show-scope.sh", self.bin / "git")
        repo = self._repo("old", upstream=False)
        self._git(repo, "config", "filter.x.clean", f"touch {marker}")
        (repo / ".gitattributes").write_text("* filter=x\n", encoding="utf-8")
        (repo / "one").write_text("changed", encoding="utf-8")
        self._add("old", repo, "true", "r", "manual")
        result = self._feed("s\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("(nothing to compare)", result.stdout)
        self.assertFalse(marker.exists())

    def test_list_and_preview_never_fetch_a_missing_object(self):
        upload = stub("skills/operator/touch-ran.sh", self.base / "upload-pack")
        marker = Path(f"{upload}.ran")
        repo = self._repo("lazy", upstream=True)
        self._git(repo, "config", "remote.origin.promisor", "true")
        self._git(repo, "config", "remote.origin.uploadpack", str(upload))
        (repo / ".git" / "refs" / "remotes" / "origin" / "main").write_text("1" * 40 + "\n", encoding="utf-8")
        self._add("lazy", repo, "true", "r", f"pushed:{repo}")
        self._out("list")
        self.assertEqual(self._feed("s\n").returncode, 0)
        self.assertFalse(marker.exists())

    def test_run_shows_control_characters_of_the_preview(self):
        repo = self._repo("spoof", upstream=True)
        (repo / "three").write_text("3", encoding="utf-8")
        self._git(repo, "add", "three")
        self._git(repo, "commit", "-qm", "x\x1b[1A\x1b[2Kfake")
        self._add("spoof", repo, "true", "r", f"pushed:{repo}")
        out = self._feed("s\n").stdout
        self.assertNotIn("\x1b", out)
        self.assertIn("x\\x1b[1A\\x1b[2Kfake", out)

    def test_list_and_run_escape_control_characters_a_register_row_carries(self):
        self._add("forged", self.base, "true", "r", "manual")
        register = self._register()
        register["operator/forged"].update(workdir=f"{self.base}/\x1bM\x1bM\x08\x08FAKE", check="absent:/x/\x1bM")
        (self.root / "rasci.json").write_text(json.dumps(register), encoding="utf-8")
        listed = "\n".join(self._out("list"))
        ran = self._feed("d\ns\n")
        self.assertEqual(ran.returncode, 0, ran.stderr)
        for out in (listed, ran.stdout):
            with self.subTest(out=out[:40]):
                self.assertNotIn("\x1b", out)
                self.assertNotIn("\x08", out)
                self.assertIn("\\x1bM\\x1bM\\x08\\x08FAKE", out)


if __name__ == "__main__":
    unittest.main()
