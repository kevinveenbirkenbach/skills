from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
MASTER = REPO_ROOT / "skills" / "kvb-cleanup" / "scripts" / "master.py"
PKGMGR = shutil.which("pkgmgr")
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **GIT_ENV}, capture_output=True, text=True, check=True).stdout.strip()


@unittest.skipUnless(PKGMGR, "no pkgmgr")
class TestMasterPlanFixture(unittest.TestCase):
    def setUp(self):
        base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, base, True)
        origin, self.repo = base / "origin.git", base / "repo"
        git(base, "init", "--bare", "-b", "main", str(origin))
        git(base, "clone", str(origin), str(self.repo))
        (self.repo / "a.txt").write_text("a\n", encoding="utf-8")
        git(self.repo, "add", "a.txt")
        git(self.repo, "commit", "-m", "init")
        git(self.repo, "push", "origin", "main")
        self.worktrees = {}
        for name in ("done", "dirty", "open"):
            path = self.repo / ".worktrees" / name
            git(self.repo, "worktree", "add", "-b", f"feature/{name}", str(path))
            (path / f"{name}.txt").write_text(f"{name}\n", encoding="utf-8")
            git(path, "add", f"{name}.txt")
            git(path, "commit", "-m", name)
            git(path, "push", "origin", f"feature/{name}")
            self.worktrees[name] = path
        git(self.repo, "merge", "--no-ff", "-m", "merge done", "feature/done")
        git(self.repo, "merge", "--no-ff", "-m", "merge dirty", "feature/dirty")
        git(self.repo, "push", "origin", "main")
        (self.worktrees["dirty"] / "scratch.txt").write_text("unsaved\n", encoding="utf-8")

    def test_only_the_merged_clean_worktree_is_offered(self):
        done = subprocess.run([sys.executable, "-I", str(MASTER), "plan", "--json", "--repo", str(self.repo), "--pkgmgr", PKGMGR], capture_output=True, text=True, timeout=600, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        plan = json.loads(done.stdout)
        git_items = sorted(entry["name"] for entry in plan["items"] if entry["area"] == "pkgmgr" and entry["name"].split(":", 1)[0] in ("worktree", "branch"))
        offered = " ".join(git_items)
        self.assertIn(str(self.worktrees["done"]), offered, plan)
        self.assertNotIn(str(self.worktrees["dirty"]), offered, plan)
        self.assertNotIn(str(self.worktrees["open"]), offered, plan)
        self.assertNotIn("feature/open", offered, plan)


if __name__ == "__main__":
    unittest.main()
