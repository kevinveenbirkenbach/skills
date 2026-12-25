"""A push leaves the slow scan to GitHub, and nothing forgets that its answer is still open."""

from __future__ import annotations

from unittest import main

import test_code_review_github as github
from review_support import (
    STORE,
    change,
    git,
    script,
    starts,
    store_module,
)


class ScanOnGitHub(github.GitHubCase):
    """The repository of these skills, whose default branch holds the scan already."""

    def setUp(self):
        super().setUp()
        self.answer = script("review_answer")
        git(self.repo, "config", "--unset", "url.git@github.com:o/r.git.insteadOf")
        git(self.repo, "config", f"url.git@github.com:{self.answer.HOME}.git.insteadOf", str(self.root / "remote.git"))
        self.landed({path: path for path in (*self.answer.TRUSTED[:-1], f"{self.answer.SCRIPTS}/security.py")})
        git(self.repo, "switch", "-q", "-c", "feature/x", "--no-track")

    def scan(self) -> object:
        """Returns what the stamp of HEAD says of the scan."""
        with store_module().opened(self.root / STORE) as connection:
            tree = git(self.repo, "rev-parse", "HEAD^{tree}").strip()
            return store_module().fetched(connection, "stamps", [tree])[tree]["value"]["scan"]

    def review_of(self, target: str, *flags: str) -> object:
        github.NotCheckedHere.review_of(self, target, *flags)
        return self.scan()

    def test_a_push_leaves_the_scan_to_github_and_only_the_scan(self):
        self.assertEqual(self.jobs("--here") - self.jobs(), {"security"})
        self.assertIn("secrets", self.jobs())
        self.assertTrue(self.review_of(self.target))
        self.assertEqual([entry[0] for entry in starts(self.root) if entry[0] == "security"], [])
        told = self.verdict()
        self.assertIn(f"left to GitHub: security: {self.answer.WORKFLOW}", told)
        self.assertNotIn("unreviewed: security", told)

    def test_a_merge_a_release_and_a_commit_github_skips_are_scanned_here(self):
        for occasion in ("merge", "release"):
            with self.subTest(occasion=occasion):
                self.assertIn("security", self.jobs("--occasion", occasion))
        change(self.repo, {"src/app.py": "VALUE = 3\n"}, "small thing [skip ci]")
        self.assertIn("security", self.jobs())

    def test_a_branch_github_does_not_scan_is_scanned_here(self):
        for name in ("claude/x", "Feature/x", "patch-1"):
            with self.subTest(name=name):
                git(self.repo, "branch", "-q", "-m", name)
                self.assertIn("security", self.jobs())

    def test_a_change_of_the_scan_itself_and_another_repository_are_scanned_here(self):
        with self.subTest("another repository"):
            git(self.repo, "remote", "set-url", "--push", "origin", "git@github.com:o/r.git")
            self.assertIn("security", self.jobs())
            git(self.repo, "remote", "set-url", "--push", "origin", str(self.root / "remote.git"))
            self.assertNotIn("security", self.jobs())
        for path in (self.answer.CERTIFICATE, f"{self.answer.SCRIPTS}/new.py"):
            with self.subTest(path=path):
                change(self.repo, {path: "changed"}, "the scan")
                self.assertIn("security", self.jobs())
                git(self.repo, "reset", "-q", "--hard", "HEAD^")

    def test_a_staged_change_of_the_scan_is_read_from_the_index(self):
        self.target = "staged"
        (self.repo / "src/app.py").write_text("VALUE = 4\n", encoding="utf-8")
        git(self.repo, "add", "src/app.py")
        self.assertNotIn("security", self.jobs())
        (self.repo / self.answer.CERTIFICATE).write_text("changed", encoding="utf-8")
        git(self.repo, "add", self.answer.CERTIFICATE)
        self.assertIn("security", self.jobs())

    def test_the_scan_stays_open_until_a_run_here_covers_everything_that_was_left(self):
        self.assertTrue(self.review_of(self.target))
        first = github.NotCheckedHere.pushed(self)
        change(self.repo, {"src/more.py": "MORE = 1\n"}, "more")
        self.assertTrue(self.review_of(f"range {first}..HEAD", "--here"), "the first commit is not scanned yet")
        with self.assertRaisesRegex(AssertionError, "left the scan to GitHub"):
            self.review_of(f"range {first}..HEAD", "--occasion", "merge")
        self.assertFalse(self.review_of(f"range {self.base}..HEAD", "--here"))
        self.assertIn("security (kvb-check-security) ran", self.verdict(), "what ran here is shown without the flag too")

    def owed(self, target: str, scan: str) -> bool:
        """Args:
            scan: the version of the scan that ran here, "" for none.

        Returns:
            Whether review_left.owed() calls the scan of the target open.
        """
        before, scopes = script("review_left"), script("review_scope")
        with github.SecretsInEveryCommit.inside(self, before):
            return before.owed(self.repo, scopes.resolve(self.repo, target), {self.answer.LENS: scan or None})

    def test_a_clone_of_a_clone_remembers_a_scan_that_was_left_and_owes_none_of_its_own(self):
        self.assertTrue(self.review_of(self.target))
        first = git(self.repo, "rev-parse", "HEAD").strip()
        change(self.repo, {"src/more.py": "MORE = 1\n"}, "more")
        git(self.repo, "remote", "set-url", "--push", "origin", str(self.root / "another-clone"))
        self.assertTrue(self.owed(f"range {first}..HEAD", "v1"), "the first commit was left to GitHub")
        first = git(self.repo, "rev-parse", "HEAD").strip()
        change(self.repo, {"src/last.py": "LAST = 1\n"}, "last")
        self.assertTrue(self.owed(f"range {first}..HEAD", "v1"), "nobody stamped the commit before it")
        git(self.repo, "rm", "-q", self.answer.WORKFLOW)
        git(self.repo, "commit", "-qm", "another repository")
        self.assertFalse(self.owed(f"range {first}..HEAD", ""), "a repository GitHub does not scan owes nothing")

    def test_the_scan_of_both_parents_counts_for_a_merge(self):
        self.assertFalse(self.review_of(self.target, "--here"))
        ours = git(self.repo, "rev-parse", "HEAD").strip()
        git(self.repo, "switch", "-q", "-c", "feature/side", self.base, "--no-track")
        change(self.repo, {"src/side.py": "SIDE = 1\n"}, "side")
        side = git(self.repo, "rev-parse", "HEAD").strip()
        for flags, left in (((), True), (("--here",), False)):
            with self.subTest(flags=flags):
                git(self.repo, "switch", "-q", "feature/side")
                self.assertEqual(self.review_of(f"range {self.base}..HEAD", *flags), left)
                git(self.repo, "switch", "-q", "-C", "both", ours)
                git(self.repo, "merge", "-q", "--no-ff", "-m", "both", side)
                self.assertEqual(script("review_left").parents(self.repo, "HEAD"), [ours, side])
                self.assertEqual(self.owed("merge HEAD", "v1"), left)

    def test_a_waiver_keeps_the_scan_open_that_was_left_before_it(self):
        stamps, tree = script("review_stamp"), git(self.repo, "rev-parse", "HEAD^{tree}").strip()
        answer = f"waive the review of tree {tree} (x): {stamps.WAIVE}"
        for before in (None, {"verdict": "clean", "scan": False}, {"verdict": "clean", "scan": True}):
            with self.subTest(before=before), github.SecretsInEveryCommit.inside(self, stamps):
                if before:
                    stamps.recorded(self.repo, tree, before)
                stamps.waive(self.repo, "m", answer, "Skills", {"match": True, "text": answer})
                self.assertEqual(self.scan(), bool(before) and before["scan"])

    def test_a_waiver_of_the_next_commit_keeps_the_scan_of_the_one_before_open(self):
        self.assertTrue(self.review_of(self.target))
        github.NotCheckedHere.pushed(self)
        change(self.repo, {"src/more.py": "MORE = 1\n"}, "more")
        stamps, tree = script("review_stamp"), git(self.repo, "rev-parse", "HEAD^{tree}").strip()
        answer = f"waive the review of tree {tree} (x): {stamps.WAIVE}"
        with github.SecretsInEveryCommit.inside(self, stamps):
            stamps.waive(self.repo, "m", answer, "Skills", {"match": True, "text": answer})
            self.assertTrue(self.scan())

    def test_a_waiver_names_the_open_scan_of_an_earlier_commit_nobody_pushed_yet(self):
        self.assertTrue(self.review_of(self.target))
        change(self.repo, {"src/more.py": "MORE = 1\n"}, "more")
        change(self.repo, {"src/last.py": "LAST = 1\n"}, "last")
        stamps, tree = script("review_stamp"), git(self.repo, "rev-parse", "HEAD^{tree}").strip()
        answer = f"waive the review of tree {tree} (x): {stamps.WAIVE}"
        with github.SecretsInEveryCommit.inside(self, stamps):
            self.assertIn(stamps.OPEN_SCAN, stamps.question(self.repo))
            stamps.waive(self.repo, "m", answer, "Skills", {"match": True, "text": answer})
            self.assertTrue(self.scan())

    def test_a_waiver_of_the_commit_that_replaces_a_pushed_one_keeps_its_scan_open(self):
        self.assertTrue(self.review_of(self.target))
        github.NotCheckedHere.pushed(self)
        git(self.repo, "reset", "-q", "--hard", "HEAD^")
        change(self.repo, {"src/app.py": "VALUE = 9\n"}, "another way")
        stamps, tree = script("review_stamp"), git(self.repo, "rev-parse", "HEAD^{tree}").strip()
        with github.SecretsInEveryCommit.inside(self, stamps):
            asked = stamps.question(self.repo)
            for text, left in ((f"waive the review of tree {tree}?", True), (asked, False)):
                with self.subTest(text=text):
                    answer = f"Decision 1 ({text}): {stamps.WAIVE}"
                    stamps.waive(self.repo, "m", answer, "Skills", {"match": True, "text": answer})
                    self.assertEqual(self.scan(), left)

    def test_a_question_without_an_open_scan_names_none(self):
        stamps = script("review_stamp")
        with github.SecretsInEveryCommit.inside(self, stamps):
            self.assertNotIn(stamps.OPEN_SCAN, stamps.question(self.repo))

    def test_an_open_scan_goes_only_where_github_scans(self):
        stamps = script("review_stamp")
        for place, branch, silent in ((self.answer.HOME, "feature/x", False), ("o/r", "feature/x", True), (self.answer.HOME, "claude/x", True)):
            with self.subTest(place=place, branch=branch):
                command = f"approval.py push --worktree /x --branch {branch} --url https://github.com/{place}"
                self.assertEqual([stamps.unchecked(self.repo, {"left": False, "scan": scan}, command) for scan in (True, False)], [silent, False])


if __name__ == "__main__":
    main()
