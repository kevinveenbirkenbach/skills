"""Exercise which commits a cloud scan covers: the pull request, the order and the default branch."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import unittest
from pathlib import Path

from test_security_cloud import KEY, CloudCase


class TestCloudRange(CloudCase):
    def test_the_base_of_the_pull_request_bounds_the_range(self):
        self.git("switch", "-q", "main")
        self.commit("old.py", "a = 1  # MARK-LOW\n")
        self.git("switch", "-qc", "line")
        self.commit("line.py", f"key = '{KEY}'\n")
        self.git("switch", "-qc", "topic")
        self.pull_requests("line")
        self.commit("new.py", "b = 1  # MARK-LOW\n")
        self.git("switch", "-q", "line")
        self.commit("old.py", "a = 2\n")
        self.git("push", "-q", "origin", "line")
        self.git("switch", "-q", "topic")
        result = self.scan()
        self.assertIn("critical 0, high 0, medium 0, low 1,", self.ended(result, 3, "open"))
        self.assertRegex(result.stdout, r"1 file since [0-9a-f]{12}, base line\)")
        self.assertIn("repos/owner/name/pulls?state=open&head=owner:topic", (self.bin / "gh.txt").read_text(encoding="utf-8"))

    def test_the_widest_range_counts_whatever_moved_the_base(self):
        self.git("switch", "-qc", "line")
        self.commit("line.py", f"key = '{KEY}'\n")
        self.git("switch", "-qc", "topic")
        self.pull_requests("line")
        self.commit("new.py", "b = 1\n")
        self.ended(self.scan(), 0, "clean")
        with self.subTest("the base was reset since the last fetch"):
            remote = ("--git-dir", str(self.home / "owner" / "name.git"))
            self.git(*remote, "branch", "-qf", "line", self.git(*remote, "commit-tree", "-p", "main", "-m", "only there", "main^{tree}"))
            self.assertIn("critical 1", self.ended(self.scan(), 1, "open"))
            self.git("push", "-qf", "origin", "line")
        with self.subTest("a second pull request goes to another base"):
            (self.bin / "pulls-owner-name").write_text("x\nline\nx\nmain\n", encoding="utf-8")
            result = self.scan()
            self.assertIn("critical 1", self.ended(result, 1, "open"))
            self.assertIn("base line and main", result.stdout)
        with self.subTest("the branch brings back what one of two bases removed"):
            self.commit("line.py", "x = 1\n")
            self.git("push", "-q", "origin", "topic:main")
            self.commit("line.py", f"key = '{KEY}'\n")
            self.assertIn("critical 1", self.ended(self.scan(), 1, "open"))
        with self.subTest("the pull request goes to the repository this one was forked from"):
            (self.bin / "homes").write_text("owner/name\nup/name\n", encoding="utf-8")
            self.assertIn("base line and main, pull requests to the repository it was forked from unknown)", self.scan().stdout)
            (self.bin / "pulls-owner-name").write_text("", encoding="utf-8")
            planted = f"main\u3000--upload-pack=touch${{IFS}}{self.home}/planted;false"
            self.git(*remote, "branch", planted, "main")
            for where, base, code in ((remote[1], "main", 1), (remote[1], planted, 4), (remote[1], "main\u3000", 4), (planted[5:], "main", 4)):
                (self.bin / "pulls-up-name").write_text(f"{where}\n{base}\n", encoding="utf-8")
                self.ended(self.scan(), code, "open")
            self.assertFalse((self.home / "planted").exists())

    def test_without_a_known_base_the_result_is_open(self):
        self.commit("app.py", f"key = '{KEY}'\n")
        for name, reason in (("", "without an origin"), ("work", "without an origin"), ("elsewhere", "the base branch is missing here")):
            with self.subTest(name=name):
                self.assertIn(reason, self.ended(self.scan(CLAUDE_CODE_BASE_REF=name), 4, "open"))
        self.pull_requests()
        self.assertEqual(self.ended(self.scan(), 4, "open"), "no number: no open pull request names a base")
        for pulls, reason in (("x\ngone\n", "the base branch cannot be fetched"), ("x\n", "the scan itself broke")):
            (self.bin / "pulls-owner-name").write_text(pulls, encoding="utf-8")
            self.assertEqual(self.ended(self.scan(), 4, "open"), f"no number: {reason}")
        self.program("gh", "#!/bin/sh\necho 'not you' >&2\nexit 1\n")
        self.assertEqual((self.ended(self.scan(), 4, "open"), self.private()[1]["stuck"]["detail"]), ("no number: GitHub did not say which pull request this branch has", "not you"))

    def ordered(self, name: str, *records: tuple[str | None, str], **changed: str) -> None:
        """Args:
            records: (the kind of origin, None for what the agent or a
                program said, the words before the order) per message.
            changed: what differs from an order for this repository.
        """
        line = json.dumps({"topic": "a", "owner": "Lane 1", "repository": "Owner/name", "branch": "work", "skills": "c" * 40, "number": "d" * 32, **changed})
        rows = [{"type": "user" if kind else "assistant", **({"origin": {"kind": kind}} if kind else {}), "message": {"content": f"{words}\n{line}\n"}} for kind, words in records]
        rows.append({"type": "user", "origin": {"kind": "human"}, "message": {"content": [{"type": "text", "text": "the base {"}, {"type": "image"}]}})
        file = self.home / ".claude" / "projects" / "-home" / f"{name}.jsonl"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("".join(f"{json.dumps(row)}\n" for row in rows) + "{ base \"human\"\n", encoding="utf-8")

    def test_the_base_of_an_order_bounds_the_range_without_a_pull_request(self):
        first = self.git("rev-parse", "HEAD")
        self.commit("line.py", f"key = '{KEY}'\n")
        base = self.git("rev-parse", "HEAD")
        self.pull_requests()
        self.commit("new.py", "b = 1  # MARK-LOW\n")
        self.ordered("s1", ("human", "Task: hand in a package."), base=base)
        result = self.scan()
        self.assertIn("critical 0, high 0, medium 0, low 1,", self.ended(result, 3, "open"))
        self.assertIn(f"1 file since {base[:12]}, base of the order of this session and work)", result.stdout)
        self.assertNotIn("d" * 32, result.stdout)
        self.assertFalse((self.bin / "gh.txt").exists())
        with self.subTest("an older base of a second order"):
            self.ordered("s2", ("human", "One more task."), base=first)
            self.assertIn("critical 1", self.ended(self.scan(), 1, "open"))
        with self.subTest("a base the branch never held"):
            (self.home / ".claude" / "projects" / "-home" / "s2.jsonl").unlink()
            self.git("switch", "-qc", "aside", first)
            self.git("cherry-pick", base)
            self.git("commit", "-q", "--amend", "-m", "the same again")
            self.assertIn("critical 1", self.ended(self.scan(), 1, "open"))

    def test_a_base_of_an_order_only_widens_the_range_so_one_after_the_work_hides_nothing(self):
        self.commit("line.py", f"key = '{KEY}'\n")
        self.pull_requests()
        origin = str(self.home / "owner" / "name.git")
        self.git("--git-dir", origin, "symbolic-ref", "HEAD", "refs/heads/main")
        self.ordered("s1", ("human", ""), base=self.git("rev-parse", "HEAD"))
        result = self.scan()
        self.assertIn("critical 1", self.ended(result, 1, "open"))
        self.assertIn("base of the order of this session and main)", result.stdout)
        with self.subTest("an origin without a default branch"):
            self.git("--git-dir", origin, "symbolic-ref", "HEAD", "refs/heads/gone")
            self.assertEqual(self.ended(self.scan(), 4, "open"), "no number: origin names no default branch")

    def test_no_words_of_the_agent_name_a_base(self):
        self.commit("line.py", f"key = '{KEY}'\n")
        self.pull_requests("main")
        head = self.git("rev-parse", "HEAD")
        for name, record, changed in (("its own words", (None, "The order:"), {}), ("a tool or an agent", ("peer", ""), {}), ("another repository", ("human", ""), {"repository": "owner/other"}), ("no commit", ("human", ""), {"base": "work"})):
            with self.subTest(name):
                self.ordered("s1", record, **{"base": head, **changed})
                result = self.scan(CLAUDE_CODE_BASE_REF="work")
                self.assertIn("critical 1", self.ended(result, 1, "open"))
                self.assertIn("base main)", result.stdout)

    def test_a_base_of_an_order_nobody_can_fetch_leaves_the_result_open(self):
        self.pull_requests("main")
        self.ordered("s1", ("human", ""), base="e" * 40)
        self.assertEqual(self.ended(self.scan(), 4, "open"), "no number: the base of the order cannot be fetched")

    def test_the_command_for_a_missing_history_brings_it(self):
        self.commit("app.py", f"key = '{KEY}'\n")
        self.pull_requests("main")
        parent = str(self.home / "owner" / "name.git")
        self.git("remote", "set-url", "origin", str(self.home / "fork" / "owner" / "name.git"))
        for name, text in (("homes", "owner/name\nup/name\n"), ("pulls-owner-name", ""), ("pulls-up-name", f"{parent}\nmain\n")):
            (self.bin / name).write_text(text, encoding="utf-8")
        self.git("fetch", "-q", "--depth", "1", parent, "work")
        result = self.scan()
        self.assertEqual(self.ended(result, 4, "open"), "no number: the history back to the base branch is missing here")
        self.git(*shlex.split(result.stdout.partition("what helps: git ")[2].splitlines()[0]))
        self.assertIn("critical 1", self.ended(self.scan(), 1, "open"))

    def test_a_commit_is_scanned_where_the_disk_hides_what_it_holds(self):
        self.commit("deploy/app.py", f"key = '{KEY}'\n")
        self.commit("docs/a.py", "x = 1\n")
        (self.repo / ".git" / "info" / "exclude").write_text("app.py\n", encoding="utf-8")
        fixes = {
            "a file git was told to forget": lambda: self.git("rm", "-q", "--cached", "deploy/app.py"),
            "a fix nobody committed": lambda: self.git("reset", "-q") + str(self.write("deploy/app.py", "x = 1\n")),
            "a fix only staged": lambda: self.git("add", "deploy/app.py"),
            "a fix git was told to overlook": lambda: self.git("reset", "-q") + self.git("update-index", "--assume-unchanged", "deploy/app.py"),
            "a deletion nobody committed": lambda: (self.repo / "deploy" / "app.py").unlink(),
        }
        for name, fix in fixes.items():
            with self.subTest(name):
                fix()
                result = self.scan()
                self.assertEqual(("critical 1," in self.ended(result, 1, "open"), "commit the fix" in result.stdout), (True, True))
        self.git("update-index", "--no-assume-unchanged", "deploy/app.py")
        self.git("checkout", "-q", "deploy/app.py")
        self.git("sparse-checkout", "set", "docs")
        self.assertIn("critical 1,", self.ended(self.scan(), 1, "open"))

    def test_what_is_only_staged_is_scanned(self):
        self.write("app.py", f"key = '{KEY}'\n")
        self.git("add", "app.py")
        self.write("app.py", "print(1)\n")
        result = self.scan()
        self.assertEqual(("critical 1," in self.ended(result, 1, "open"), "git add the fix" in result.stdout, "commit the fix" in result.stdout), (True, True, False))

    def test_a_finding_in_both_versions_counts_once(self):
        gap, low = "\n" * 9, "a = 1  # MARK-LOW\n"
        self.commit("app.py", f"{gap}{low}{gap}{low}{gap}b = 1\n{gap}c = 1  # MARK-FILE\n")
        for text, count, told in ((f"{low}{gap}{low}{gap}b = 2\n{gap}c = 1  # MARK-FILE\n", 3, False), (f"{low}{gap}c = 1  # MARK-FILE\n", 3, True), (f"{low}b = 1\n", 4, True)):
            with self.subTest(text=text):
                self.write("app.py", gap + text)
                result = self.scan()
                self.assertIn(f"low {count},", self.ended(result, 3, "open"))
                self.assertEqual("commit the fix" in result.stdout, told)
        self.assertIn("different findings there", self.judge("sample", "FAKE-LOW-3", "app.py", 10).stderr)

    def test_what_is_no_file_of_this_change_is_not_covered(self):
        sub = self.home / "sub"
        self.git("clone", "-q", ".", str(sub))
        self.git("switch", "-q", "main")
        self.commit(".gitmodules", '[submodule "sub"]\n\tpath = sub\n\turl = ../sub\n\tignore = all\n')
        self.git("switch", "-qC", "work")
        self.git("clone", "-q", str(sub), "sub")
        self.git("add", "-f", "sub")
        self.git("commit", "-qm", "sub")
        self.assertIn("1 file not covered", self.ended(self.scan(), 4, "open"))
        for name, text in ((b"/a\xff.py", f"key = '{KEY}'\n"), ("/a\N{REPLACEMENT CHARACTER}.py".encode(), "x = 1\n")):
            Path(os.fsdecode(os.fsencode(self.repo) + name)).write_text(text, encoding="utf-8")
            self.assertIn("2 files not covered", self.ended(self.scan(), 4, "open"))

    def test_a_commit_cannot_write_outside_the_scan(self):
        def stored(kind: str, data: bytes) -> str:
            return subprocess.check_output(["git", "hash-object", "-t", kind, "-w", "--stdin", "--literally"], cwd=self.repo, env=self.env, input=data).decode().strip()

        target, blob = self.home / "mine.py", bytes.fromhex(stored("blob", b"planted\n"))
        names = ("../" * 9 + str(target)[1:], str(target), "n" * 300 + ".py")
        tree = stored("tree", b"".join(b"100644 " + name.encode() + b"\0" + blob for name in names))
        self.git("update-ref", "refs/heads/work", self.git("commit-tree", "-p", "HEAD", "-m", "x", tree))
        self.assertIn("files not covered", self.ended(self.scan(), 4, "open"))
        self.assertFalse(target.exists())

    def test_files_that_change_during_the_scan_leave_it_open(self):
        self.write("app.py", "x = 2\n")
        self.assertEqual(self.ended(self.scan(does={"edit": str(self.repo / "app.py")}), 4, "open"), "no number: your files changed while the scan ran")


if __name__ == "__main__":
    unittest.main()
