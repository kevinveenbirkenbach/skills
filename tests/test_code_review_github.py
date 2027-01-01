"""What GitHub checks anyway is not checked here first; the search for secrets always is."""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
from unittest import TestCase, main, mock

from review_support import (
    ReviewCase,
    change,
    git,
    script,
    starts,
    stored_stamp,
)

WORKFLOW = ".github/workflows/ci.yml"
CALL = "on: pull_request\njobs:\n  quality:\n    uses: infinito-nexus/quality/.github/workflows/quality.yml@0123456789abcdef\n"
LEFT = "left the quality check to GitHub"


class GitHubCase(ReviewCase):
    def setUp(self):
        super().setUp()
        git(self.repo, "config", "url.git@github.com:o/r.git.insteadOf", str(self.root / "remote.git"))
        self.pin("github.com/o/r", CALL)

    def pin(self, where: str, text: str) -> None:
        """Lists the workflow as read when it held text."""
        blobs = {WORKFLOW: self.blob(text)}
        (self.root / "skills/kvb-code-review/scripts/review_github.json").write_text(json.dumps({where: blobs}), encoding="utf-8")

    def blob(self, text: str) -> str:
        path = self.root / "workflow.yml"
        path.write_text(text, encoding="utf-8")
        return git(self.repo, "hash-object", str(path)).strip()

    def workflow(self, text: str) -> None:
        self.landed({WORKFLOW: text})

    def landed(self, files: dict[str, str]) -> None:
        """Puts the files on the default branch and below the change."""
        git(self.repo, "switch", "-q", "-c", "with-workflow", self.base, "--no-track")
        change(self.repo, files, "workflow")
        git(self.repo, "update-ref", "refs/remotes/origin/master", "HEAD")
        git(self.repo, "switch", "-q", "master")
        git(self.repo, "rebase", "-q", "with-workflow")
        self.base = git(self.repo, "rev-parse", "with-workflow").strip()
        self.target = f"range {self.base}..HEAD"

    def jobs(self, *flags: str) -> set[str]:
        told = json.loads(self.ok("run", "--repo", str(self.repo), "--target", self.target, "--dry-run", *flags))
        return {*told["jobs"], *told["skipped"]}

    def ran(self) -> list[list[str]]:
        self.ok("run", "--repo", str(self.repo), "--target", self.target)
        return [entry[2] for entry in starts(self.root) if entry[0] == "quality" and entry[2][0] == "check"]

    def verdict(self) -> str:
        return self.call("verdict", "--repo", str(self.repo), "--target", self.target).stdout


