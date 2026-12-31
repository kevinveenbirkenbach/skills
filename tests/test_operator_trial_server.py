"""A push, a merge or a tag is compared with what its server holds, never with the local copy of it."""

from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

import test_operator as base
from test_operator_trial import Tried

BRANCH = "feature/x"


class Served(Tried):
    _git = base.TestOperator._git
    _repo = base.TestOperator._repo

    def setUp(self):
        super().setUp()
        self.repo = self._repo("work", upstream=True)
        self.bare = self.base / "work.git"
        self.other = self.base / "other"
        self._git(self.base, "clone", "-q", "-b", "main", str(self.bare), str(self.other))

    def read(self, cwd: Path, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=cwd, env=self.env, check=True, capture_output=True, text=True).stdout.strip()

    def moves(self, branch: str) -> str:
        """Returns the commit another clone just pushed to the branch of the server."""
        (self.other / "theirs").write_text(branch, encoding="utf-8")
        self._git(self.other, "add", "theirs")
        self._git(self.other, "commit", "-qm", f"theirs on {branch}")
        self._git(self.other, "push", "-q", "origin", f"HEAD:{branch}")
        return self.read(self.other, "rev-parse", "HEAD")

    def old(self, command: str, words: str) -> None:
        self.refused(command, words, folder=self.repo)

    def fits(self, command: str) -> None:
        self.assertEqual(self.taken(command, folder=self.repo), "r")


class TestPush(Served):
    def test_a_push_row_whose_remote_branch_moved_is_refused_although_the_local_copy_still_fits(self):
        pushes = ("git push", "git push origin main", "git push origin HEAD", "git push -u origin main:main", f"git -C {self.repo} push", "true && git push --force origin main")
        there = self.moves("main")
        self.assertEqual(self.read(self.repo, "rev-list", "--count", "HEAD..@{u}"), "0")
        for command in pushes:
            with self.subTest(command=command):
                self.old(command, f"refs/heads/main moved to {there[:12]} on the server, which main does not hold")
        self.fits("git pull --rebase && git push")
        self._git(self.repo, "pull", "-q", "--rebase")
        for command in pushes:
            with self.subTest(command=command):
                self.fits(command)

    def test_a_push_whose_own_row_may_bring_in_what_the_server_holds_is_a_note(self):
        there = self.moves("main")
        (self.repo / "Makefile").write_text("sync:\n", encoding="utf-8")
        for command in ("git push || (git pull --rebase && git push)", "git push || { git pull --rebase; git push; }", "make sync && git push"):
            with self.subTest(command=command):
                done = self.add("tried", command, folder=self.repo)
                self.assertEqual((done.returncode, done.stdout), (0, "added operator/tried\n"), done.stderr)
                self.assertIn(f"refs/heads/main moved to {there[:12]} on the server", self._register()["operator/tried"]["description"])
        for command in ("git status && git push", "git push && bash -c 'true >/dev/null'", 'git commit --allow-empty -m "drop > /dev/null" && git push'):
            with self.subTest(command=command):
                self.old(command, f"refs/heads/main moved to {there[:12]}")

    def test_a_forced_push_may_drop_only_what_its_own_side_has_seen(self):
        self._git(self.repo, "push", "-q", "origin", "main")
        seen = self.read(self.repo, "rev-parse", "HEAD")
        self._git(self.repo, "commit", "-q", "--amend", "-m", "other words")
        self.old("git push", "moved to")
        forced = ("git push --force", "git push origin +main", "git push --force-with-lease", f"git push --force-with-lease=main:{seen} origin main")
        for command in forced:
            with self.subTest(command=command):
                self.fits(command)
        self._git(self.other, "pull", "-q")
        self.moves("main")
        for command in forced:
            with self.subTest(command=command):
                self.old(command, "moved to")

    def test_a_forced_push_to_a_url_is_judged_by_the_commits_this_folder_holds(self):
        self._git(self.repo, "push", "-q", "origin", "main")
        self._git(self.repo, "commit", "-q", "--amend", "-m", "other words")
        command = f"git push --force {self.bare} main:refs/heads/main"
        self.fits(command)
        self._git(self.other, "pull", "-q")
        there = self.moves("main")
        done = self.add("tried", command, folder=self.repo)
        self.assertEqual((done.returncode, done.stderr), (0, f"operator: not tried: the forced push drops {there[:12]}, which refs/heads/main holds on the server and this folder never fetched; check it by hand\n"))
        self.old(f"git push {self.bare} main:refs/heads/main", "moved to")

    def test_a_new_branch_is_fine_and_one_the_server_dropped_or_a_tag_it_holds_is_not(self):
        self._git(self.repo, "switch", "-q", "-c", BRANCH)
        self.fits(f"git push -u origin {BRANCH}")
        self._git(self.repo, "push", "-q", "-u", "origin", BRANCH)
        self._git(self.repo, "tag", "v1", "HEAD~1")
        self.fits("git push origin v1")
        self.fits("git push --delete origin main")
        self._git(self.other, "push", "-q", "origin", "--delete", BRANCH)
        self._git(self.other, "commit", "-q", "--allow-empty", "-m", "tagged")
        self._git(self.other, "tag", "v1")
        self._git(self.other, "push", "-q", "origin", "v1")
        self.old("git push", f"the server no longer holds refs/heads/{BRANCH}")
        self.old("git push origin v1", "cannot create refs/tags/v1: the server already holds it at")

    def test_the_push_of_approval_py_is_compared_with_the_head_it_expects(self):
        script = self.base / "approval.py"
        script.write_text("", encoding="utf-8")
        pin = ("--pin", f"{script}={base.operator_script.hashlib.sha256(b'').hexdigest()}")
        head = self.read(self.bare, "rev-parse", "main")
        push = f"python3 {script} push --url {self.bare} --sha {head}"
        self.refused(f"{push} --branch main --expected {'a' * 40}", f"refs/heads/main moved to {head[:12]} on the server, which --expected does not hold", *pin)
        self.refused(f"{push} --branch main --expected {head} --new", "cannot create refs/heads/main", *pin)
        self.taken(f"{push} --branch main --expected {head}", *pin)
        self.taken(f"{push} --branch {BRANCH} --expected {head} --new", *pin)


