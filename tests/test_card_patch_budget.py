from __future__ import annotations

import importlib
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import hub_support
from fixture_rules import rules_dir
from kvb_orchestrator import diffs

staged_diff = importlib.import_module("staged_diff")
LIMIT = 4000


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **hub_support.GIT_ENV}, check=True, capture_output=True)


class TestPatchBudget(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "seed.txt").write_text("seed\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")
        for n in range(400):
            (self.repo / f"f{n:03}.txt").write_text(f"line {n}\n" * 3, encoding="utf-8")
        git(self.repo, "add", "-A")

    def shipped(self) -> int:
        with mock.patch.object(staged_diff, "DIFF_LIMIT", LIMIT):
            diff = staged_diff.bound_review(self.repo, staged_diff.binding(self.repo), rules_dir(self.root))[0]
        with mock.patch.object(diffs, "DIFF_LIMIT", LIMIT):
            diffs.valid_diff(diff, [])
        return sum(len(json.dumps(entry["patch"], ensure_ascii=False).encode("utf-8")) for entry in diff)

    def test_a_diff_cut_at_the_budget_stays_within_it_as_the_hub_counts(self) -> None:
        self.assertLessEqual(self.shipped(), LIMIT)

    def test_negative_control_without_the_empty_patch_reserve_the_hub_refuses(self) -> None:
        counted = staged_diff.encoded_size
        with mock.patch.object(staged_diff, "encoded_size", lambda text: counted(text) if text else 0), self.assertRaises(diffs.ToolError):
            self.shipped()


if __name__ == "__main__":
    unittest.main()
