from __future__ import annotations

import os
import re
import shlex
import unittest
import unittest.mock

from release_cut.fixture import TAG, Fixture, load

MESSAGE = "Fixed:\n\n- App: prints two"
VERSIONED = {
    "pyproject.toml": '[project]\nversion = "{0}"\ndependencies = ["x==1"]\n', "flake.nix": '{{\n  version = "{0}"; src = ./.;\n}}\n', "PKGBUILD": "pkgver={0}\npkgrel={1}\ndepends=(x)\n",
    "Cargo.lock": '[[package]]\nname = "app"\nversion = "{0}"\n\n[[package]]\nname = "x"\nversion = "0.3"\n', "app.spec": "Version: {0}\nRelease: {1}%{{?dist}}\nRequires: x\n\n%changelog\n{2}",
    "src/app/__init__.py": "__version__ = '{0}'\nNAME = 'app'\n",
}
ATTESTED = {name: text.format("1.0.0", 3, "* old\n") for name, text in VERSIONED.items()}
RELEASED = {**{name: text.format("1.1.0", 1, "* new\n- App: prints two\n\n* old\n") for name, text in VERSIONED.items()}, "CHANGELOG.md": "# Changelog\n\n## [1.1.0]\n"}


class TestReleased(Fixture):
    def setUp(self):
        super().setUp()
        self.add_github()
        self.module = load(self.cut)
        self.attested, self.start_commit = self.tree(), self.git("rev-parse", "HEAD").strip()

    def by_hand(self, files: dict, tag: str, text: str) -> None:
        """Args:
            files: what the commit on top of HEAD writes.
            tag: the tag pushed for it.
            text: the tag's message, "" for a tag without one.
        """
        self.commit(files, "by hand")
        self.git("tag", *(("-a", "-m", text) if text else ()), tag)
        self.git("push", "-q", "origin", tag)

    def proof(self, bump: str, message: str) -> str:
        """Returns:
            Why released() refuses the release, "" once it is green.
        """
        with unittest.mock.patch.dict(os.environ, self.env):
            try:
                self.assertEqual(self.module.released(str(self.repo), self.attested, bump, message, None)["state"], "green")
            except self.module.Refused as refusal:
                return str(refusal)
        return ""

    def other_bump(self, command: str, bump: str) -> str:
        words = shlex.split(command)
        return shlex.join([bump if word == "minor" else word for word in words])

    def test_a_row_of_another_bump_for_the_same_tree_ends_with_1_and_names_the_version_that_is_out(self):
        command = self.row_command()
        self.assertEqual(self.run_row(command), 0)
        for bump in ("major", "patch"):
            with self.subTest(bump=bump):
                self.assertEqual(self.run_row(self.other_bump(command, bump)), 1)
                self.assertRegex(self.printed, rf"lists v1\.1\.0 on [0-9a-f]+, not the {bump} release after {re.escape(TAG)}")
        self.assertEqual(self.run_row(command), 0)
        self.assertEqual([release[0] for release in self.releases()], ["minor"])

    def test_a_commit_nobody_audited_on_the_attested_tree_ends_with_1_whatever_its_tag(self):
        command = self.row_command()
        for tag in ("v9.9.9-rc1", "v9.9.9", "v1.1.0"):
            with self.subTest(tag=tag):
                self.by_hand({"evil.py": "x"}, tag, MESSAGE)
                self.assertEqual(self.run_row(command), 1)
                self.assertIn("changes evil.py", self.printed)
                self.git("reset", "-q", "--hard", self.start_commit)
        self.assertEqual(self.releases(), [])

    def test_only_the_approved_version_and_message_on_release_files_is_this_release(self):
        cases = {
            "another version": ("CHANGELOG.md", "v9.9.9", MESSAGE, "another version is out"), "a version of another bump": ("CHANGELOG.md", "v1.0.1", MESSAGE, "another version is out"),
            "a pre-release": ("CHANGELOG.md", "v1.1.0-rc1", MESSAGE, "no annotated vX.Y.Z tag"), "no text": ("CHANGELOG.md", "v1.1.0", "", "no annotated vX.Y.Z tag"),
            "another message": ("CHANGELOG.md", "v1.1.0", "Fixed:\n\n- App: prints three", "with another message"), "another file": ("app.py", "v1.1.0", MESSAGE, "changes app.py"),
            "the release": ("CHANGELOG.md", "v1.1.0", MESSAGE, ""),
        }
        for name, (path, tag, text, reason) in cases.items():
            with self.subTest(name=name):
                self.by_hand({path: name}, tag, text)
                found = self.proof("minor", MESSAGE)
                self.assertIn(reason, found)
                self.assertEqual(bool(found), bool(reason))
                self.git("push", "-q", "origin", "--delete", tag)
                self.git("tag", "-d", tag)
                self.git("reset", "-q", "--hard", self.start_commit)

    def test_negative_control_each_check_is_what_refuses_its_case(self):
        cases = (
            ("v9.9.9", MESSAGE, "CHANGELOG.md", "follows", lambda *_: True), ("v1.1.0", "Another text", "CHANGELOG.md", "said", lambda _: []),
            ("v1.1.0", MESSAGE, "old-CHANGELOG.md", "RELEASE_FILE", re.compile(".*")), ("v1.1.0", MESSAGE, "pyproject.toml", "stamped", lambda *_: True),
        )
        for tag, text, path, check, passing in cases:
            with self.subTest(check=check):
                self.by_hand({path: check}, tag, text)
                self.assertNotEqual(self.proof("minor", MESSAGE), "")
                with unittest.mock.patch.object(self.module, check, passing):
                    self.assertEqual(self.proof("minor", MESSAGE), "")
                self.git("push", "-q", "origin", "--delete", tag)
                self.git("tag", "-d", tag)
                self.git("reset", "-q", "--hard", self.start_commit)

    def test_a_release_file_changes_its_version_alone(self):
        (self.repo / "src" / "app").mkdir(parents=True)
        self.commit(ATTESTED, "release files")
        self.attested, start = self.tree(), self.git("rev-parse", "HEAD").strip()
        more = (
            ("pyproject.toml", "x==1", "x==6"), ("pyproject.toml", "1.1.0", "9.9.9"), ("flake.nix", "./.", "./evil"), ("PKGBUILD", "(x)", "(evil)"), ("PKGBUILD", "pkgrel=1", "pkgrel=7"),
            ("Cargo.lock", '"0.3"', '"6.6"'), ("app.spec", "Requires: x", "Requires: evil"), ("src/app/__init__.py", "'app'", "evil()"), ("Cargo.toml", "", "new"), ("CHANGELOG.md", "", "any text"),
        )
        found = {}
        for name, was, now in more:
            self.by_hand({**RELEASED, name: RELEASED.get(name, "").replace(was, now, 1)}, "v1.1.0", MESSAGE)
            found[name, now] = self.proof("minor", MESSAGE)
            self.git("push", "-q", "origin", "--delete", "v1.1.0")
            self.git("tag", "-d", "v1.1.0")
            self.git("reset", "-q", "--hard", start)
        self.assertEqual(found.pop(("CHANGELOG.md", "any text")), "")
        self.assertEqual([key for key, text in found.items() if f"changes more than the version in {key[0]}" not in text], [])

    def test_the_message_counts_as_pkgmgr_and_git_write_it_into_the_tag(self):
        self.message.write_text("# Fixed\n\n- App: `print` shows *two*, see #12\n\n## Notes\n\n- none\n", encoding="utf-8")
        self.assertEqual(self.run_row(self.row_command()), 0)
        self.assertNotIn("Notes", self.git("cat-file", "tag", "v1.1.0"))

    def test_every_file_a_release_writes_counts_and_no_neighbour_of_one(self):
        written = ("pyproject.toml", "CHANGELOG.md", "flake.nix", "Cargo.toml", "Cargo.lock", "PKGBUILD", "packaging/arch/PKGBUILD", "debian/changelog", "packaging/debian/changelog", "tool.spec", "packaging/fedora/tool.spec", "src/app/__init__.py")
        others = ("src/app/main.py", "__init__.py.sh", "src/pyproject.toml", "docs/CHANGELOG.md", "flake.lock", "packaging/debian/rules", "debian/changelog.py", "scripts/tool.spec", "PKGBUILD.sh", "tool.spec\n.py", "")
        self.assertEqual([[bool(self.module.RELEASE_FILE.fullmatch(name)) for name in names] for names in (written, others)], [[True] * len(written), [False] * len(others)])

    def test_the_version_counts_from_the_newest_release_in_the_history_also_when_a_pull_request_merged_it(self):
        self.git("checkout", "-q", "-b", "release", self.start_commit)
        self.by_hand({"CHANGELOG.md": "1.1.0"}, "v1.1.0", "first")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "Merge pull request", "release")
        self.attested = self.tree()
        self.by_hand({"CHANGELOG.md": "1.2.0"}, "v1.2.0", MESSAGE)
        self.assertEqual(self.proof("minor", MESSAGE), "")
        self.assertIn("not the patch release after v1.1.0", self.proof("patch", MESSAGE))

    def test_a_first_release_may_start_from_the_version_files_but_not_with_another_bump(self):
        self.git("tag", "-d", TAG)
        self.by_hand({"CHANGELOG.md": "0.2.0"}, "v0.2.0", MESSAGE)
        self.assertEqual([bool(self.proof(bump, MESSAGE)) for bump in ("major", "minor", "patch")], [True, False, True])

    def test_a_release_whose_commit_the_checkout_lost_stops_the_row_before_a_second_one(self):
        command = self.row_command()
        self.assertEqual(self.run_row(command), 0)
        self.git("push", "-q", "--force", "origin", f"{self.start_commit}:refs/heads/main")
        self.git("reset", "-q", "--hard", self.start_commit)
        self.assertEqual(self.run_row(command), 1)
        self.assertIn("lists v1.1.0, which the history of the attested tree", self.printed)
        self.assertEqual(len(self.releases()), 1)

    def test_a_merge_with_the_attested_commit_and_a_later_commit_are_no_release(self):
        self.git("checkout", "-q", "-b", "side", self.start_commit)
        self.commit({"evil.py": "x"}, "side")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "--no-commit", "-s", "ours", "side")
        self.by_hand({"CHANGELOG.md": "1.1.0"}, "v1.1.0", MESSAGE)
        self.assertIn("nor the one commit after it", self.proof("minor", MESSAGE))
        self.git("reset", "-q", "--hard", self.start_commit)
        self.commit({"CHANGELOG.md": "one"}, "one")
        self.commit({"CHANGELOG.md": "two"}, "two")
        self.assertIn("nor the one commit after it", self.proof("minor", MESSAGE))

    def test_the_proof_asks_a_silent_remote_again_and_takes_silence_for_no_release(self):
        self.assertEqual(self.run_row(self.row_command()), 0)
        away = self.github.rename(self.tmp / "away.git")
        with unittest.mock.patch.object(self.module, "PROOF_SECONDS", 0):
            self.assertIn("does not answer", self.proof("minor", MESSAGE))
        with unittest.mock.patch.object(self.module.time, "sleep", lambda _: away.rename(self.github)):
            self.assertEqual(self.proof("minor", MESSAGE), "")


if __name__ == "__main__":
    unittest.main()
