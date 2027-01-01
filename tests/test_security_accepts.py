from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import test_security
from review_support import GIT_ENV

ACCEPTS = test_security.SECURITY.with_name("accepts.py")
LINE = "x = fetch(url)  # MARK-HIGH"
SHA1 = hashlib.sha1(LINE.encode()).hexdigest()


def git(folder: Path, *words: str) -> None:
    subprocess.run(["git", *words], cwd=folder, env={**os.environ, **GIT_ENV}, capture_output=True, check=True)


class OneRepository(unittest.TestCase):
    """A real scan with the fake scanner of test_security, over repositories that hold the same line."""

    def setUp(self) -> None:
        self.kit = test_security.TestSecurity()
        self.addCleanup(self.kit.doCleanups)
        self.kit.setUp()
        self.first = self.kit.repo
        self.listing = self.kit.base / "council" / "security-accepted.jsonl"
        git(self.first, "remote", "add", "origin", "git@example.org:owner/first.git")

    def outcome(self, folder: Path) -> tuple[bool, bool]:
        """Returns:
            Whether the scan of a change that adds LINE in folder shows the
            finding, and whether it shows it as accepted.
        """
        (folder / "app.py").write_text(f"{LINE}\n", encoding="utf-8")
        self.kit.repo = folder
        done = self.kit.scan(env=self.kit.env)
        self.assertIn(done.returncode, (0, 3), done.stderr)
        return "high app.py:1" in done.stdout, "1 accepted" in done.stdout

    def accept(self, folder: Path) -> dict:
        (folder / "app.py").write_text(f"{LINE}\n", encoding="utf-8")
        self.kit.repo = folder
        done = self.kit.accept("--rule", "FAKE-HIGH", "--path", "app.py", "--sha1", SHA1, "--reason", "fixture")
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(self.listing.read_text(encoding="utf-8").splitlines()[-1])

    def rewritten(self, **fields: str | None) -> None:
        """Args:
            fields: what the only row says now, None for a field it lacks.
        """
        row = {**json.loads(self.listing.read_text(encoding="utf-8")), **fields}
        self.listing.write_text(json.dumps({name: value for name, value in row.items() if value is not None}) + "\n", encoding="utf-8")

    def worktree(self, name: str) -> Path:
        git(self.first, "worktree", "add", "-q", "--detach", str(self.kit.base / name))
        return self.kit.base / name

    def other(self) -> Path:
        folder = self.kit.base / "other"
        git(self.kit.base, "clone", "-q", str(self.first), str(folder))
        git(folder, "remote", "set-url", "origin", "git@example.org:owner/other.git")
        return folder

    def test_a_refused_accept_leaves_no_row_and_the_right_one_names_its_repository_alone(self) -> None:
        (self.first / "app.py").write_text(f"y = 1\n{LINE}\n", encoding="utf-8")
        words = ("--rule", "FAKE-HIGH", "--path", "app.py", "--sha1", SHA1, "--reason", "fixture")
        wrong = self.kit.accept(*words, "--line", "1")
        self.assertEqual((wrong.returncode, self.listing.exists()), (2, False))
        self.assertIn("scan again and take both from its finding", wrong.stderr)
        right = self.kit.accept(*words, "--line", "2")
        self.assertEqual(right.returncode, 0, right.stderr)
        row = json.loads(self.listing.read_text(encoding="utf-8"))
        self.assertEqual((row["repository"], row["repo"]), ("example.org/owner/first", str(self.first)))

    def test_an_accept_counts_in_every_worktree_and_clone_and_in_no_other_repository(self) -> None:
        clone = self.kit.base / "clone"
        git(self.kit.base, "clone", "-q", str(self.first), str(clone))
        self.assertEqual(self.outcome(self.first), (True, False))
        self.accept(self.first)
        for folder in (self.first, self.worktree("side"), clone):
            with self.subTest(folder=folder.name):
                self.assertEqual(self.outcome(folder), (False, True))
        self.assertEqual(self.outcome(self.other()), (True, False))

    def test_an_accept_outlives_a_new_address_of_its_repository(self) -> None:
        self.accept(self.first)
        git(self.first, "remote", "set-url", "origin", "git@example.org:owner/renamed.git")
        self.assertEqual(self.outcome(self.first), (False, True))
        git(self.first, "remote", "remove", "origin")
        self.assertEqual(self.outcome(self.first), (False, True))

    def test_the_same_accept_in_two_repositories_leaves_two_rows_the_kept_copy_tells_apart(self) -> None:
        first, second = self.accept(self.first), self.accept(self.other())
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual([self.outcome(folder) for folder in (self.first, self.kit.base / "other")], [(False, True)] * 2)

    def test_a_row_that_names_only_a_worktree_counts_for_the_repository_of_that_worktree(self) -> None:
        self.accept(self.worktree("side"))
        self.rewritten(repository=None)
        self.assertEqual(self.outcome(self.first), (False, True))
        self.assertEqual(self.outcome(self.other()), (True, False))

    def test_the_report_names_the_old_path_of_an_exact_rename(self) -> None:
        self.kit.write("roles/one/x.py", f"{LINE}\n")
        git(self.first, "add", "-A")
        git(self.first, "commit", "-qm", "one")
        (self.first / "roles" / "two").mkdir()
        git(self.first, "mv", "roles/one/x.py", "roles/two/x.py")
        found = json.loads(self.kit.scan("--json", env=self.kit.env).stdout)
        self.assertEqual(([row["path"] for row in found["findings"]], found["renames"]), (["roles/two/x.py"], {"roles/two/x.py": "roles/one/x.py"}))

    def test_a_row_without_a_repository_counts_nowhere(self) -> None:
        self.accept(self.first)
        self.rewritten(repository=None, repo=None)
        self.assertEqual(self.outcome(self.first), (True, False))


