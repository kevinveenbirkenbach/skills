"""The memory per file of a security scan serves every branch and may fail (requirement 010)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

import test_security
import test_security_shelf

MEMORY = "council/review.sqlite3"


class TestRemembered(unittest.TestCase):
    limits, git, write, scans, accept = (getattr(test_security.TestSecurity, name) for name in ("limits", "git", "write", "scans", "accept"))
    seen = test_security_shelf.TestShelf.seen

    def setUp(self):
        test_security.TestSecurity.setUp(self)
        self.place, self.script = self.repo, test_security.SECURITY

    def ended(self, *extra: str) -> tuple[int, str]:
        """Returns:
            the exit code and the answer of self.script over self.place.
        """
        argv = [sys.executable, str(self.script), "--repo", str(self.place), "--base", "main", *extra]
        done = subprocess.run(argv, cwd=self.base, env=self.env, capture_output=True, text=True, check=False)
        return done.returncode, done.stdout

    def without(self, skill: str) -> Path:
        """Returns:
            security.py in a copy of the skills that lacks one of them.
        """
        own, folder = test_security.SECURITY.parents[1], self.base / "skills"
        folder.mkdir()
        for one in own.parent.iterdir():
            if one.name not in (own.name, skill):
                (folder / one.name).symlink_to(one)
        shutil.copytree(own, folder / own.name)
        return folder / test_security.SECURITY.relative_to(own.parent)

    def test_one_changed_file_of_ten_is_scanned_alone(self):
        names = [f"part{number}.py" for number in range(10)]
        for name in names:
            self.write(name, f"{name[:-3]} = 1\n")
        self.ended()
        self.assertEqual(self.seen(), names)
        self.write("part3.py", "part3 = 2\n")
        self.ended()
        self.assertEqual(self.seen(), ["part3.py"])
        self.assertFalse((self.base / "council" / "security-cache").exists())

    def test_a_second_branch_scans_only_what_it_changed_and_scores_as_without_memory(self):
        self.write("shared.py", "a = 1  # MARK-HIGH\n")
        self.write("own.py", "b = 1\n")
        self.git("checkout", "-qb", "feature/one")
        self.git("add", "-A")
        self.git("commit", "-qm", "one")
        self.ended()
        self.assertEqual(self.seen(), ["own.py", "shared.py"])
        other = self.base / "other"
        self.git("worktree", "add", "-q", "-b", "feature/two", str(other))
        self.place = other
        (other / "own.py").write_text("b = 2  # MARK-LOW\n", encoding="utf-8")
        self.assertEqual(len(self.scans()), 2)
        second = self.ended("--json")
        self.assertEqual(self.seen(), ["own.py"])
        self.assertEqual(len(self.scans()), 3)
        (self.base / MEMORY).unlink()
        self.assertEqual(self.ended("--json"), second)
        self.assertEqual(self.seen(), ["own.py", "shared.py"])

    def test_an_accepted_finding_counts_the_same_on_a_hit_as_on_a_scan(self):
        self.write("app.py", "print(1)\nx = 1  # MARK-CRITICAL\n")
        sha1 = json.loads(self.ended("--json")[1])["findings"][0]["sha1"]
        self.assertEqual(self.accept("--rule", "FAKE-CRITICAL", "--path", "app.py", "--sha1", sha1, "--reason", "marker").returncode, 0)
        self.seen()
        for form in ((), ("--json",)):
            with self.subTest(form=form):
                hit = self.ended(*form)
                self.assertEqual(self.seen(), [])
                (self.base / MEMORY).unlink()
                self.assertEqual(self.ended(*form), hit)
                self.assertEqual(self.seen(), ["app.py"])
                self.assertEqual(hit[0], 0)

    def test_a_memory_that_is_gone_or_broken_starts_the_scanner_and_says_the_same(self):
        self.write("app.py", "print(1)\nx = 1  # MARK-HIGH\n")
        first = self.ended("--json")
        self.seen()
        (self.base / MEMORY).write_text("no database\n", encoding="utf-8")
        self.assertEqual((self.ended("--json"), self.seen()), (first, ["app.py"]))
        self.script = self.without("kvb-code-review")
        self.assertEqual((self.ended("--json"), self.seen()), (first, ["app.py"]))
        self.assertEqual((self.ended("--json"), self.seen()), (first, ["app.py"]))

    def test_a_moved_file_and_a_changed_scan_script_are_scanned_again(self):
        self.script = self.without("")
        self.write("app.py", "a = 1  # MARK-HIGH\n")
        self.ended()
        self.assertEqual(self.seen(), ["app.py"])
        self.write("sub/app.py", "a = 1  # MARK-HIGH\n")
        self.ended()
        self.assertEqual(self.seen(), ["sub/app.py"])
        for name in ("security.py", "shelf.py"):
            with self.subTest(name=name), self.script.with_name(name).open("a", encoding="utf-8") as part:
                part.write("\n")
                part.flush()
                self.ended()
                self.assertEqual(self.seen(), ["app.py", "sub/app.py"])
        self.ended()
        self.assertEqual(self.seen(), [])


if __name__ == "__main__":
    unittest.main()
