"""A pinned row commits, removes and starts what it names."""

from __future__ import annotations

import contextlib
import io
import os
import shlex
import subprocess
import unittest
import unittest.mock
from pathlib import Path

from test_operator_pins import PINS, RUN_SECONDS, Pinned, load, sha

HELD, OTHER = "NAME = 'held'\n", "NAME = 'other'\n"


class InRepository(Pinned):
    def setUp(self):
        super().setUp()
        self.repo = self.base / "repo"
        self.env = {**self.env, "GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": "a@example.org", "GIT_COMMITTER_NAME": "a", "GIT_COMMITTER_EMAIL": "a@example.org"}
        self.git("init", "-q", str(self.repo))
        self.file = self.repo / "part" / "a.py"
        self.file.parent.mkdir()
        self.file.write_text("NAME = 'first'\n", encoding="utf-8")
        self.git("-C", str(self.repo), "add", ".")
        self.git("-C", str(self.repo), "commit", "-qm", "first")

    def git(self, *words: str) -> str:
        return subprocess.run(["git", *words], capture_output=True, text=True, check=True, env=self.env, timeout=RUN_SECONDS).stdout

    def last(self) -> list[str]:
        return self.git("-C", str(self.repo), "show", "--format=%s", "HEAD:part/a.py").splitlines() if self.tracked() else []

    def tracked(self) -> list[str]:
        return self.git("-C", str(self.repo), "ls-tree", "-r", "--name-only", "HEAD").split()

    def stored(self, command: str, *files: Path) -> subprocess.CompletedProcess:
        """Returns:
            The run of the command add stored for the row, in a shell as the runner starts it.
        """
        added = self.add(command, *(f"{file}={sha(file)}" for file in files))
        self.assertEqual(added.returncode, 0, added.stderr)
        return subprocess.run(["sh", "-c", self.shown()["command"]], cwd=self.base, env=self.env, capture_output=True, text=True, check=False, timeout=RUN_SECONDS)


class TestCommit(InRepository):
    def test_a_pinned_file_named_behind_git_commit_is_committed(self):
        for number, words in enumerate((["-m", "one"], ["-qm", "two", "--"], ["-m", "three", "-s"], ["--message=four"], ["-mfive"], ["-m", "six", "--no-gpg-sign"], ["-m", "seven", "--author=a <b@example.org>"])):
            with self.subTest(words=words):
                self.file.write_text(f"NAME = {number}\n", encoding="utf-8")
                done = self.pins_run(["--pin", str(self.file), sha(self.file)], ["git", "-C", str(self.repo), "commit", *words, str(self.file)])
                self.assertEqual((done.returncode, self.last()), (0, [f"NAME = {number}"]), done.stderr)

    def test_an_option_that_takes_no_word_or_holds_its_own_leaves_the_file_behind_it(self):
        staged, file = load(PINS).staged, str(self.file)
        for option in ("-S", "-SKEY", "-aqmx", "-uno", "--gpg-sign", "--gpg-sign=KEY", "--date=now", "--untracked-files", "--no-status"):
            with self.subTest(option=option):
                self.assertIn(file, staged(["git", "commit", option, file]))

    def test_the_stored_row_commits_the_file_itself_after_its_check(self):
        self.file.write_text(HELD, encoding="utf-8")
        done = self.stored(shlex.join(["git", "-C", str(self.repo), "commit", "-m", "held", str(self.file)]), self.file)
        self.assertEqual((done.returncode, self.last()), (0, HELD.splitlines()), done.stderr)

    def test_a_changed_file_is_not_committed(self):
        self.file.write_text(HELD, encoding="utf-8")
        digest = sha(self.file)
        self.file.write_text(OTHER, encoding="utf-8")
        done = self.pins_run(["--pin", str(self.file), digest], ["git", "-C", str(self.repo), "commit", "-m", "x", str(self.file)])
        self.assertEqual((done.returncode, self.last()), (126, ["NAME = 'first'"]), done.stderr)

    def test_a_file_committed_with_other_bytes_and_put_back_is_named(self):
        pins, real = load(PINS), subprocess.run
        self.file.write_text(HELD, encoding="utf-8")
        words = ["git", "-C", str(self.repo), "commit", "-qm", "x", str(self.file)]

        def git(argv, **given):
            if argv != words:
                return real(argv, **given)
            self.file.write_text(OTHER, encoding="utf-8")
            done = real(argv, **given)
            self.file.write_text(HELD, encoding="utf-8")
            return done

        said = io.StringIO()
        with unittest.mock.patch.dict(os.environ, self.env), contextlib.redirect_stderr(said), unittest.mock.patch.object(pins.subprocess, "run", git):
            self.assertEqual(pins.run([(str(self.file), sha(self.file))], words), 126)
        self.assertIn(f"{self.file} was staged with other bytes than its pin since git started; run `git status` and read `git show`", said.getvalue())

    def test_the_message_git_reads_from_a_pinned_file_is_still_the_checked_copy(self):
        message = self.base / "message.txt"
        message.write_text("from a file\n", encoding="utf-8")
        self.file.write_text(HELD, encoding="utf-8")
        words = ["git", "-C", str(self.repo), "commit", "-F", str(message), str(self.file)]
        staged = load(PINS).staged
        self.assertEqual(staged(words) & {str(message), str(self.file)}, {str(self.file)})
        for option in ("--file", "-qF", "--template", "--pathspec-from-file"):
            with self.subTest(option=option):
                self.assertNotIn(str(message), staged(["git", "commit", option, str(message), "-m", "x"]))
        done = self.pins_run([word for file in (message, self.file) for word in ("--pin", str(file), sha(file))], words)
        self.assertEqual((done.returncode, self.git("-C", str(self.repo), "log", "-1", "--format=%s")), (0, "from a file\n"), done.stderr)


