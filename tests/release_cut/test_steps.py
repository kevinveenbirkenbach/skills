from __future__ import annotations

import os
import shlex
import unittest
import unittest.mock

from release_cut.fixture import TAG, Fixture, load

MESSAGE = "Fixed:\n\n- App: prints two"
STEPS = ["prepare", "pull request", "merge", "finish"]
CLOSED = {"protection": (True, ()), "a pull request rule": (False, ("deletion", "pull_request")), "a status check": (False, ("required_status_checks",))}
MERGES = {"merge commit": ("--no-ff",), "squash": ("--squash",), "fast forward": ("--ff-only",)}


class TestSteps(Fixture):
    def setUp(self):
        super().setUp()
        self.add_github()
        self.git("push", "-q", "-u", "origin", "main")
        self.attested = self.tree()
        self.pkgmgr_reports(self.pin["pkgmgr"]["two_steps"])

    def asked(self, *extra: str) -> tuple[int, dict]:
        self.respond(self.attestation(), 0)
        return self.row(*extra)

    def steps(self) -> dict:
        """Returns:
            The steps of a protected main, each under its name.
        """
        self.github_says("main", True, ())
        code, document = self.asked()
        self.assertEqual((code, document["state"]), (0, "green"), document)
        self.assertEqual([step["step"] for step in document["steps"]], STEPS)
        return {step["step"]: step for step in document["steps"]}

    def command(self, step: dict) -> str:
        words = shlex.split(step["row"])
        self.assertEqual(words[words.index("--dir") + 1], str(self.repo))
        return words[words.index("--command") + 1]

    def pushed(self) -> str:
        return self.git("ls-remote", "origin")

    def prepare(self, step: dict) -> None:
        self.assertEqual(self.run_row(self.command(step)), 0, self.printed)
        self.git("commit", "-q", "-m", "Release version 1.1.0")

    def merge(self, branch: str, *how: str) -> None:
        """Args:
            branch: the branch of the pull request.
            how: the options of the merge that stands in for GitHub's.
        """
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", *how, branch)
        if self.git("status", "--porcelain"):
            self.git("commit", "-q", "-m", "squashed")
        self.git("push", "-q", "origin", "main")

    def merged(self) -> str:
        """Returns:
            The command of the finish row, once the prepared release is on main.
        """
        steps = self.steps()
        self.prepare(steps["prepare"])
        self.merge(steps["merge"]["from"], "--no-ff")
        return self.command(steps["finish"])

    def refused_at_the_finish(self, command: str, reason: str) -> None:
        self.assertEqual(self.run_row(command), 1)
        self.assertIn(reason, self.printed)
        self.assertNotIn("refs/tags/v1.1.0", self.pushed())
        self.assertNotIn("--finish", [word for release in self.releases() for word in release])

    def test_a_closed_main_gives_four_steps_and_never_the_row_in_one_step(self):
        for name, (protected, rules) in CLOSED.items():
            with self.subTest(name=name):
                self.github_says("main", protected, rules)
                code, document = self.asked()
                self.assertEqual((code, document["state"]), (0, "green"), document)
                self.assertNotIn("row", document)
                self.assertEqual([step["step"] for step in document["steps"]], STEPS)
                self.assertIn("kvb/repo", document["closed"])
                self.assertNotIn("release-row.sh", str(document["steps"]))

    def test_an_open_main_gives_the_row_in_one_step_also_when_it_may_not_be_deleted(self):
        for rules in ((), ("creation", "deletion", "non_fast_forward")):
            with self.subTest(rules=rules):
                self.github_says("main", False, rules)
                code, document = self.asked()
                self.assertEqual((code, document["state"]), (0, "green"), document)
                self.assertIn("release-row.sh", document["row"])
                self.assertNotIn("steps", document)

    def test_an_unreadable_main_gives_neither_and_says_so(self):
        answers = {
            "no such branch": lambda: self.github_says("other", False, ()),
            "no word on the protection": lambda: self.github_says("main", None, ()),
            "no list of rules": lambda: self.github_says("main", False, {"message": "Moved"}),
            "a rule without a type": lambda: self.github_says("main", False, (None,)),
            "no branch": lambda: self.git("checkout", "-q", "--detach"),
        }
        for name, spoil in answers.items():
            with self.subTest(name=name):
                spoil()
                code, document = self.asked()
                self.assertEqual((code, document["state"]), (1, "refused"), document)
                self.assertIn("takes the push of a release", document["reason"])
                self.assertFalse({"row", "steps"} & {*document})

    def test_a_remote_outside_github_keeps_the_row_in_one_step(self):
        self.github_says("main", True, ())
        self.git("remote", "set-url", "origin", str(self.github))
        code, document = self.asked()
        self.assertEqual((code, document["state"]), (0, "green"), document)
        self.assertIn("row", document)
        self.assertNotIn("steps", document)

    def test_a_closed_branch_pkgmgr_does_not_finish_on_is_refused(self):
        self.git("checkout", "-q", "-b", "stable/1.x")
        self.github_says("stable%2F1.x", True, ())
        code, document = self.asked()
        self.assertEqual((code, document["state"]), (1, "refused"))
        self.assertIn("only on main or master", document["reason"])

    def test_a_pkgmgr_without_the_two_steps_is_refused_for_a_closed_main_alone(self):
        self.pkgmgr_reports("2.19.0")
        code, document = self.asked()
        self.assertEqual((code, "row" in document), (0, True), document)
        self.github_says("main", True, ())
        code, document = self.asked()
        self.assertEqual((code, document["state"]), (1, "refused"))
        self.assertIn(self.pin["pkgmgr"]["two_steps"], document["reason"])

    def test_the_steps_bring_the_version_to_main_before_its_tag_however_the_pull_request_is_merged(self):
        start = self.git("rev-parse", "HEAD").strip()
        for name, how in MERGES.items():
            with self.subTest(merge=name):
                steps = self.steps()
                before = self.pushed()
                self.prepare(steps["prepare"])
                self.assertEqual(self.pushed(), before)
                self.merge(steps["merge"]["from"], *how)
                self.assertEqual(self.run_row(self.command(steps["finish"])), 0, self.printed)
                head = self.git("rev-parse", "HEAD").strip()
                self.assertIn(f"{head}\trefs/heads/main", self.pushed())
                self.assertIn(f"{head}\trefs/tags/v1.1.0^{{}}", self.pushed())
                self.assertIn("[1.1.0]", self.git("show", "HEAD:CHANGELOG.md"))
                self.git("reset", "-q", "--hard", start)
                self.git("branch", "-q", "-D", steps["merge"]["from"])
                self.git("tag", "-d", "v1.1.0")
                self.git("push", "-q", "--force", "origin", "main", ":v1.1.0")

    def test_a_finished_release_ends_with_0_again_and_is_not_tagged_twice(self):
        command = self.merged()
        self.assertEqual([self.run_row(command), self.run_row(command)], [0, 0])
        self.assertEqual(sum("--finish" in release for release in self.releases()), 1)

    def test_the_first_step_can_run_again_on_its_branch(self):
        step = self.steps()["prepare"]
        self.git("checkout", "-q", "-b", self.steps()["merge"]["from"])
        self.prepare(step)
        self.assertEqual(self.git("diff", "--name-only", "main", "HEAD").split(), ["CHANGELOG.md"])

    def test_the_first_step_runs_no_hook_of_the_repository(self):
        step, ran = self.steps()["prepare"], self.hooked()
        self.assertEqual(self.run_row(self.command(step)), 0, self.printed)
        self.assertEqual(self.git("diff", "--cached", "--name-only").split(), ["CHANGELOG.md"])
        self.assertFalse(ran.exists())

    def test_the_last_step_runs_no_hook_of_the_repository(self):
        command, ran = self.merged(), self.hooked()
        self.assertEqual(self.run_row(command), 0, self.printed)
        self.assertIn("refs/tags/v1.1.0", self.pushed())
        self.assertFalse(ran.exists())

    def test_the_first_step_refuses_a_commit_and_a_change_after_the_audit(self):
        command = self.command(self.steps()["prepare"])
        (self.repo / "app.py").write_text("print(3)\n", encoding="utf-8")
        self.assertEqual(self.run_row(command), 1)
        self.git("commit", "-q", "-am", "after the audit")
        self.assertEqual(self.run_row(command), 1)
        self.assertEqual((self.releases(), self.git("branch", "--show-current").strip()), ([], "main"))

    def test_the_finish_step_refuses_a_main_the_release_did_not_reach(self):
        self.refused_at_the_finish(self.command(self.steps()["finish"]), "still has the attested tree")

    def test_the_finish_step_refuses_a_change_after_the_merge(self):
        command = self.merged()
        (self.repo / "app.py").write_text("print(3)\n", encoding="utf-8")
        self.refused_at_the_finish(command, "has uncommitted or untracked changes")

    def test_the_finish_step_refuses_a_commit_after_the_merge(self):
        command = self.merged()
        self.commit({"app.py": "print(3)\n"}, "after the merge")
        self.refused_at_the_finish(command, "neither the attested tree")

    def test_the_finish_step_refuses_a_commit_main_took_before_the_merge(self):
        steps = self.steps()
        self.prepare(steps["prepare"])
        self.git("checkout", "-q", "main")
        self.commit({"app.py": "print(3)\n"}, "after the audit")
        self.merge(steps["merge"]["from"], "--no-ff")
        self.refused_at_the_finish(self.command(steps["finish"]), "neither the attested tree")

    def test_the_finish_step_refuses_more_than_the_version_in_the_pull_request(self):
        steps = self.steps()
        self.prepare(steps["prepare"])
        self.commit({"evil.py": "x"}, "more")
        self.merge(steps["merge"]["from"], "--no-ff")
        self.refused_at_the_finish(self.command(steps["finish"]), "changes evil.py")

    def test_the_finish_step_refuses_a_file_the_pull_request_added_and_took_back(self):
        steps = self.steps()
        self.prepare(steps["prepare"])
        self.commit({"evil.py": "x"}, "more")
        self.git("rm", "-q", "evil.py")
        self.git("commit", "-q", "-m", "less")
        self.merge(steps["merge"]["from"], "--no-ff")
        self.refused_at_the_finish(self.command(steps["finish"]), "changes evil.py")

    def test_the_finish_step_refuses_a_release_file_that_holds_more_than_pkgmgr_writes(self):
        package, spec = "pkgver={0}\npkgrel=1\n", "Version: {0}\n\n%changelog\n{1}* old\n"
        entry = "* Sun Dec 27 2026 A <a@b> - 1.1.0-1\n- Fixed:\n\n- - App: prints two\n\n"
        self.commit({"PKGBUILD": package.format("1.0.0"), "app.spec": spec.format("1.0.0", "")}, "packages")
        self.git("push", "-q", "origin", "main")
        steps = self.steps()
        self.prepare(steps["prepare"])
        written = {"PKGBUILD": package.format("1.1.0"), "app.spec": spec.format("1.1.0", entry)}
        cases = {
            "PKGBUILD": ({"PKGBUILD": package.format("1.1.0") + "%changelog\ntouch /tmp/x\n"}, 0o644), "app.spec": ({"app.spec": spec.format("1.1.0", f"{entry}%post\ntouch /tmp/x\n\n")}, 0o644),
            "json/__init__.py": ({"json/__init__.py": ""}, 0o644), "CHANGELOG.md": ({}, 0o755),
        }
        for name, (more, mode) in cases.items():
            with self.subTest(name=name):
                (self.repo / name).parent.mkdir(exist_ok=True)
                (self.repo / "CHANGELOG.md").chmod(mode)
                self.commit({**written, **more}, "more")
                self.git("checkout", "-q", "main")
                start = self.git("rev-parse", "HEAD").strip()
                self.merge(steps["merge"]["from"], "--no-ff")
                self.refused_at_the_finish(self.command(steps["finish"]), f"changes more than the version in {name}")
                self.git("reset", "-q", "--hard", start)
                self.git("push", "-q", "--force", "origin", "main")
                self.git("checkout", "-q", steps["merge"]["from"])
                self.git("reset", "-q", "--hard", "HEAD~1")
        self.commit(written, "as pkgmgr writes it")
        self.merge(steps["merge"]["from"], "--no-ff")
        self.assertEqual(self.run_row(self.command(steps["finish"])), 0, self.printed)

    def test_no_step_runs_a_remote_helper_the_repository_names(self):
        ran, steps = self.tmp / "ran", self.steps()
        self.git("config", "branch.main.remote", "planted::x")
        self.git("config", "alias.remote-planted", f"!touch {shlex.quote(str(ran))}")
        for name in ("prepare", "finish"):
            with self.subTest(step=name):
                self.assertEqual(self.run_row(self.command(steps[name])), 1)
                self.assertFalse(ran.exists())

    def test_the_finish_step_refuses_another_text_and_another_version_in_the_changelog(self):
        steps = self.steps()
        cases = {"with another message": ("prints two", "prints three"), "another version is merged": ("[1.1.0]", "[1.2.0]"), "names no version": ("## [1.1.0]", "## later")}
        self.prepare(steps["prepare"])
        written = (self.repo / "CHANGELOG.md").read_text(encoding="utf-8")
        for reason, (was, now) in cases.items():
            with self.subTest(reason=reason):
                self.commit({"CHANGELOG.md": written.replace(was, now)}, reason)
                self.git("checkout", "-q", "main")
                start = self.git("rev-parse", "HEAD").strip()
                self.merge(steps["merge"]["from"], "--no-ff")
                self.refused_at_the_finish(self.command(steps["finish"]), reason)
                self.git("reset", "-q", "--hard", start)
                self.git("push", "-q", "--force", "origin", "main")
                self.git("checkout", "-q", steps["merge"]["from"])

    def test_the_finish_step_refuses_a_release_that_went_out_meanwhile(self):
        command = self.merged()
        beside = self.git("commit-tree", "-p", TAG, "-m", "beside", f"{TAG}^{{tree}}").strip()
        self.git("tag", "-a", "-m", "other", "v1.0.5", beside)
        self.git("push", "-q", "origin", "v1.0.5")
        self.refused_at_the_finish(command, "lists v1.0.5")

    def test_the_checks_of_the_finish_step_hold_one_merged_tree(self):
        self.merged()
        cut = load(self.cut)
        with unittest.mock.patch.dict(os.environ, self.env):
            self.assertEqual(cut.verified(str(self.repo), self.attested, self.tree())["state"], "green")
            for check in (lambda: cut.verified(str(self.repo), self.attested, "a" * 40), lambda: cut.released(str(self.repo), self.attested, "minor", MESSAGE, "a" * 40)):
                with self.assertRaisesRegex(cut.Refused, "no longer the merged"):
                    check()


if __name__ == "__main__":
    unittest.main()
