"""A pulled or amended head, a wrong class for the brief and a spawn log without a folder."""

from __future__ import annotations

import sys
import unittest

from cloud_skills import test_alone as alone


class TestOwnHead(alone.RepositoryCase):
    pull, other = alone.TestCoordinate.pull, alone.TestCoordinate.other
    overlap, named, write = alone.TestCoordinate.overlap, alone.TestCoordinate.named, alone.TestCoordinate.write

    def setUp(self):
        super().setUp()
        self.git("remote", "add", "origin", "https://github.com/o/r.git")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.folder = self.repo
        for name, code in (("gh", alone.FAKE_GH), ("cloud-agent", alone.FAKE_AGENT)):
            (self.bin / name).write_text(code.replace("{python}", sys.executable), encoding="utf-8")
            (self.bin / name).chmod(0o755)
        self.pulls = [self.pull(1, "cloud/mine", "o/r", self.head)]
        self.answers = {"repos/o/r/pulls": self.pulls, "repos/o/r/pulls/1/files": [{"filename": "a.py"}], "repos/o/r/issues/1/comments": [], "repos/o/r": {"full_name": "o/r"}}

    def test_a_head_counts_as_ones_own_once_it_is_pulled_and_after_it_is_amended(self):
        self.other(2, "cloud/same", [{"filename": "c.py"}])
        self.write("c.py")
        self.committed("not pushed yet")
        added = self.pulls[0]["head"]["sha"] = self.git("commit-tree", "-p", self.head, "-m", "update branch", f"{self.head}^{{tree}}")
        self.assertEqual(self.overlap().returncode, 1)
        self.git("merge", "--quiet", "--no-edit", added)
        self.assertEqual(self.named(), ["2"])
        self.pulls[0]["head"]["sha"] = self.git("rev-parse", "HEAD")
        self.git("commit", "--quiet", "--amend", "--message", "amended, not pushed yet")
        self.assertEqual(self.named(), ["2"])


class TestBriefUsage(alone.RepositoryCase):
    BRIEF = alone.TestParallel.BRIEF
    lane, asked = alone.TestParallel.lane, alone.TestParallel.asked

    def setUp(self):
        super().setUp()
        self.scratch = self.base / "scratch"

    def test_a_class_or_caller_the_router_does_not_know_is_a_usage_error(self):
        self.lane("one")
        codes = [self.run_script(*self.asked("one"), *wrong).returncode for wrong in (("--class", "nope"), ("--caller", "gpt"))]
        self.assertEqual(codes, [2, 2])


class TestLogFolder(alone.CloudCase):
    LOG = alone.TestPerform.LOG

    def test_without_the_folder_of_the_session_one_sentence_says_what_to_set(self):
        (self.skills / "kvb-org-organize" / "scripts" / "councilroot.py").unlink()
        done = self.run_script(self.LOG, "report")
        self.assertEqual((done.returncode, done.stdout, len(done.stderr.splitlines())), (1, "", 1), done.stderr)
        self.env["SUBAGENT_MODEL_LOG"] = str(self.home / "log.jsonl")
        self.printed(self.LOG, "followup", "--description", "d", "--text", "t")
        self.assertTrue((self.home / "log.jsonl").is_file())


if __name__ == "__main__":
    unittest.main()
