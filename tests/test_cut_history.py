from __future__ import annotations

import importlib
from unittest import main

from merge_fixture import MergeFixture, staged_diff, staged_tree
from test_hub_operator_tasks import git

signing = importlib.import_module("signing")


class TestCutHistory(MergeFixture):
    def test_the_walk_over_approved_commits_names_the_cut_and_the_way_out(self):
        self.approve(self.main, self.side)
        self.assertEqual(self.view_of(self.side), (signing.RESOLUTION, ""))
        cut = self.root / "cut"
        git(self.root, "clone", "-q", "--depth", "1", "--no-single-branch", "--branch", "main", f"file://{self.repo}", str(cut))
        base = git(self.repo, "rev-parse", f"{self.main}~1").strip()
        for call in (lambda: staged_tree.reviewed_view(cut, self.parents, self.ledger, ""), lambda: staged_tree.ancestor(cut, self.main, self.side)):
            with self.assertRaisesRegex(signing.Refused, f"cut off before commit {base}; run git fetch --unshallow"):
                call()
        git(cut, "fetch", "-q", "--unshallow")
        self.assertEqual(staged_tree.reviewed_view(cut, self.parents, self.ledger, ""), (signing.RESOLUTION, ""))

    def test_a_cut_history_without_a_common_commit_names_the_way_out(self):
        cut = self.root / "cut"
        git(self.root, "clone", "-q", "--depth", "1", "--no-single-branch", "--branch", "main", f"file://{self.repo}", str(cut))
        with self.assertRaisesRegex(staged_diff.DiffError, "no common commit in the part of the history .* run git fetch --unshallow"):
            staged_diff.merge_preview(cut, self.side, None)
        git(cut, "fetch", "-q", "--unshallow")
        self.assertEqual(staged_diff.merge_preview(cut, self.side, None)["target"], self.side)


if __name__ == "__main__":
    main()
