"""The search for secrets speaks of what a change sends itself, not of what a merge brings along."""

from __future__ import annotations

import json
from unittest import main

from review_support import ReviewCase, change, git, starts, stored_stamp

BOTH, THEIRS, MINE, ODD = "src/app.py", "src/theirs.py", "src/mine.py", "src/zz\\udc80"


class BroughtAlong(ReviewCase):
    """A feature branch that takes in what others published on the default branch."""

    def setUp(self):
        super().setUp()
        git(self.repo, "config", "url.git@github.com:o/r.git.insteadOf", str(self.root / "remote.git"))
        git(self.repo, "switch", "-q", "-c", "others", self.base, "--no-track")
        change(self.repo, {BOTH: "VALUE = 7\nNAME = 'app'\n", THEIRS: "THEIRS = 1\n"}, "work of others")
        self.others = git(self.repo, "rev-parse", "HEAD").strip()
        git(self.repo, "switch", "-q", "master")
        change(self.repo, {MINE: "MINE = 1\n"}, "mine")
        self.mine = git(self.repo, "rev-parse", "HEAD").strip()
        self.found(*({"path": path} for path in (BOTH, THEIRS, ODD)))

    def published(self) -> None:
        git(self.repo, "update-ref", "refs/remotes/origin/master", self.others)

    def found(self, *entries: dict) -> None:
        """Lets the stand-in for quality report a key at each entry and a file nobody could read."""
        whole = {"rule": "security.secret", "severity": "critical", "line": 1, "message": "a key"}
        self.env["REVIEW_FAKE"] = json.dumps({"quality": {"out": {"findings": [{**whole, **entry} for entry in entries], "unchecked": [THEIRS]}}})

    def merging(self) -> None:
        git(self.repo, "merge", "-q", "--no-commit", "-X", "ours", "others")
        (self.repo / BOTH).write_text("VALUE = 9\nNAME = 'app'\n", encoding="utf-8")
        git(self.repo, "add", BOTH)
        self.target = "staged"

    def merged(self, target: str) -> None:
        self.merging()
        git(self.repo, "commit", "-q", "--no-edit")
        self.target = target

    def searched(self) -> int:
        """Runs the scripts and returns how often secrets were searched so far."""
        self.ok("run", "--repo", str(self.repo), "--target", self.target)
        return sum(entry[0] == "quality" and "--rule" in entry[2] for entry in starts(self.root))

    def named(self) -> list[str]:
        return sorted({entry["path"] for entry in self.plan()["skeptics"] if entry["lens"] == "secrets"})

    def test_an_open_merge_answers_for_its_commit_and_names_only_what_the_merger_wrote(self):
        self.published()
        self.merging()
        self.assertEqual((self.searched(), self.named()), (1, [BOTH, ODD]))
        git(self.repo, "commit", "-q", "--no-edit")
        self.target = "range HEAD^1..HEAD"
        self.assertEqual((self.lens("secrets")["status"], self.named()), ("cached", [BOTH, ODD]))

    def test_a_merge_target_names_neither_files_nor_commits_of_its_parents(self):
        self.published()
        git(self.repo, "update-ref", "refs/remotes/origin/mine", self.mine)
        git(self.repo, "config", "branch.master.merge", "refs/heads/mine")
        self.merged("merge HEAD")
        head = git(self.repo, "rev-parse", "HEAD").strip()
        self.found({"path": BOTH, "commit": self.others}, {"path": THEIRS}, {"path": MINE, "commit": head})
        self.searched()
        self.assertEqual(self.named(), [MINE])

    def test_a_merged_branch_that_is_only_stamped_is_searched_for_what_it_took_back(self):
        git(self.repo, "switch", "-q", "others")
        change(self.repo, {THEIRS: "THEIRS = 2\n"}, "a key")
        key = git(self.repo, "rev-parse", "HEAD").strip()
        change(self.repo, {THEIRS: "THEIRS = 1\n"}, "take back")
        git(self.repo, "switch", "-q", "master")
        for side in ("master", "others"):
            stored_stamp(self.root, git(self.repo, "rev-parse", f"{side}^{{tree}}").strip(), {"verdict": "clean"})
        git(self.repo, "merge", "-q", "--no-ff", "--no-edit", "-X", "ours", "others")
        self.target = "merge HEAD"
        self.found({"path": THEIRS, "commit": key})
        self.assertEqual((self.searched(), self.named()), (1, [THEIRS]))

    def test_a_default_branch_in_a_folder_of_this_machine_publishes_nothing(self):
        git(self.repo, "config", "--unset", "url.git@github.com:o/r.git.insteadOf")
        git(self.repo, "remote", "set-url", "--push", "origin", "git@github.com:o/r.git")
        self.published()
        self.merging()
        self.assertEqual((self.searched(), self.named()), (1, [BOTH, THEIRS, ODD]))

    def test_work_of_others_that_nobody_published_is_searched_and_named(self):
        self.merging()
        self.assertEqual((self.searched(), self.named()), (1, [BOTH, THEIRS, ODD]))
        git(self.repo, "commit", "-q", "--no-edit")
        self.target = "range HEAD^1..HEAD"
        self.assertEqual(self.lens("secrets")["status"], "run")
        self.assertEqual((self.searched(), self.named()), (2, [BOTH, THEIRS, ODD]))

    def test_a_range_names_the_own_commits_and_leaves_out_the_published_ones(self):
        self.published()
        self.merged(f"range {self.base}..HEAD")
        self.found({"path": MINE, "commit": self.mine}, {"path": THEIRS, "commit": self.others}, {"path": ODD, "commit": "f" * 40})
        self.searched()
        self.assertEqual(self.named(), [MINE, ODD])


if __name__ == "__main__":
    main()
