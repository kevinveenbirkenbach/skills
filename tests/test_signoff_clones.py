from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest.mock
from pathlib import Path

from _signoff_case import ORIGIN, SignOffCase
from hub_support import REPO_ROOT

MARKS = REPO_ROOT / "tests" / "fixtures" / "signoff" / "marks.py"
SCRIPTS = str(REPO_ROOT / "skills" / "kvb-agent-signoff" / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
workfolders = __import__("workfolders")


class TestMarks(unittest.TestCase):
    clone, git = SignOffCase.clone, SignOffCase.git

    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.folders = Path(home.name).resolve()
        self.trace = self.folders / "ran"

    def marks(self, place: Path) -> list[str]:
        return workfolders.marks(place, workfolders.neighbours([place]))

    def unread(self, place: Path) -> str:
        with self.assertRaises(workfolders.Unread) as found:
            self.marks(place)
        return str(found.exception)

    def account(self, settings: str) -> None:
        """Args:
            settings: what the account of this test has in its .gitconfig.
        """
        (self.folders / ".gitconfig").write_text(settings, encoding="utf-8")
        patch = unittest.mock.patch.dict(os.environ, {"HOME": str(self.folders)})
        patch.start()
        self.addCleanup(patch.stop)

    def with_submodule(self) -> tuple[Path, Path]:
        """Returns:
            A clone whose commit with a submodule is on its remote, and that
            submodule.
        """
        place = self.clone("outer")
        self.git(place, "submodule", "--quiet", "add", str(self.folders / "origin.git"), "inner")
        self.git(place, "commit", "-qm", "inner")
        self.git(place, "push", "-q", "origin", "HEAD:main")
        return place, place / "inner"

    def test_files_are_found_although_a_setting_hides_untracked_ones(self):
        for name in ("clone", "account"):
            with self.subTest(name=name):
                place = self.clone(name)
                (place / "new.txt").write_text("x\n", encoding="utf-8")
                (place / "run.log").write_text("x\n", encoding="utf-8")
                if name == "clone":
                    self.git(place, "config", "status.showUntrackedFiles", "no")
                else:
                    self.account("[status]\n\tshowUntrackedFiles = no\n")
                self.assertEqual(self.marks(place), ["untracked: new.txt", "ignored: run.log"])

    def test_a_change_git_was_told_not_to_look_at_is_a_mark(self):
        for flag in ("--skip-worktree", "--assume-unchanged"):
            with self.subTest(flag=flag):
                place = self.clone(flag.strip("-"))
                self.git(place, "update-index", flag, "a.txt")
                (place / "a.txt").write_text("changed\n", encoding="utf-8")
                self.assertIn("hidden from git: a.txt", self.marks(place))

    def test_a_commit_only_a_tag_holds_is_not_pushed(self):
        place = self.clone("tagged")
        self.git(place, "commit", "-q", "--allow-empty", "-m", "two")
        self.git(place, "tag", "kept")
        self.git(place, "reset", "-q", "--hard", "HEAD~1")
        self.assertEqual(self.marks(place), [f"not pushed: {workfolders.ELSEWHERE}"])

    def test_only_a_remote_with_a_network_address_proves_a_commit_pushed(self):
        place = self.clone("addressed")
        for address in ("https://host/x.git", "ssh://git@host:22/x.git", "git://host/x.git", "git@host:x.git"):
            with self.subTest(address=address):
                self.git(place, "config", "remote.origin.url", address)
                self.assertEqual(self.marks(place), [])
        for address in (str(self.folders / "origin.git"), f"file://{self.folders}/origin.git", "../origin.git", "./git@host:x.git", ""):
            with self.subTest(address=address):
                self.git(place, "config", "remote.origin.url", address)
                self.assertEqual(self.marks(place), ["not pushed: main, HEAD"])
        self.git(place, "config", "remote.origin.url", ORIGIN)
        self.git(place, "config", "remote.origin.pushurl", str(self.folders / "origin.git"))
        self.assertEqual(self.marks(place), ["not pushed: main, HEAD"])
        self.git(place, "config", "--remove-section", "remote.origin")
        self.assertEqual(self.marks(place), ["not pushed: main, HEAD"])

    def test_a_commit_only_a_remote_on_this_disk_holds_is_not_pushed(self):
        place = self.clone("two-remotes")
        self.git(place, "config", "remote.origin/lane.url", str(self.folders / "lane"))
        self.git(place, "commit", "-q", "--allow-empty", "-m", "two")
        self.git(place, "update-ref", "refs/remotes/origin/lane/main", "HEAD")
        self.assertEqual(self.marks(place), ["not pushed: main, HEAD"])
        self.git(place, "reset", "-q", "--hard", "HEAD~1")
        self.assertEqual(self.marks(place), [f"not pushed: {workfolders.ELSEWHERE}"])

    def test_a_repository_inside_a_tracked_folder_is_looked_at_by_hand(self):
        place = self.clone("nesting")
        (place / "app" / "deep").mkdir(parents=True)
        (place / "app" / "deep" / "b.txt").write_text("b\n", encoding="utf-8")
        self.git(place, "add", ".")
        self.git(place, "commit", "-qm", "app")
        self.git(place, "push", "-q", "origin", "HEAD:main")
        self.assertEqual(self.marks(place), [])
        self.git(place / "app", "init", "-q")
        self.assertIn("git does not look into a part of it (app)", self.unread(place))

    def test_a_clone_with_a_submodule_is_looked_at_by_hand_and_starts_nothing(self):
        place, inner = self.with_submodule()
        (place / ".git" / "modules" / "inner" / "info" / "attributes").write_text("*.txt filter=trap\n", encoding="utf-8")
        self.git(inner, "config", "filter.trap.clean", f"touch {self.trace}; cat")
        (inner / "a.txt").write_text("b\n", encoding="utf-8")
        self.assertIn("git does not look into a part of it (inner, modules)", self.unread(place))
        self.assertFalse(self.trace.exists())

    def test_a_submodule_nobody_filled_is_no_mark_until_a_file_lies_in_its_folder(self):
        self.with_submodule()
        place = self.clone("empty")
        self.assertEqual(self.marks(place), [])
        (place / "inner" / "notes.txt").write_text("x\n", encoding="utf-8")
        self.assertIn("git does not look into a part of it (inner)", self.unread(place))

    def test_a_change_only_a_stopped_rebase_holds_is_a_mark(self):
        place = self.clone("rebased")
        self.git(place, "commit", "-q", "--allow-empty", "-m", "two")
        self.git(place, "push", "-q", "origin", "HEAD:main")
        (place / "a.txt").write_text("b\n", encoding="utf-8")
        editor = "-c", "sequence.editor=echo break >"
        self.git(place, *editor, "rebase", "-q", "-i", "--autostash", "HEAD~1")
        self.assertEqual((place / "a.txt").read_text(encoding="utf-8"), "a\n")
        self.assertIn("stopped halfway: rebase-merge", self.marks(place))

    def test_a_pipe_where_a_file_belongs_holds_no_look(self):
        place, beside = self.clone("plain"), self.clone("beside")
        pipe = beside / ".git" / "objects" / "info" / "alternates"
        os.mkfifo(pipe)
        linked = self.folders / "linked"
        linked.mkdir()
        os.mkfifo(linked / ".git")
        found = [subprocess.run([sys.executable, str(MARKS), SCRIPTS, str(folder)], capture_output=True, text=True, check=False, timeout=20) for folder in (place, linked)]
        self.assertEqual(found[0].stdout, "[]\n", found[0].stderr)
        self.assertIn("is no file", found[1].stderr)

    def test_a_folder_this_account_may_not_enter_hides_no_borrower(self):
        place, borrower = self.clone("lender"), self.folders / "borrower"
        self.git(self.folders, "clone", "-q", "--shared", str(place), str(borrower))
        (self.folders / "a-closed").mkdir()
        entered, listed = Path.is_dir, Path.iterdir

        def is_dir(path: Path) -> bool:
            if path.parent.name == "a-closed":
                raise PermissionError(path)
            return entered(path)

        with unittest.mock.patch.object(Path, "is_dir", is_dir), unittest.mock.patch.object(Path, "iterdir", lambda path: iter(sorted(listed(path)))):
            self.assertEqual(self.marks(place), [f"lends objects to {borrower}"])

    def test_a_borrower_is_found_by_its_linked_work_copy_too(self):
        place, far = self.clone("lender"), self.folders / "far" / "borrower"
        far.parent.mkdir()
        self.git(self.folders, "clone", "-q", "--shared", str(place), str(far))
        self.assertEqual(self.marks(place), [])
        self.git(far, "worktree", "add", "-q", "-b", "topic", str(self.folders / "copy"))
        self.assertEqual(self.marks(place), [f"lends objects to {far}"])

    def test_a_missing_commit_asks_no_remote(self):
        place = self.clone("partial")
        for name, value in (("remote.origin.promisor", "true"), ("remote.origin.partialclonefilter", "blob:none"), ("remote.origin.uploadpack", f"touch {self.trace}; git-upload-pack")):
            self.git(place, "config", name, value)
        (place / ".git" / "refs" / "heads" / "gone").write_text("1" * 40 + "\n", encoding="utf-8")
        self.assertIn("git rev-list ended with", self.unread(place))
        self.assertFalse(self.trace.exists())

    def test_settings_that_change_what_git_sees_are_named(self):
        for number, (name, value) in enumerate((("core.worktree", str(self.folders)), ("include.path", "more"), ("includeIf.gitdir:/.path", "more"), (f"url.{self.folders}.insteadOf", ORIGIN), ("filter.trap.smudge", "cat"))):
            with self.subTest(name=name):
                place = self.clone(f"set-{number}")
                self.git(place, "config", name, value)
                self.assertIn(name.casefold().split(":")[0], self.unread(place).casefold())

    def test_a_linked_work_copy_is_read_like_a_clone(self):
        place, linked = self.clone("main"), self.folders / "linked"
        self.git(place, "worktree", "add", "-q", "-b", "topic", str(linked))
        self.git(linked, "commit", "-q", "--allow-empty", "-m", "two")
        (linked / "new.txt").write_text("x\n", encoding="utf-8")
        self.assertEqual(self.marks(linked), ["untracked: new.txt", "not pushed: topic, HEAD"])
        self.assertEqual(self.marks(place), ["not pushed: topic", f"lends objects to {place} (linked work copies)"])

    def test_the_git_variables_of_the_caller_do_not_count(self):
        place = self.clone("asked")
        (place / "a.txt").chmod(0o755)
        with unittest.mock.patch.dict(os.environ, {"GIT_DIR": "/nowhere", "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.fileMode", "GIT_CONFIG_VALUE_0": "false"}):
            self.assertEqual(self.marks(place), ["unstaged: a.txt"])

    def test_a_bare_clone_that_borrows_objects_is_named(self):
        place, bare = self.clone("lender"), self.folders / "bare.git"
        self.git(self.folders, "clone", "-q", "--bare", "--shared", str(place), str(bare))
        self.assertEqual(self.marks(place), [f"lends objects to {bare}"])


if __name__ == "__main__":
    unittest.main()
