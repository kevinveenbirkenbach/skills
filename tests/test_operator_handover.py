from __future__ import annotations

import unittest

import test_operator as base


class TestOperatorHandover(unittest.TestCase):
    def setUp(self):
        base.TestOperator.setUp(self)
        self.env["KVB_ROW_ADDED_BY"] = "hub"

    _feedback_settings = base.TestOperator._feedback_settings
    _run = base.TestOperator._run
    _out = base.TestOperator._out
    _as = base.TestOperator._as
    _open = base.TestOperator._open
    _register = base.TestOperator._register

    def test_a_commit_row_is_refused_unless_the_hub_hands_it_over_from_its_review(self):
        review = "0123456789abcdef"
        command = f"python3 approval.py commit --port 8737 --review {review} --gate pass"
        for marker in ([], ["--handover", "review:fedcba9876543210"], ["--handover", f"decision:{review}"]):
            with self.subTest(marker=marker):
                refused = self._run("add", "commit-x", "--dir", str(self.base), "--command", command, "--reason", "r", "--check", "manual", "--kind", "operator", *marker)
                self.assertEqual(refused.returncode, 2, refused.stderr)
                self.assertIn("match.py add --repo", refused.stderr)
        self.assertEqual(self._open(), [])
        self.assertEqual(self._out("add", "commit-x", "--dir", str(self.base), "--command", command, "--reason", "r", "--check", "manual", "--kind", "operator", "--handover", f"review:{review}"), ["added operator/commit-x"])
        self.assertEqual(self._open(), ["operator/commit-x"])

    def test_a_quoted_or_reordered_commit_step_is_still_refused_and_a_quoted_review_flag_still_hands_over(self):
        review = "0123456789abcdef"
        for command in ('python3 approval.py "commit" --port 8737', "python3 approval.py --port 8737 commit", "python3 ./approval.py 'commit' --review 0123456789abcdef"):
            with self.subTest(command=command):
                refused = self._run("add", "commit-q", "--dir", str(self.base), "--command", command, "--reason", "r", "--check", "manual", "--kind", "operator")
                self.assertEqual(refused.returncode, 2, refused.stderr)
                self.assertIn("advisory", refused.stderr)
        quoted = f'python3 approval.py commit --port 8737 --review "{review}"'
        self.assertEqual(self._out("add", "commit-q", "--dir", str(self.base), "--command", quoted, "--reason", "r", "--check", "manual", "--kind", "operator", "--handover", f"review:{review}"), ["added operator/commit-q"])

    def handed(self, slug: str, command: str, session: str):
        return self._as(None, "add", slug, "--dir", str(self.base), "--command", command, "--reason", "r", "--check", "manual", "--kind", "operator", "--session", session, "--handover", "decision:0123456789abcdef")

    def test_a_handover_never_replaces_an_open_row_of_the_slug_with_another_command_whoever_declares_to_own_it(self):
        spec = ("--dir", str(self.base), "--command", "true", "--reason", "r", "--check", "manual")
        self.assertEqual(self._as(None, "add", "shared", *spec, "--session", "One").returncode, 0)
        for session in ("Two", "One"):
            with self.subTest(session=session):
                refused = self.handed("shared", "git status", session)
                self.assertEqual(refused.returncode, 2, refused.stderr)
                self.assertIn("a handover never replaces it", refused.stderr)
                self.assertEqual(self._register()["operator/shared"]["title"], "true")
        self.assertEqual(self.handed("shared", "true", "Two").returncode, 0)
        self.assertEqual(self._as(None, "done", "shared").returncode, 0)
        self.assertEqual(self.handed("shared", "git log", "Two").returncode, 0)

    def failed(self, slug: str, command: str) -> None:
        self.assertEqual(self._as(None, "failed", slug, "--why", "exit 1", "--command", command, "--dir", str(self.base)).returncode, 0)

    def test_a_handover_takes_over_a_failed_row_a_handover_recorded_but_never_a_plain_failed_row(self):
        self.assertEqual(self._as(None, "add", "plain", "--dir", str(self.base), "--command", "false", "--reason", "r", "--check", "manual", "--kind", "operator", "--session", "One").returncode, 0)
        self.failed("plain", "false")
        for dry in ((), ("--dry-run",)):
            with self.subTest(dry=dry):
                refused = self._as(None, "add", "plain", "--dir", str(self.base), "--command", "true", "--reason", "r", "--check", "manual", "--kind", "operator", "--session", "One", "--handover", "decision:0123456789abcdef", *dry)
                self.assertEqual(refused.returncode, 2, refused.stderr)
                self.assertEqual(self._register()["operator/plain"]["title"], "false")
        self.assertEqual(self.handed("handed", "false", "One").returncode, 0)
        self.failed("handed", "false")
        taken = self.handed("handed", "true", "Two")
        self.assertEqual(taken.returncode, 0, taken.stderr)
        self.assertEqual(self._register()["operator/handed"]["title"], "true")

    def test_a_handover_never_joins_a_twin_row_it_records_its_own_slug(self):
        self.assertEqual(self._as(None, "add", "theirs", "--dir", str(self.base), "--command", "true", "--reason", "r", "--check", "manual", "--session", "One").returncode, 0)
        mine = self.handed("mine", "true", "Two")
        self.assertEqual((mine.returncode, mine.stdout.strip()), (0, "added operator/mine"), mine.stderr)
        self.assertIn("operator/mine", self._register())


if __name__ == "__main__":
    unittest.main()
