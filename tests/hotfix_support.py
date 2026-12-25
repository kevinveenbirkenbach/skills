from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
HOTFIX = REPO_ROOT / "skills" / "kvb-git-hotfix" / "scripts" / "hotfix.py"
RASCI = REPO_ROOT / "skills" / "kvb-org-rasci" / "scripts" / "rasci.py"
SIGNATURE = r"connection refused .* port 5432"
LOCK_BASE = Path("/tmp/agents-locks")
IDENTITY = {
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.org",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.org",
    "GIT_CONFIG_NOSYSTEM": "1",
}


def load_hotfix() -> object:
    spec = importlib.util.spec_from_file_location("hotfix", HOTFIX)
    hotfix = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hotfix)
    return hotfix


def gate_locks(worktree: Path) -> Path:
    return LOCK_BASE / hashlib.sha256(os.fsencode(str(worktree))).hexdigest()[:16]


class HotfixCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        home = self.base / "home"
        sessions = home / ".claude" / "sessions"
        sessions.mkdir(parents=True)
        (sessions / "s1.json").write_text(json.dumps({"sessionId": "s1", "name": "One"}), encoding="utf-8")
        self.root = self.base / "council"
        self.env = {
            "PATH": "/usr/bin:/bin",
            "HOME": str(home),
            "AGENTS_COUNCIL_ROOT": str(self.root),
            "CLAUDE_CODE_SESSION_ID": "s1",
            "GIT_CEILING_DIRECTORIES": str(self.base),
            **IDENTITY,
        }
        self.origin = self.base / "origin.git"
        self.seed = self.published(self.origin, self.base / "seed", "app.txt")
        self.check_out_work()
        self.record_hotfixes()

    def check_out_work(self) -> None:
        self.work = self.base / "work"
        for worktree in (self.work, self.base / "feature", self.base / "line", self.base / "lone"):
            self.addCleanup(shutil.rmtree, gate_locks(worktree), True)
        self.git(self.base, "clone", "-q", str(self.origin), str(self.work))
        self.feature = self.base / "feature"
        self.git(self.work, "worktree", "add", "-q", "-b", "feature", str(self.feature), "origin/main")
        self.git(self.work, "switch", "-q", "-c", "line")
        self.commit(self.work, "line.txt", "line\n", "line work")
        self.git(self.work, "switch", "-q", "-c", "sidetree")
        self.commit(self.work, "side.txt", "side\n", "side work")
        self.git(self.work, "switch", "-q", "line")
        self.commit(self.work, "line2.txt", "more\n", "more line work")
        self.git(self.work, "switch", "-q", "sidetree")
        self.rasci("set", "work/line", "--branch", "line", "--base", "main", "--workdir", str(self.work))
        self.rasci("set", "work/side", "--branch", "sidetree", "--base", "line", "--workdir", str(self.work))
        self.rasci("set", "work/feature", "--branch", "feature", "--workdir", str(self.feature))

    def record_hotfixes(self) -> None:
        self.git(self.seed, "switch", "-q", "-c", "fix/db")
        self.fix = self.commit(self.seed, "db.txt", "retry\n", "fix db")
        self.git(self.seed, "switch", "-q", "main")
        self.git(self.seed, "merge", "-q", "--ff-only", "fix/db")
        self.git(self.seed, "push", "-q", "origin", "main")
        self.git(self.seed, "switch", "-q", "-c", "fix/lint")
        self.lint = self.commit(self.seed, "lint.txt", "ok\n", "fix lint")
        self.git(self.seed, "switch", "-q", "main")
        self.out("add", "db", *self.flags({"--branch": "fix/db", "--sha": self.fix, "--signature": SIGNATURE,
                                            "--status": "merged", "--target": "test-deploy", "--pr": "12"}))
        self.out("add", "lint", *self.flags({"--branch": "fix/lint", "--sha": self.lint[:10],
                                              "--signature": r"ruff: E\d+", "--target": "test-lint"}))
        self.assertEqual(self.out("update", "lint", "--status", "pr", "--pr", "13"), ["updated hotfix/lint"])

        self.other = self.published(self.base / "other.git", self.base / "other", "o.txt")
        self.loose = self.git(self.other, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "loose").strip()
        self.git(self.other, "push", "-q", "origin", f"{self.loose}:refs/heads/main")
        self.out("add", "other", *self.flags({"--repo": str(self.other), "--sha": self.loose,
                                               "--signature": "disk full", "--status": "merged"}))

    def published(self, origin: Path, repo: Path, name: str) -> Path:
        self.git(self.base, "init", "-q", "--bare", "-b", "main", str(origin))
        repo.mkdir()
        self.git(repo, "init", "-q", "-b", "main")
        self.commit(repo, name, "one\n", "init")
        self.git(repo, "remote", "add", "origin", str(origin))
        self.git(repo, "push", "-q", "-u", "origin", "main")
        self.git(repo, "remote", "set-head", "origin", "main")
        return repo

    def git(self, cwd: Path, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=cwd, env=self.env, capture_output=True, text=True, check=True).stdout

    def commit(self, repo: Path, name: str, text: str, message: str) -> str:
        (repo / name).write_text(text, encoding="utf-8")
        self.git(repo, "add", name)
        self.git(repo, "commit", "-q", "-m", message)
        return self.git(repo, "rev-parse", "HEAD").strip()

    def flags(self, changes: dict[str, str | None]) -> list[str]:
        values = {"--repo": str(self.seed), "--branch": "fix/x", "--sha": self.lint, "--signature": "x",
                  "--status": "staged", **changes}
        return [part for flag, value in values.items() if value is not None for part in (flag, value)]

    def hotfix(self, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(HOTFIX), *args],
            capture_output=True, text=True, env=env or self.env, cwd=self.base, check=False,
        )

    def out(self, *args: str) -> list[str]:
        result = self.hotfix(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.splitlines()

    def rasci(self, *args: str) -> list[str]:
        result = subprocess.run(
            [sys.executable, str(RASCI), *args],
            capture_output=True, text=True, env=self.env, cwd=self.base, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.splitlines()

    def rows(self) -> dict[str, dict]:
        return json.loads((self.root / "rasci.json").read_text(encoding="utf-8"))

    def write_rows(self, rows: dict[str, dict]) -> None:
        (self.root / "rasci.json").write_text(json.dumps(rows), encoding="utf-8")

    def sync(self, repo: Path, task: str, *extra: str) -> subprocess.CompletedProcess:
        return self.hotfix("sync", "--repo", str(repo), "--task", task, *extra)

    def merges(self, result: subprocess.CompletedProcess) -> list[list[str]]:
        self.assertEqual(result.returncode, 0, result.stderr)
        return [line.split("\t")[:2] for line in result.stdout.splitlines()]

    def head(self, repo: Path) -> str:
        return self.git(repo, "rev-parse", "HEAD").strip()