class LeftToGitHub(GitHubCase):
    def setUp(self):
        super().setUp()
        self.workflow(CALL)

    def test_a_push_leaves_quality_to_github_and_still_looks_for_secrets(self):
        [asked] = self.ran()
        rules = [asked[at + 1] for at, word in enumerate(asked) if word == "--rule"]
        self.assertEqual(rules, list(script("review_lenses").SECRET_RULES))
        told = self.verdict()
        self.assertIn(f"left to GitHub: quality: {WORKFLOW}", told)
        self.assertNotIn("unreviewed: quality", told)
        self.assertNotIn("secrets", told.partition("unreviewed:")[2].partition("\n")[0])

    def test_a_merge_and_a_release_keep_the_whole_check(self):
        self.assertNotIn("quality", self.jobs())
        for occasion in ("merge", "release"):
            with self.subTest(occasion=occasion):
                self.assertLessEqual({"quality", "secrets"}, self.jobs("--occasion", occasion))

    def test_a_workflow_nobody_read_leaves_the_check_here(self):
        self.pin("github.com/o/r", CALL + "# newer\n")
        self.assertLessEqual({"quality", "secrets"}, self.jobs())
        self.pin("github.com/o/another", CALL)
        self.assertLessEqual({"quality", "secrets"}, self.jobs())

    def test_a_workflow_the_change_or_the_default_branch_alters_leaves_the_check_here(self):
        with self.subTest("the change"):
            change(self.repo, {WORKFLOW: CALL + "    if: false\n"}, "switched off")
            self.assertIn("quality", self.jobs())
            git(self.repo, "reset", "-q", "--hard", "HEAD^")
            self.assertNotIn("quality", self.jobs())
        with self.subTest("the default branch"):
            git(self.repo, "switch", "-q", "with-workflow")
            change(self.repo, {WORKFLOW: CALL + "    if: false\n"}, "switched off there")
            git(self.repo, "update-ref", "refs/remotes/origin/master", "HEAD")
            git(self.repo, "switch", "-q", "master")
            self.assertIn("quality", self.jobs())

    def test_a_target_outside_github_leaves_the_check_here(self):
        git(self.repo, "remote", "set-url", "--push", "origin", "git@git.example.org:o/r.git")
        self.assertIn("quality", self.jobs())

    def test_a_last_commit_github_skips_leaves_the_check_here(self):
        change(self.repo, {"src/app.py": "VALUE = 3\n"}, "small thing [skip ci]")
        self.assertIn("quality", self.jobs())

    def test_a_staged_change_is_read_from_the_index(self):
        self.target = "staged"
        (self.repo / "src/app.py").write_text("VALUE = 4\n", encoding="utf-8")
        git(self.repo, "add", "src/app.py")
        self.assertNotIn("quality", self.jobs())
        (self.repo / WORKFLOW).write_text(CALL + "    if: false\n", encoding="utf-8")
        self.assertNotIn("quality", self.jobs(), "a workflow that is only in the work tree")
        git(self.repo, "add", WORKFLOW)
        self.assertLessEqual({"quality", "secrets"}, self.jobs())


