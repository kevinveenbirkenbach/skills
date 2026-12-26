"""Which push a shell command or an operator row brings, and where it goes."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

from review_support import SKILL

sys.path.insert(0, str(SKILL / "scripts"))

import review_push
import review_stamp
import review_tiers as tiers


class TestOccasion(unittest.TestCase):
    def test_the_push_command_and_branch_name_the_occasion(self):
        cases = [
            ("git push --no-verify origin 1a2b:refs/heads/master", "feature/x", tiers.MERGE),
            ("git push origin master", "feature/x", tiers.MERGE),
            ("git push origin HEAD:refs/heads/feature/x", "master", tiers.PUSH),
            ("git push --follow-tags", "feature/x", tiers.RELEASE),
            ("git push origin v1.2.0:refs/tags/v1.2.0", "master", tiers.RELEASE),
            ("git push origin HEAD:master; echo done", "feature/x", tiers.MERGE),
            ("(git push origin +HEAD:master)", "feature/x", tiers.MERGE),
            ("git push origin feature/x && git push --tags; echo x", "feature/x", tiers.RELEASE),
            ("bash -c 'git push origin HEAD:master'", "feature/x", tiers.MERGE),
            ("python3 approval.py push --sha 1 --branch=master --new; echo x", "feature/x", tiers.MERGE),
            ("git push origin HEAD", "master", tiers.MERGE),
            ("git push origin HEAD", "feature/x", tiers.PUSH),
            ("git push origin v1.8.0", "feature/x", tiers.RELEASE),
            ("python3 approval.py push --branch master --worktree /w --new", "feature/x", tiers.MERGE),
            ('git push "https://x:$(gh auth token)@github.com/o/r" HEAD:master', "feature/x", tiers.MERGE),
            ("git push origin HEAD:$B", "feature/x", tiers.MERGE),
            ("python3 approval.py push --worktree /w --branch $B", "feature/x", tiers.MERGE),
            ("git push $R HEAD:feature/x", "feature/x", tiers.PUSH),
            ("gipsn", "master", tiers.MERGE),
            ("gipsn", "feature/x", tiers.PUSH),
            ("", "master", tiers.MERGE),
        ]
        for command, branch, occasion in cases:
            with self.subTest(command=command, branch=branch):
                self.assertEqual(review_push.occasion_of(command, branch, "master"), occasion)


class TestPushRows(unittest.TestCase):
    def test_a_push_row_is_found_whatever_stands_beside_the_push(self):
        for pushed in ("git push; echo x", "(git push)", "cd /w&&git push", "bash -c 'git push;'", "git push>/x", "git push 2>/x", "X=$(git push)", "git-sign-push&"):
            with self.subTest(pushed=pushed):
                self.assertEqual(review_stamp.pushed_rows(f'operator.py add x --dir /w 2>&1 --check manual --command "{pushed}"; echo done'), [("/w", pushed)])
        self.assertEqual(review_stamp.pushed_rows("operator.py add x --dir /w --command 'make (test)'; git push"), [])

    def test_a_push_row_is_found_however_the_add_is_written(self):
        add = "add x --dir /w --check manual --command 'git push origin HEAD:x'"
        for command in (f"operator.py {add}\noperator.py add b --dir /v --command 'make test'", f"# don't wait\noperator.py {add}", f"OP=/a/operator.py; python3 $OP {add}", f"bash -c \"operator.py {add}\"",
                        "operator.py add x --dir /w --command \\\n  'git push origin HEAD:x'"):
            with self.subTest(command=command):
                self.assertEqual(review_stamp.pushed_rows(command), [("/w", "git push origin HEAD:x")])
        self.assertEqual(review_stamp.pushed_dirs("C='git push'; operator.py add x --dir /w --command \"$C\""), ["/w"])
        self.assertEqual(review_stamp.pushed_rows("operator.py add x --dir /w --command \"git fetch origin && gh pr edit 5 --title 'fix(push): wait'\""), [])
        with self.assertRaises(ValueError):
            review_stamp.pushed_rows("operator.py add x --dir /w --command 'git push")

    def test_a_push_is_seen_whatever_stands_between_git_and_push(self):
        helper = """git -c credential.helper='!f() { echo username=x; echo "password=$T"; }; f' push origin HEAD:feature/x"""
        for command in (helper, 'git -C "$(pwd)" push origin HEAD:feature/x', "git -C $(pwd) push origin HEAD:feature/x", "git -C `pwd` push origin HEAD:feature/x", "git push origin HEAD:feature/x &>/w/log"):
            with self.subTest(command=command):
                self.assertEqual(review_push.sources(command), ["HEAD"])
                self.assertTrue(review_push.pushes(command))

    def test_a_variable_the_row_is_built_from_reads_as_its_value(self):
        given = "P='git push origin HEAD:main'; D=/w; operator.py add x --dir \"$D\" --reason r --check manual --command "
        self.assertEqual(review_stamp.pushed_rows(given + '"cd /v && $P"'), [("/w", "cd /v && git push origin HEAD:main")])
        self.assertEqual(review_stamp.pushed_dirs(given + '"bash -c \\"$UNKNOWN\\""'), ["/w"])
        self.assertEqual(review_stamp.pushed_rows(given + '"$HOME/bin/check.sh"'), [])

    def test_variables_hold_at_the_add_what_the_shell_has_put_there(self):
        add, to_x = "operator.py add x --dir \"$D\" --check manual --command \"$C\"", "git push origin HEAD:x"
        for given, rows in (
            (f"D=/a; C='{to_x}'; {add}; D=/b; {add}", [("/a", to_x), ("/b", to_x)]),
            (f"D=/a; C='make test'; C+=' && {to_x}'; {add}", [("/a", f"make test && {to_x}")]),
            (f"B=x && D=$HOME/w && C=\"git push origin HEAD:$B\" && {add}", [(f"{Path.home()}/w", to_x)]),
            (f"export D=~/w C='{to_x}'\n{add}", [(f"{Path.home()}/w", to_x)]),
            (f"if x; then D=/a; C='{to_x}'; {add}; fi", [("/a", to_x)]),
            (f"C='{to_x}'; D=/a; D=/b true; {add}", [("/a", to_x)]),
            (f"A='--dir /w --reason r'\noperator.py add x $A --command '{to_x}'", [("/w", to_x)]),
            (f"OP='python3 /o/operator.py add'; $OP x --dir /w --command '{to_x}'", [("/w", to_x)]),
            (f"C='{to_x}'; D=/w; OUT=\"$(operator.py add x --dir \"$D\" --command \"$C\" --reason r)\"", [("/w", to_x)]),
            (f"A=\"operator.py add x --dir /w --command '{to_x}'\"; bash -c \"$A\"", [("/w", to_x)]),
            ("D=/a; operator.py add x --dir \"$D\" --command 'make'; D=/b; operator.py add y --dir \"$D\" --command 'make' --reason 'no push'", []),
            ("operator.py add x --dir /w --command 'PATH=/a:$PATH make'; operator.py add y --dir /w --command 'PATH=/b:$PATH git push'", [("/w", "PATH=/b:$PATH git push")]),
        ):
            with self.subTest(given=given):
                self.assertEqual(review_stamp.pushed_rows(given), rows)

    def test_a_value_nobody_can_tell_is_refused_and_a_hidden_program_counts_as_a_push(self):
        add = "operator.py add x --dir /w --check manual --command"
        for given in (f"x && C='make' || C='git push'; {add} \"$C\"", f"while x; do {add} \"$C\"; C='git push'; done", f"C=(git push); {add} \"$C\"", f"C=(git); C+=' push'; {add} \"$C\"", f"C=(git push); {add} \"env -C /w ${{C[*]}}\"", "operator.py add x $OPTIONS --command 'git push'"):
            with self.subTest(given=given), self.assertRaises(ValueError):
                review_stamp.pushed_rows(given)
        for command in ("${C[*]}", "$C$D", "git $C", "approval.py $C", "sudo git $C origin"):
            with self.subTest(command=command):
                self.assertEqual(review_stamp.pushed_dirs(f"{add} '{command}' --reason push"), ["/w"])

    def test_an_add_inside_what_a_command_prints_is_read(self):
        add = "$(python3 operator.py add x --dir /w --command 'git push origin HEAD:x' --reason r --check manual)"
        for command in (f'OUT="{add}"; echo "$OUT"', f"OUT={add}; echo done"):
            with self.subTest(command=command):
                self.assertEqual(review_stamp.pushed_rows(command), [("/w", "git push origin HEAD:x")])

    def test_a_text_that_only_talks_of_a_push_row_is_no_row(self):
        self.assertEqual(review_stamp.pushed_rows("cat > /w/brief.md <<'EOF'\nDon't push yet, the row of operator.py waits.\nEOF"), [])


if __name__ == "__main__":
    unittest.main()
