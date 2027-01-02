"""What the review does with a file git names no size for."""

from __future__ import annotations

import unittest

from review_support import ReviewCase, git

GONE = "1" * 40


class TestUnsized(ReviewCase):
    def staged(self, mode: str, path: str) -> None:
        git(self.repo, "update-index", "--add", "--cacheinfo", f"{mode},{GONE},{path}")

    def test_a_file_without_a_known_size_ends_the_review_and_is_named(self) -> None:
        self.staged("100644", "data/gone.txt")
        for command in ("plan", "run", "verdict"):
            with self.subTest(command=command):
                done = self.call(command, "--repo", str(self.repo), "--target", "staged")
                self.assertEqual(done.returncode, 2, done.stdout)
                self.assertIn("git holds no content here for data/gone.txt, so nobody can read the change", done.stderr)
                self.assertIn(f"`git cat-file -p {GONE}`", done.stderr)

    def test_a_submodule_has_no_size_and_stays_in_the_review(self) -> None:
        self.staged("160000", "lib")
        self.target = "staged"
        plan = self.plan()
        self.assertEqual((plan["files"], plan["left_out"]), (1, {}))


if __name__ == "__main__":
    unittest.main()