class SecretsInEveryCommit(GitHubCase):
    def undone(self) -> None:
        """Adds a commit and takes it back, so the tree is what it was."""
        change(self.repo, {"src/key.py": "KEY = 'x'\n"}, "add")
        git(self.repo, "rm", "-q", "src/key.py")
        git(self.repo, "commit", "-qm", "take back")

    def asked(self) -> int:
        return sum("--rule" in argv for argv in self.ran())

    def test_a_commit_taken_back_is_searched_although_the_files_did_not_change(self):
        self.assertEqual(self.asked(), 1)
        self.assertEqual(self.asked(), 1, "nothing new is searched again")
        self.undone()
        self.assertEqual(self.asked(), 2)

    def test_a_range_that_leaves_no_file_is_searched_too(self):
        self.target = f"range {git(self.repo, 'rev-parse', 'HEAD').strip()}..HEAD"
        self.undone()
        self.assertEqual(self.asked(), 1)

    def test_without_the_tool_nobody_searched_and_the_push_stays_pending(self):
        (self.root / "bin" / "quality").unlink()
        self.workflow(CALL)
        self.reviewed([])
        told = self.verdict()
        self.assertIn("verdict: pending", told)
        self.assertIn("secrets", told.partition("unreviewed:")[2].partition("\n")[0])

    def test_the_same_files_on_another_base_are_searched_again(self):
        change(self.repo, {"src/more.py": "MORE = 1\n"}, "more")
        whole, self.target = self.target, "range HEAD^..HEAD"
        self.assertEqual(self.asked(), 1)
        git(self.repo, "reset", "-q", "--soft", self.base)
        git(self.repo, "commit", "-qm", "all in one")
        self.target = whole
        self.assertEqual(self.asked(), 2)

    def test_the_answer_for_a_staged_change_holds_for_its_commit(self):
        whole, self.target = self.target, "staged"
        (self.repo / "src/more.py").write_text("MORE = 1\n", encoding="utf-8")
        git(self.repo, "add", "src/more.py")
        self.assertEqual(self.asked(), 1)
        git(self.repo, "commit", "-qm", "more")
        self.target = "range HEAD^..HEAD"
        self.assertEqual(self.asked(), 1)
        self.target = whole
        self.assertEqual(self.asked(), 2)

    def test_a_stamp_of_the_old_tool_still_lets_its_push_out(self):
        tree = git(self.repo, "rev-parse", "HEAD^{tree}").strip()
        stored_stamp(self.root, tree, {"verdict": "clean", "tier": "full", "occasion": "push", "lenses": {"quality": "1"}})
        for more in ((), ("--url", "https://github.com/o/another")):
            with self.subTest(more=more):
                self.assertIsNone(self.refused(*more))

    def test_a_link_that_becomes_a_file_and_then_one_more_blank_are_searched(self):
        (self.repo / "src/key.py").symlink_to("app.py")
        change(self.repo, {}, "link")
        (self.repo / "src/key.py").unlink()
        change(self.repo, {"src/key.py": "KEY = 'a b'\n"}, "a file now")
        self.target = "range HEAD^..HEAD"
        self.assertEqual(self.asked(), 1)
        git(self.repo, "reset", "-q", "--soft", "HEAD^")
        change(self.repo, {"src/key.py": "KEY = 'a  b'\n"}, "one more blank")
        self.assertEqual(self.asked(), 2)

    def test_what_github_was_to_check_goes_only_where_it_checks(self):
        self.workflow(CALL)
        self.stamped()
        self.assertIsNone(self.refused("--url", "https://github.com/O/r"))
        listed = ("--url", "https://github.com/O/r", "&&", "git", "push")
        self.assertIsNone(self.refused(*listed, "https://github.com/O/r", "HEAD:feature/y"))
        for more in (("--url", "https://github.com/o/another"), ("--branch", "master"), ("--branch", "main"), (*listed, "https://github.com/o/another", "HEAD:feature/y")):
            with self.subTest(more=more):
                self.assertIn("will not run it", self.refused(*more))
        self.assertIn("one stamp covers one tree", self.refused("--url", "https://github.com/O/r", "&&", "python3", "approval.py", "push", "--url", "https://github.com/O/r", "--tree", "f" * 40))

    def test_a_plain_push_is_read_by_the_remote_it_names(self):
        self.workflow(CALL)
        self.stamped()
        git(self.repo, "remote", "add", "elsewhere", "git@github.com:o/another.git")
        git(self.repo, "switch", "-q", "-c", "feature/x", "--no-track")
        stamp = script("review_stamp")
        with mock.patch.object(stamp.review_github, "PINS", self.root / "skills/kvb-code-review/scripts/review_github.json"):
            for command, silent in (("git push origin HEAD:feature/x", False), ("git fetch origin && approval.py push --worktree /x --url https://github.com/O/r", False), ("git fetch origin; approval.py push --worktree /x --url https://github.com/O/r", False), ("bash -c 'git push --force-with-lease=feature/x:1 origin feature/x'", False), ("git-sign-push", False), ("", False),
                                    ("git push elsewhere HEAD:feature/x", True), ("git push --repo=elsewhere", True), ("git push origin HEAD:feature/x && git push elsewhere HEAD:feature/x", True), ("git push git@github.com:o/another.git HEAD:feature/x", True), ("git push 'open", True)):
                with self.subTest(command=command):
                    self.assertEqual(stamp.unchecked(self.repo, {"left": True}, command), silent)
                    self.assertFalse(stamp.unchecked(self.repo, {}, command))

    def test_the_default_branch_is_known_also_where_the_settings_of_a_branch_name_no_remote(self):
        git(self.repo, "switch", "-q", "-c", "feature/y", "--no-track")
        self.assertIn("refs/remotes/origin/master", script("remerge").everybodys(self.repo))
        self.assertEqual(script("remerge").covering(self.repo), [])

    def test_a_message_that_silences_github_after_the_stamp_is_refused(self):
        self.workflow(CALL)
        self.stamped()
        self.assertIsNone(self.refused())
        git(self.repo, "commit", "-q", "--amend", "-m", "workflow [skip ci]")
        self.assertIn("will not run it", self.refused())

    def test_a_commit_name_that_is_an_option_writes_no_file(self):
        self.workflow(CALL)
        self.stamped()
        written = self.root / "written"
        self.assertIn("no clean review", self.refused(f"--sha=--output={written}"))
        self.assertFalse(written.exists())

    def test_a_git_push_sends_only_the_tree_the_stamp_covers(self):
        self.workflow(CALL)
        self.stamped()
        for sent in ("HEAD:feature/x", "HEAD:feature/x 2>&1 > /tmp/x", "+HEAD:feature/x;", "--delete feature/old"):
            with self.subTest(sent=sent):
                self.assertIsNone(self.refused("&&", "git", "push", "origin", sent))
        for sent in ("HEAD~1:feature/y", "$B", "--all", "HEAD:feature/x' 'HEAD~1:feature/y"):
            with self.subTest(sent=sent):
                self.assertIn("no clean review", self.refused("&&", "git", "push", "origin", f"'{sent}'"))

    def stamped(self) -> None:
        self.reviewed([])
        self.ok("stamp", "--repo", str(self.repo), "--target", self.target)

    def inside(self, stamps):
        """Returns a context in which stamps, loaded here, reads this case's list and store."""
        both = contextlib.ExitStack()
        both.enter_context(mock.patch.dict(os.environ, self.env, clear=True))
        both.enter_context(mock.patch.object(stamps.review_github, "PINS", self.root / "skills/kvb-code-review/scripts/review_github.json"))
        return both

    def refused(self, *more: str) -> str | None:
        stamps = script("review_stamp")
        with SecretsInEveryCommit.inside(self, stamps):
            tree, sha = (git(self.repo, "rev-parse", name).strip() for name in ("HEAD^{tree}", "HEAD"))
            return stamps.refusal(str(self.repo), f"python3 approval.py push --worktree {self.repo} --sha {sha} --tree {tree} --branch feature/x {' '.join(more)}")