class Names(unittest.TestCase):
    """What a repository is known by, and which old rows that name reaches."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        spec = importlib.util.spec_from_file_location("security_accepts_under_test", ACCEPTS)
        self.accepts = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.accepts)

    def repository(self, name: str, remote: str | None) -> Path:
        folder = self.base / name
        folder.mkdir()
        git(folder, "init", "-q")
        if remote:
            git(folder, "remote", "add", "origin", remote)
        return folder

    def test_every_way_to_write_a_remote_gives_one_address(self) -> None:
        for url in ("git@example.org:Owner/Name.git", "https://example.org/owner/name", "ssh://git@example.org:2222/owner/name.git/", "https://user@example.org/owner/name.git"):
            with self.subTest(url=url):
                self.assertEqual(self.accepts.address(url), "example.org/owner/name")
        for place in ("/srv/name.git", "file:///srv/name.git", "../name", "name"):
            with self.subTest(place=place):
                self.assertEqual(self.accepts.address(place), "")

    def test_a_folder_that_is_gone_counts_by_the_address_in_its_path_alone(self) -> None:
        own = self.accepts.names(self.repository("here", "https://example.org/owner/name.git"))
        for folder, counts in (("worktrees/example.org/owner/name/fix-a", True), ("Repositories/example.org/Owner/Name", True), ("worktrees/example.org/owner/name2/fix-a", False), ("name/fix-a", False)):
            with self.subTest(folder=folder):
                self.assertIs(self.accepts.counts({"repo": str(self.base / folder)}, own), counts)

    def test_a_remote_that_is_gone_and_a_folder_outside_of_git_name_no_repository(self) -> None:
        own = self.accepts.names(self.repository("lost", "../missing"))
        self.assertEqual(own, (str(self.base / "lost" / ".git"),))
        (self.base / "plain").mkdir()
        self.assertEqual(self.accepts.names(self.base / "plain"), ())
        self.assertFalse(self.accepts.counts({"repo": str(self.base / "plain")}, own))

    def test_a_clone_of_a_clone_is_known_by_the_remote_of_the_first(self) -> None:
        first = self.repository("first", "git@example.org:owner/name.git")
        second = self.repository("second", str(first))
        self.assertEqual(self.accepts.names(second), ("example.org/owner/name", str(first / ".git"), str(second / ".git")))


if __name__ == "__main__":
    unittest.main()
