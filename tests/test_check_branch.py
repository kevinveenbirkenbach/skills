"""Exercise branch.py of kvb-check-branch: where a staged change meets the work of unmerged branches."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from review_support import change, git

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "kvb-check-branch" / "scripts" / "branch.py"
LINES = [f"line {number}\n" for number in range(20)]


def edited(number: int, text: str) -> str:
    return "".join([*LINES[:number], f"{text}\n", *LINES[number + 1:]])


class TestBranch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        change(self.repo, {"a.txt": "".join(LINES), "b.txt": "b\n"}, "base")

    def branch(self, name: str, files: dict[str, str]) -> None:
        git(self.repo, "switch", "-q", "-c", name)
        change(self.repo, files, f"work on {name}")
        git(self.repo, "switch", "-q", "main")

    def call(self, repo: Path, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", str(SCRIPT), "--repo", str(repo), *args], capture_output=True, text=True, check=False)

    def leads(self, text: str) -> list[list[str]]:
        (self.repo / "a.txt").write_text(text, encoding="utf-8")
        git(self.repo, "add", "-A")
        done = self.call(self.repo, "--json")
        self.assertIn(done.returncode, (0, 3), done.stderr)
        found = [[lead["kind"], lead["path"], lead["branch"]] for lead in json.loads(done.stdout)]
        self.assertEqual(done.returncode, 3 if found else 0)
        return found

    def test_the_same_line_is_a_conflict_a_far_line_the_same_file_and_another_file_nothing(self):
        self.branch("feature/clash", {"a.txt": edited(2, "theirs")})
        self.branch("feature/far", {"a.txt": edited(17, "theirs")})
        self.branch("feature/other", {"b.txt": "theirs\n"})
        self.assertEqual(self.leads(edited(2, "mine")), [["conflict", "a.txt", "feature/clash"], ["same file", "a.txt", "feature/far"]])

    def test_a_merged_branch_is_no_lead(self):
        self.branch("feature/done", {"a.txt": edited(2, "theirs")})
        git(self.repo, "merge", "-q", "--ff-only", "feature/done")
        self.assertEqual(self.leads(edited(2, "mine")), [])

    def test_the_pushed_copy_of_the_own_branch_is_left_out_but_not_a_branch_whose_name_ends_alike(self):
        self.branch("feature/main", {"a.txt": edited(2, "theirs")})
        self.branch("pushed", {"a.txt": edited(2, "pushed before")})
        git(self.repo, "update-ref", "refs/remotes/fork/main", "pushed")
        git(self.repo, "branch", "-q", "-D", "pushed")
        self.assertEqual(self.leads(edited(2, "mine")), [["conflict", "a.txt", "feature/main"]])

    def test_the_trial_merge_changes_no_branch_no_index_and_no_file(self):
        self.branch("feature/clash", {"a.txt": edited(2, "theirs")})
        (self.repo / "a.txt").write_text(edited(2, "mine"), encoding="utf-8")
        git(self.repo, "add", "-A")

        def state() -> tuple[str, ...]:
            return git(self.repo, "for-each-ref"), git(self.repo, "ls-files", "-s"), git(self.repo, "status", "--porcelain")

        before = state()
        self.assertEqual(self.call(self.repo).returncode, 3)
        self.assertEqual(state(), before)

    def test_nothing_staged_and_a_shallow_clone_are_refused_and_never_read_as_clean(self):
        change(self.repo, {"b.txt": "more\n"}, "second")
        shallow = self.root / "shallow"
        git(self.root, "clone", "-q", "--depth", "1", self.repo.as_uri(), str(shallow))
        for repo in (self.repo, shallow, self.root):
            with self.subTest(repo=repo.name):
                done = self.call(repo)
                self.assertEqual((done.returncode, done.stdout), (2, ""))


if __name__ == "__main__":
    unittest.main()