class NotCheckedHere(GitHubCase):
    """A branch whose quality check was left to GitHub, on its way into the default branch."""

    def setUp(self):
        super().setUp()
        self.workflow(CALL)
        git(self.repo, "switch", "-q", "-c", "feature/x", "--no-track")
        self.review_of(self.target)

    def review_of(self, target: str, *flags: str) -> None:
        self.target = target
        self.ok("run", "--repo", str(self.repo), "--target", target, *flags)
        for lens in ("standards", "legal"):
            path = self.root / "none.json"
            path.write_text("[]", encoding="utf-8")
            self.ok("record", "--repo", str(self.repo), "--target", target, "--lens", lens, "--findings", str(path), *flags)
        self.ok("stamp", "--repo", str(self.repo), "--target", target, *flags)

    def others(self) -> None:
        git(self.repo, "switch", "-q", "-c", "others", "origin/master", "--no-track")
        change(self.repo, {"src/others.py": "OTHERS = 1\n"}, "work of others")
        git(self.repo, "update-ref", "refs/remotes/origin/master", "HEAD")
        git(self.repo, "switch", "-q", "feature/x")

    def refused(self) -> str | None:
        return SecretsInEveryCommit.refused(self)

    def pushed(self) -> str:
        """Lets the reviewed branch out and returns the commit it ends at."""
        git(self.repo, "update-ref", "refs/remotes/origin/feature/x", "HEAD")
        git(self.repo, "branch", "-q", "--set-upstream-to", "origin/feature/x")
        return git(self.repo, "rev-parse", "HEAD").strip()

    def test_a_pushed_branch_with_nothing_new_did_not_run_the_check(self):
        self.pushed()
        with self.assertRaisesRegex(AssertionError, LEFT):
            self.review_of("range HEAD..HEAD", "--occasion", "merge")

    def test_a_second_commit_does_not_make_up_for_the_first(self):
        first = self.pushed()
        change(self.repo, {"src/more.py": "MORE = 1\n"}, "more")
        with self.assertRaisesRegex(AssertionError, LEFT):
            self.review_of(f"range {first}..HEAD", "--occasion", "merge")
        self.review_of(f"range {self.base}..HEAD", "--occasion", "merge")
        self.assertIsNone(self.refused())

    def test_a_start_nobody_stamped_counts_as_left(self):
        change(self.repo, {"src/more.py": "MORE = 1\n"}, "more")
        first = self.pushed()
        change(self.repo, {"src/last.py": "LAST = 1\n"}, "last")
        with self.assertRaisesRegex(AssertionError, LEFT):
            self.review_of(f"range {first}..HEAD", "--occasion", "merge")

    def left(self, target: str, quality: str | None) -> bool | None:
        before, scopes = script("review_left"), script("review_scope")
        with SecretsInEveryCommit.inside(self, before):
            return before.left(self.repo, scopes.resolve(self.repo, target), {"quality": quality})

    def test_a_check_that_broke_off_does_not_count_as_run(self):
        self.assertEqual([self.left(self.target, version) for version in (None, "1")], [True, False])

    def test_a_clone_of_a_clone_passes_on_what_it_knows_and_what_it_does_not(self):
        first = self.pushed()
        git(self.repo, "remote", "set-url", "--push", "origin", str(self.root / "remote"))
        git(self.repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/feature/x")
        change(self.repo, {"src/more.py": "MORE = 1\n"}, "more")
        change(self.repo, {"src/last.py": "LAST = 1\n"}, "last")
        self.assertEqual([self.left(f"range {start}..HEAD", "1") for start in (first, "HEAD^", self.base)], [True, None, False])
        self.assertIsNone(self.left(self.target, None))
        git(self.repo, "update-ref", "refs/remotes/origin/master", first)
        self.assertFalse(self.left(f"range {first}..HEAD", "1"), "main holds the branch already")

    def test_what_a_clone_did_not_know_counts_as_left_where_github_checks(self):
        change(self.repo, {"src/more.py": "MORE = 1\n"}, "more")
        tree = git(self.repo, "rev-parse", "HEAD^{tree}").strip()
        change(self.repo, {"src/last.py": "LAST = 1\n"}, "last")
        for entry, left in (({"verdict": "clean", "left": None}, True), ({"verdict": "waived"}, True), ({"verdict": "clean"}, False)):
            with self.subTest(entry=entry):
                stored_stamp(self.root, tree, entry)
                self.assertIs(self.left("range HEAD^..HEAD", "1"), left)

    def test_the_way_out_is_open_after_the_default_branch_came_in(self):
        self.pushed()
        self.others()
        git(self.repo, "merge", "-q", "--no-edit", "origin/master")
        self.review_of("range origin/master..HEAD", "--occasion", "merge")
        self.assertIsNone(self.refused())

    def test_a_branch_that_left_quality_to_github_is_not_enough_for_a_merge_into_the_default(self):
        git(self.repo, "switch", "-q", "-C", "master", "origin/master")
        git(self.repo, "merge", "-q", "--no-ff", "--no-edit", "feature/x")
        with self.assertRaisesRegex(AssertionError, LEFT):
            self.review_of("merge HEAD", "--occasion", "merge")

    def test_taking_the_default_branch_in_does_not_make_up_for_the_check_that_never_ran(self):
        self.pushed()
        self.others()
        git(self.repo, "merge", "-q", "--no-edit", "origin/master")
        self.review_of("merge HEAD")
        git(self.repo, "commit", "-q", "--amend", "-m", "merge [skip ci]")
        self.assertIn("will not run it", self.refused())
        git(self.repo, "commit", "-q", "--amend", "-m", "merge")
        git(self.repo, "switch", "-q", "-C", "master", "origin/master")
        git(self.repo, "merge", "-q", "--no-ff", "--no-edit", "feature/x")
        with self.assertRaisesRegex(AssertionError, LEFT):
            self.review_of("merge HEAD", "--occasion", "merge")

    def test_a_branch_that_ran_the_check_here_may_be_merged(self):
        self.review_of(self.target, "--occasion", "merge")
        git(self.repo, "switch", "-q", "-C", "master", "origin/master")
        git(self.repo, "merge", "-q", "--no-ff", "--no-edit", "feature/x")
        self.review_of("merge HEAD", "--occasion", "merge")
        self.assertIsNone(self.refused())


class SecretsCommand(GitHubCase):
    def asked(self, target: str) -> list[str] | str:
        lenses, scopes = script("review_lenses"), script("review_scope")
        with mock.patch.dict(os.environ, self.env, clear=True):
            return lenses.quality_command(lenses.SECRETS, self.repo, scopes.resolve(self.repo, target))

    def test_a_first_push_of_several_commits_is_not_answered_by_the_last_one(self):
        git(self.repo, "remote", "remove", "origin")
        self.assertIn("make it one commit first", self.asked("range root..HEAD"))
        git(self.repo, "checkout", "-q", "--orphan", "one")
        git(self.repo, "commit", "-qm", "all in one")
        self.assertIn("--all", self.asked("range root..HEAD"))

    def test_a_range_that_ends_elsewhere_is_not_answered_by_the_commit_checked_out(self):
        change(self.repo, {"src/app.py": "VALUE = 9\n"}, "later")
        self.assertIn("another one", self.asked(f"range {self.base}..HEAD^"))
        self.assertIn(self.base, self.asked(self.target))


class Findings(TestCase):
    def test_a_verdict_on_an_unread_file_holds_for_the_commits_it_was_made_for(self):
        [found], _ = script("parsers").secret_findings({"findings": [], "unchecked": ["dump.sql"]})
        keys = {script("review_files").keyed({"repo": Path(), "files": {}, "left_out": {}, "parts": {}}, [found], sent)[0]["key"] for sent in ("trees of one", "trees of another")}
        self.assertEqual(len(keys), 2)

    def test_two_secrets_on_the_same_line_of_two_commits_stay_two_findings(self):
        entry = {"rule": "security.secret", "severity": "critical", "path": "a.py", "line": 1, "message": "a key"}
        found, failed = script("parsers").secret_findings({"findings": [{**entry, "commit": "a" * 40}, {**entry, "commit": "b" * 40}]})
        self.assertIsNone(failed)
        self.assertEqual(len({item["key"] if "key" in item else item["rule"] for item in found}), 2)

    def test_two_secrets_on_one_line_stay_two_findings_and_keep_their_rules(self):
        entry = {"rule": "security.secret", "severity": "critical", "path": "a.json", "line": 1, "message": "a key"}
        for more in ({}, {"commit": "a" * 40}):
            with self.subTest(more=more):
                first, second = ([item["rule"] for item in script("parsers").secret_findings({"findings": [{**entry, **more}] * 2})[0]] for _ in range(2))
                self.assertEqual((len(set(first)), first), (2, second))

    def test_a_file_the_tool_could_not_read_waits_for_a_skeptic(self):
        [found], failed = script("parsers").secret_findings({"findings": [], "unchecked": ["dump.sql"]})
        self.assertEqual((found["path"], found["severity"], failed), ("dump.sql", "high", None))

    def test_a_run_that_broke_off_is_no_answer(self):
        for code, broken in ((0, False), (1, False), (2, True)):
            with self.subTest(code=code):
                _, failed = script("parsers").parsed("secrets", {"code": code, "stdout": '{"findings": []}', "stderr": "x"})
                self.assertEqual(failed is not None, broken)

    def test_a_report_without_a_list_of_findings_is_no_answer(self):
        for report in ({}, [], {"findings": None}, {"error": "no database"}):
            with self.subTest(report=report):
                self.assertEqual(script("parsers").secret_findings(report), ([], "unreadable report"))


if __name__ == "__main__":
    main()
