"""An answer counts for the parts its judge was shown, and a file that became a link is one of them."""

from __future__ import annotations

import json
import os
import unittest

from _git_witness import signed, witness
from review_support import ReviewCase, asked, change, git, script


class TestJudged(ReviewCase):
    def missing(self, lens: str) -> list[str]:
        return next(item for item in self.plan()["lenses"] if item["lens"] == lens)["missing"]

    def answered(self, *lens: str, tier: str) -> int:
        empty = self.root / "empty.json"
        empty.write_text(json.dumps([]), encoding="utf-8")
        return asked(self.root, self.env, "record", "--repo", str(self.repo), "--target", self.target, "--lens", *lens, "--findings", str(empty), "--tier", tier).returncode

    def test_an_answer_without_a_brief_or_for_a_change_that_moved_since_leaves_every_part_due(self):
        for lens in ("standards", "legal"):
            with self.subTest(lens=lens):
                self.assertNotEqual(self.answered(lens, tier="full"), 0)
                self.ok("brief", "--repo", str(self.repo), "--target", self.target, "--lens", lens)
                change(self.repo, {"src/late.py": f"LENS = '{lens}'\n"}, "late")
                self.assertNotEqual(self.answered(lens, tier="full"), 0)
                self.assertIn("src/late.py", self.missing(lens))
                self.ok("brief", "--repo", str(self.repo), "--target", self.target, "--lens", lens)
                self.assertEqual((self.answered(lens, tier="full"), self.missing(lens)), (0, []))

    def test_a_brief_for_a_small_review_proves_nothing_for_a_large_one(self):
        self.ok("brief", "--repo", str(self.repo), "--target", self.target, "--lens", "standards", "--tier", "medium")
        self.assertNotEqual(self.answered("standards", tier="full"), 0)
        self.assertEqual(self.answered("standards", tier="medium"), 0)

    def test_a_harness_skill_which_gets_no_brief_is_recorded_as_before(self):
        self.assertEqual(self.answered("harness:code-review", "--harness", "code-review", tier="full"), 0)

    def test_a_file_that_became_a_link_is_judged_and_no_scanner_follows_it(self):
        (self.repo / "src" / "logo.bin").write_bytes(bytes(range(256)))
        change(self.repo, {"src/kept.py": "KEPT = 1\n"}, "more")
        for name in ("app.py", "logo.bin"):
            (self.repo / "src" / name).unlink()
            (self.repo / "src" / name).symlink_to("/etc/hostname")
        change(self.repo, {"src/kept.py": "KEPT = 2\n"}, "links")
        self.target = "range HEAD~1..HEAD"
        self.assertEqual(sorted(self.missing("standards")), ["src/app.py", "src/kept.py", "src/logo.bin"])
        scope = script("review_scope").Scope("range", "HEAD~1", "HEAD", self.target)
        named = script("review_lenses").principles_command(self.repo, scope, ["src/app.py", "src/kept.py", "src/logo.bin"])
        self.assertEqual([named[at + 1] for at, word in enumerate(named) if word == "--file"], ["src/kept.py"])

    def test_a_finding_on_a_submodule_has_no_line_of_text(self):
        scope, head = script("review_scope"), git(self.repo, "rev-parse", "HEAD").strip()
        self.assertEqual(scope.line_text(self.repo, head, 1), "")
        self.assertEqual(scope.line_text(self.repo, git(self.repo, "rev-parse", "HEAD:src/app.py").strip(), 1), "VALUE = 2")

    def test_reading_a_change_starts_no_program_the_repository_names(self):
        author = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        signed(self.repo, {**os.environ, **author})
        scope, seen = script("review_scope"), witness(self.repo, self.root)
        whole = scope.Scope(scope.RANGE, self.base, "HEAD", self.target)
        self.assertIn("src/app.py", scope.changed(self.repo, whole))
        self.assertTrue(scope.patch_id(self.repo, whole))
        scope.git(self.repo, "log", "--format=%T", f"{self.base}..HEAD")
        scope.git(self.repo, "ls-files", "-z")
        self.assertFalse(seen.exists())
        git(self.repo, "diff", self.base, "HEAD")
        self.assertTrue(seen.exists(), "the probe must start under a bare git")


if __name__ == "__main__":
    unittest.main()
