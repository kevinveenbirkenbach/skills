from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from review_support import GIT_ENV, change, git, install, review, stored_stamp

TARGET = "merge HEAD"


class TestMergeTarget(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.env = install(self.root, True)
        remote, self.repo = self.root / "remote.git", self.root / "repo"
        subprocess.run(["git", "init", "--bare", "-b", "main", str(remote)], env={**os.environ, **GIT_ENV}, capture_output=True, check=True)
        self.repo.mkdir()
        git(self.repo, "init", "-b", "main")
        change(self.repo, {"a.txt": "base\n"}, "base")
        git(self.repo, "remote", "add", "origin", str(remote))
        git(self.repo, "push", "-u", "origin", "main")
        git(self.repo, "checkout", "-q", "-b", "line")
        change(self.repo, {"a.txt": "line\n", "b.txt": "b\n", "c.txt": "c\n"}, "line")
        self.line = self.rev("HEAD")
        git(self.repo, "checkout", "-q", "-b", "feature", "main")
        change(self.repo, {"a.txt": "feature\n"}, "feature")
        git(self.repo, "push", "-u", "origin", "feature")

    def rev(self, ref: str) -> str:
        return git(self.repo, "rev-parse", ref).strip()

    def pushed_line(self, commit: str) -> None:
        git(self.repo, "update-ref", "refs/remotes/origin/main", commit)

    def merged(self, resolution: str) -> None:
        subprocess.run(["git", "merge", "--no-edit", "line"], cwd=self.repo, env={**os.environ, **GIT_ENV}, capture_output=True, check=False)
        (self.repo / "a.txt").write_text(resolution, encoding="utf-8")
        git(self.repo, "add", "a.txt")
        git(self.repo, "commit", "-q", "--no-edit")

    def call(self, *args: str) -> subprocess.CompletedProcess:
        return review(self.root, self.env, *args, "--repo", str(self.repo), "--tier", "full")

    def planned_files(self) -> list[str]:
        done = self.call("plan", "--names", "--target", TARGET)
        self.assertEqual(done.returncode, 0, done.stderr)
        return next(item for item in json.loads(done.stdout)["lenses"] if item["lens"] == "standards")["missing"]

    def remerge_diff(self) -> list[str]:
        return sorted(git(self.repo, "show", "--remerge-diff", "--format=", "--name-only", "HEAD").split())

    def recorded_clean(self) -> None:
        empty = self.root / "empty.json"
        empty.write_text("[]", encoding="utf-8")
        for lens in ("standards", "legal"):
            done = self.call("record", "--target", TARGET, "--lens", lens, "--findings", str(empty))
            self.assertEqual(done.returncode, 0, done.stderr)

    def stamped_clean(self) -> None:
        done = self.call("stamp", "--target", TARGET)
        self.assertEqual(done.returncode, 0, done.stderr)
        status = review(self.root, self.env, "status", "--repo", str(self.repo))
        self.assertEqual(status.stdout.strip(), "review: clean")

    def test_a_merge_of_a_pushed_line_reviews_only_its_remerge_diff(self):
        self.pushed_line(self.line)
        self.merged("feature and line\n")
        self.assertEqual(self.planned_files(), self.remerge_diff())
        self.assertLess(len(self.planned_files()), len(git(self.repo, "diff", "--name-only", "HEAD^1", "HEAD").split()))

    def test_a_reviewed_merge_is_stamped_for_the_head_tree(self):
        self.pushed_line(self.line)
        self.merged("feature and line\n")
        done = review(self.root, self.env, "run", "--repo", str(self.repo), "--target", TARGET, "--task", "work/review", "--tier", "full")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.recorded_clean()
        self.stamped_clean()

    def test_an_unpushed_unstamped_second_parent_is_refused_by_name_until_stamped(self):
        self.merged("feature and line\n")
        done = self.call("plan", "--names", "--target", TARGET)
        self.assertEqual(done.returncode, 2)
        self.assertIn(self.line, done.stderr)
        stored_stamp(self.root, self.rev(f"{self.line}^{{tree}}"), {"verdict": "clean"})
        self.assertEqual(self.planned_files(), self.remerge_diff())

    def test_an_unpushed_first_parent_is_refused_by_name(self):
        self.pushed_line(self.line)
        change(self.repo, {"e.txt": "e\n"}, "unpushed")
        first = self.rev("HEAD")
        self.merged("feature and line\n")
        done = self.call("plan", "--names", "--target", TARGET)
        self.assertEqual(done.returncode, 2)
        self.assertIn(first, done.stderr)

    def accepted_then_committed_over(self) -> None:
        self.pushed_line(self.line)
        self.merged("feature and line\n")
        self.assertEqual(self.planned_files(), self.remerge_diff())
        change(self.repo, {"f.txt": "f\n"}, "after")

    def test_a_head_commit_that_is_no_merge_is_refused(self):
        self.accepted_then_committed_over()
        self.assertEqual(self.call("plan", "--target", TARGET).returncode, 2)

    def test_a_reviewed_merge_below_head_is_refused(self):
        self.accepted_then_committed_over()
        self.assertEqual(self.call("plan", "--target", "merge HEAD~1").returncode, 2)

    def test_a_clean_merge_has_nothing_to_review_and_is_stamped(self):
        git(self.repo, "checkout", "-q", "-b", "clean", "main")
        change(self.repo, {"d.txt": "d\n"}, "clean")
        self.pushed_line(self.rev("HEAD"))
        git(self.repo, "checkout", "-q", "feature")
        git(self.repo, "merge", "-q", "--no-edit", "clean")
        self.assertEqual((self.planned_files(), self.remerge_diff()), ([], []))
        self.stamped_clean()


if __name__ == "__main__":
    unittest.main()