class TestMergeAndTag(Served):
    def test_a_merge_of_an_old_copy_or_into_an_old_branch_is_refused(self):
        self._git(self.other, "push", "-q", "origin", f"HEAD:{BRANCH}")
        self._git(self.repo, "fetch", "-q")
        self.fits(f"git merge --no-ff -m 'bring it in' origin/{BRANCH}")
        there = self.moves(BRANCH)
        self.old(f"git merge origin/{BRANCH}", f"refs/heads/{BRANCH} moved to {there[:12]} on the server, which origin/{BRANCH} does not hold")
        self.fits(f"git fetch && git merge origin/{BRANCH}")
        self._git(self.repo, "fetch", "-q")
        self.fits(f"git merge origin/{BRANCH}")
        self.moves("main")
        self.old(f"git merge {there}", "refs/heads/main moved to")

    def test_a_pull_request_whose_head_moved_past_the_gated_commit_is_not_merged(self):
        (self.bin / "gh").symlink_to("/bin/true")
        self._git(self.base, "config", "--global", f"url.{self.bare}.insteadOf", "https://github.com/o/r")
        there = self.read(self.other, "rev-parse", "HEAD")
        self._git(self.other, "push", "-q", "origin", "HEAD:refs/pull/7/head")
        merges = ("gh pr merge 7 --repo o/r --merge --match-head-commit", "gh pr merge https://github.com/o/r/pull/7 --merge --match-head-commit", "gh pr merge -R o/r 7 --merge --match-head-commit")
        for merge in merges:
            with self.subTest(merge=merge):
                self.fits(f"{merge} {there}")
                self.old(f"{merge} {'a' * 40}", f"refs/pull/7/head moved to {there[:12]} on the server, which --match-head-commit does not hold")
        self.assertIn("not tried: gh pr merge was not compared with GitHub", self.add("tried", "gh pr merge 7 --repo o/r --merge", folder=self.repo).stderr)

    def test_a_tag_of_an_old_branch_or_with_a_name_the_server_holds_is_refused(self):
        self.fits("git tag -a v1 -m v1")
        self._git(self.other, "tag", "v1")
        self._git(self.other, "push", "-q", "origin", "v1")
        self.old("git tag -a v1 -m v1", "cannot create refs/tags/v1")
        self.moves("main")
        self.old("git tag -a v2 -m v2", "refs/heads/main moved to")
        self.fits("git tag -a v2 -m v2 HEAD~1")


class TestUnreached(Served):
    def test_a_server_that_gives_no_answer_is_no_server_that_moved_and_the_row_says_so(self):
        self._git(self.repo, "remote", "set-url", "origin", f"file://user:se@c ret@localhost{self.base}/gone.git")
        done = self.add("tried", "git push", folder=self.repo)
        said = f"file://localhost{self.base}/gone.git gave no answer from here, so refs/heads/main was not compared with the server"
        self.assertEqual((done.returncode, done.stderr), (0, f"operator: not tried: {said}; check it by hand\n"))
        self.assertEqual(self._register()["operator/tried"]["description"], f"r [not tried: {said}]")

    def test_a_program_the_settings_of_the_repository_name_is_never_started(self):
        ssh = base.stub("skills/operator/touch-ran.sh", self.bin / "own-ssh")
        pack = base.stub("skills/operator/own-pack.sh", self.bin / "own-pack")
        self._git(self.repo, "config", "core.sshCommand", str(ssh))
        self._git(self.repo, "config", "remote.origin.uploadpack", str(pack))
        folder, far = str(self.bare), "ssh://git@localhost:1/work.git"
        self.fits("git push")
        self._git(self.repo, "remote", "set-url", "origin", far)
        self.assertIn("gave no answer from here", self.add("tried", "git push", folder=self.repo).stderr)
        ran = [Path(f"{program}.ran") for program in (pack, ssh)]
        self.assertEqual([path.exists() for path in ran], [False, False])
        for place in (folder, far):
            self._git(self.repo, "remote", "set-url", "origin", place)
            subprocess.run(["git", "ls-remote", "origin"], cwd=self.repo, env=self.env, check=False, capture_output=True)
        self.assertEqual([path.exists() for path in ran], [True, True])

    def test_a_remote_given_as_a_relative_path_is_asked_all_the_same(self):
        self._git(self.repo, "remote", "set-url", "origin", "../work.git")
        self.fits("git push")
        self.moves("main")
        self.old("git push", "refs/heads/main moved to")

    def test_a_push_nobody_can_read_says_that_it_was_not_compared(self):
        for command in ("git push --all", 'git push origin "$B"', "cd $W && git push"):
            with self.subTest(command=command):
                done = self.add("tried", command, folder=self.repo)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertIn("git push was not compared with its server", done.stderr)


if __name__ == "__main__":
    unittest.main()