class TestRemove(InRepository):
    def test_the_stored_row_removes_the_file_itself_even_the_last_of_its_folder(self):
        done = self.stored(shlex.join(["git", "-C", str(self.repo), "rm", str(self.file)]), self.file)
        self.assertEqual((done.returncode, self.file.exists()), (0, False), done.stderr)
        self.assertEqual(self.git("-C", str(self.repo), "status", "--porcelain"), "D  part/a.py\n")

    def test_a_changed_file_is_not_removed(self):
        digest = sha(self.file)
        self.file.write_text(OTHER, encoding="utf-8")
        done = self.pins_run(["--pin", str(self.file), digest], ["git", "-C", str(self.repo), "rm", "-f", str(self.file)])
        self.assertEqual((done.returncode, self.file.read_text(encoding="utf-8")), (126, OTHER), done.stderr)

    def test_a_file_that_stays_and_changed_meanwhile_is_named(self):
        pins, real = load(PINS), subprocess.run
        words = ["git", "-C", str(self.repo), "rm", "--cached", str(self.file)]

        def git(argv, **given):
            done = real(argv, **given)
            self.file.write_text(OTHER, encoding="utf-8")
            return done

        said = io.StringIO()
        with unittest.mock.patch.dict(os.environ, self.env), contextlib.redirect_stderr(said), unittest.mock.patch.object(pins.subprocess, "run", git):
            self.assertEqual(pins.run([(str(self.file), sha(self.file))], words), 126)
        self.assertIn("since git started; run `git status` and look at the file", said.getvalue())


class TestVariable(InRepository):
    def test_the_stored_row_gives_its_variables_to_the_checked_copy(self):
        step, seen = self.base / "step.py", self.base / "seen.txt"
        step.write_text("import os, pathlib, sys\npathlib.Path(sys.argv[1]).write_text(f\"{os.environ['NAME']}|{os.environ['MORE']}\")\n", encoding="utf-8")
        done = self.stored(f"NAME=value MORE='a b' {shlex.join(['python3', str(step), str(seen)])}", step)
        self.assertEqual((done.returncode, seen.read_text(encoding="utf-8")), (0, "value|a b"), done.stderr)
        seen.unlink()
        digest = sha(step)
        step.write_text("raise SystemExit(0)\n", encoding="utf-8")
        changed = self.pins_run(["--pin", str(step), digest], ["NAME=value", "python3", str(step), str(seen)])
        self.assertEqual((changed.returncode, seen.exists()), (126, False), changed.stderr)


if __name__ == "__main__":
    unittest.main()
