"""Closing words in wrapped markdown, unclear log lines, an install without a place for the index."""

from __future__ import annotations

import unittest

from cloud_skills import test_github as github


class TestBodyBlocks(github.CloudCase):
    render = github.TestBody.render

    def test_a_value_whose_name_has_a_hyphen_is_given_too(self):
        self.assertEqual(self.render(f"{github.SCORE} --branch-match 'origin/x:a.py'").returncode, 0)
        self.assertIn("| branch-match | origin/x:a.py |", self.out.read_text(encoding="utf-8"))

    def test_code_marks_pair_within_their_block_only(self):
        for text, stray in (
            ("runs `make\ntest` fixes #13 `now`", "#13"), ("- a ` b\n- fixes #13 ` c", "#13"), ("a ` b\n\nfixes #13 ` c", "#13"), ("- target `foo'\n- runs `make\ntest` fixes #13 `now`", "#13"), ("```\na\n```\nfixes #13", "#13"),
            ("`git push\n<branch>` fixes #13 and `make`", "#13"), ("a `foo' b\n> fixes #13, see `bar'", "#13"), ("# a `foo\nfixes #13, see `bar", "#13"), ("`a\r\n\r\nfixes #13 `", "#13"), ("`v\n2024. b` fixes #13 `c`", "#13"),
            ("- target `foo'\n- the words `fixes #1` stand", ""), ("fixes `the` #1", ""), ("runs `make\ntest` and `fixes #13`", ""),
        ):
            with self.subTest(text=text):
                done = self.render(github.SCORE, "--what", "No rule for target `foo'", "--open", text)
                self.assertEqual((done.returncode, self.out.exists()), (2, False) if stray else (0, True), done.stderr)
                self.assertIn(f"also close {stray};" if stray else "", done.stderr)
                self.out.unlink(missing_ok=True)


class TestRepairsUnclearLines(github.CloudCase):
    repairs = github.TestHotfix.repairs

    def test_a_name_many_files_share_is_said_and_an_odd_quote_or_a_line_break_hides_nothing(self):
        self.commit(self.seed, {f"{name}/test_utils.py": "A = 1\n" for name in "abcd"}, "test: utils")
        self.git(self.seed, "push", "-q", "origin", "main")
        self.git(self.repo, "fetch", "-q", "--unshallow", "origin")
        self.git(self.repo, "reset", "-q", "--hard", "origin/main")
        self.commit(self.seed, {"d/test_utils.py": "A = 2\n"}, "fix: a\n\nThe upload limit is nine.")
        self.git(self.seed, "push", "-q", "origin", "main")
        for args, code, said in (
            (("--line", "ERROR test_utils.py:3: 'maxxsize(kb)'"), 2, "more than 3 files are called test_utils.py"),
            (("--line", "ERROR test_utils.py:3: boom", "--term", "test_utils"), 0, "file d/test_utils.py"),
            (("--line", "ERROR test_utils.py:3: boom", "--term", "a/test_utils.py"), 3, "0 of 1 newer commits"),
            (("--line", "FAILED a/test_utils.py::test_x - assert 1"), 3, "0 of 1 newer commits"),
            (("--line", "E  'foo\nb' != 'maxxsize(kb)'", "--term", "zq\n\n"), 3, "terms: zq, maxxsize(kb), foo\n"),
            (("--line", "ValueError: \"the upload limit\nof the host\""), 0, "message the upload limit"),
            (("--line", "tion failed\", retry 3 of 3, the server said \"the upload limit\""), 0, "message the upload limit"),
            (("--line", f"KeyError: '{'long ' * 20}end'"), 3, f"terms: {'long ' * 20}end"),
        ):
            with self.subTest(args=args):
                done = self.repairs(*args, "--base", "main")
                self.assertEqual(done.returncode, code, done.stderr)
                self.assertIn(said, done.stdout + done.stderr)


class TestAwarePlace(github.CloudCase):
    def test_without_the_laptops_folder_a_place_for_the_index_is_asked_for_and_offline_says_what_it_leaves_out(self):
        (self.skills / "kvb-org-organize" / "scripts" / "councilroot.py").unlink()
        self.env.pop("AWARE_DB", None)
        (self.repo / "deploy.sh").write_text(github.DEPLOY, encoding="utf-8")
        self.git(self.repo, "add", "-A")
        for args in (("score", "--offline"), ("index",)):
            done = self.run_script("kvb-git-merge-fix/scripts/aware.py", *args)
            self.assertEqual((done.returncode, done.stdout, len(done.stderr.splitlines())), (2, "", 1), done.stderr)
            self.assertIn("AWARE_DB=<file", done.stderr)
        self.env["AWARE_DB"] = str(self.root / "aware.sqlite3")
        self.git(self.repo, "fetch", "-q", "--unshallow", "origin")
        done = self.run_script("kvb-git-merge-fix/scripts/aware.py", "score", "--offline")
        self.assertEqual((done.returncode, len(done.stdout.splitlines())), (0, 2), done.stderr)
        self.assertIn("branches that are not fetched and open pull requests are not compared", done.stderr)


if __name__ == "__main__":
    unittest.main()
