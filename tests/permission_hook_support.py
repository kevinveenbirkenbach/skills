from __future__ import annotations

import importlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from stubs import stub

ROOT = Path(__file__).resolve().parents[1]
CLIENT = ROOT / "orchestrator" / "client"
sys.path[:0] = [str(CLIENT)]
staged_diff = importlib.import_module("staged_diff")
permission_hook = importlib.import_module("permission_hook")
sandbox_paths = importlib.import_module("sandbox_paths")
GIT_ENV = {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
}
ALLOW = {"behavior": "allow"}


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **GIT_ENV}, check=True, capture_output=True, text=True).stdout


class Scratch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        self.marker = self.root / "planted-code-ran"
        self.planted: list[Path] = []

    def probe(self, path: Path, name: str) -> Path:
        """Args:
            path: where the planted program lands.
            name: planted/mark.sh, which exits 0, or planted/mark-exec.sh, which
                runs the /usr/bin program of the same name; both leave <path>.ran.

        Returns:
            path.
        """
        self.planted.append(stub(name, path))
        return path

    def ran(self) -> list[Path]:
        return [path for path in (self.marker, *(planted.with_name(f"{planted.name}.ran") for planted in self.planted)) if path.exists()]


class Isolated(Scratch):
    def setUp(self):
        super().setUp()
        for patch in (
            mock.patch.object(staged_diff, "CACHE", self.root / "cache" / "secret-rules.json"),
            mock.patch.object(sandbox_paths, "MANAGED", self.root / "managed"),
            mock.patch.dict(os.environ, {**GIT_ENV, "HOME": str(self.root), "CLAUDE_CONFIG_DIR": str(self.root / ".claude"), "CLAUDE_PROJECT_DIR": str(self.root / "project")}),
        ):
            patch.start()
            self.addCleanup(patch.stop)


def stage_a(repo: Path) -> None:
    (repo / "a.txt").write_text("two\n", encoding="utf-8")
    git(repo, "add", "a.txt")


class Repos(Isolated):
    def fresh(self, name: str) -> Path:
        repo = self.root / name
        (repo / "sub").mkdir(parents=True)
        (repo / "other").mkdir()
        git(repo, "init", "-q", "-b", "main")
        for path, text in (("a.txt", "one\n"), ("empty.txt", ""), ("sub/b.txt", "b\n"), ("other/c.txt", "c\n")):
            (repo / path).write_text(text, encoding="utf-8")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "base")
        return repo

    def ids(self, repo: Path) -> tuple[str, str]:
        return git(repo, "write-tree").strip(), staged_diff.binding(repo)

    def recorded(self, repo: Path) -> list[tuple[str, str]]:
        lines = git(repo, "diff-tree", "--no-commit-id", "--name-status", "-r", "HEAD~1", "HEAD").splitlines()
        return sorted((path, status) for status, path in (line.split("\t", 1) for line in lines))


def shown(diff: list[dict]) -> list[tuple[str, str]]:
    return sorted((entry["path"], entry["status"]) for entry in diff)
