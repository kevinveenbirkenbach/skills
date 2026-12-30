from __future__ import annotations

import argparse
import importlib.util
import json
import shlex
import subprocess
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("tend_security", REPO_ROOT / "skills" / "kvb-ci-tend-security" / "scripts" / "tend_security.py")
tend_security = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tend_security)
signing_spec = importlib.util.spec_from_file_location("signing", REPO_ROOT / "orchestrator" / "client" / "signing.py")
signing = importlib.util.module_from_spec(signing_spec)
signing_spec.loader.exec_module(signing)


class TestRouting(unittest.TestCase):
    def test_each_kind_dismisses_through_its_own_endpoint_and_field(self):
        self.assertEqual(shlex.split(tend_security.dismiss_command("o/r", "dependabot", 3, "not_used")), ["gh", "api", "-X", "PATCH", "repos/o/r/dependabot/alerts/3", "-f", "state=dismissed", "-f", "dismissed_reason=not_used"])
        self.assertEqual(shlex.split(tend_security.dismiss_command("o/r", "code-scanning", 4, "won't fix"))[-2:], ["-f", "dismissed_reason=won't fix"])
        self.assertEqual(shlex.split(tend_security.dismiss_command("o/r", "secret-scanning", 5, "false_positive"))[-4:], ["-f", "state=resolved", "-f", "resolution=false_positive"])
        for kind, reason in (("dependabot", "false positive"), ("code-scanning", "not_used"), ("secret-scanning", "revoked")):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                tend_security.dismiss_command("o/r", kind, 1, reason)


SLUG = r"\A[a-z0-9][a-z0-9._-]*(/[a-z0-9][a-z0-9._-]*)*\Z"


def card_args(**changed: object) -> argparse.Namespace:
    given = {"repo": "o/r", "kind": "code-scanning", "number": 4, "reason": "false positive", "evidence": "sanitized at app.py:12", "dir": "/work",
             "title": "Dismiss this alert?", "keep_label": "Keep open", "dismiss_label": "Dismiss", "recommend": None}
    return argparse.Namespace(**{**given, **changed})


def values(argv: list[str], flag: str) -> list[str]:
    return [argv[index + 1] for index, word in enumerate(argv) if word == flag]


class TestDismissCard(unittest.TestCase):
    def test_the_card_of_every_kind_links_the_alert_itself_and_never_reads_as_a_pull_request(self):
        for kind, reason in (("code-scanning", "false positive"), ("dependabot", "not_used"), ("secret-scanning", "false_positive")):
            with self.subTest(kind=kind):
                argv = tend_security.card_argv(card_args(kind=kind, reason=reason))
                self.assertEqual(values(argv, "--reason"), [f"https://github.com/o/r/security/{kind}/4 sanitized at app.py:12"])
                self.assertNotRegex(" ".join(argv[2:]), r"o/r#\d")
                self.assertEqual(values(argv, "--check"), ["decision"])

    def test_the_card_recommends_the_answer_the_caller_states_and_none_without_one(self):
        for kind, reason in (("code-scanning", "false positive"), ("dependabot", "not_used"), ("secret-scanning", "false_positive")):
            for stated, recommended in (("keep", ["Leave it open"]), ("dismiss", ["Close the alarm"]), (None, [])):
                with self.subTest(kind=kind, stated=stated):
                    argv = tend_security.card_argv(card_args(kind=kind, reason=reason, keep_label="Leave it open", dismiss_label="Close the alarm", recommend=stated))
                    self.assertEqual(values(argv, "--recommended"), recommended)

    def test_the_title_and_the_answers_are_the_callers_words_and_the_dismiss_answer_holds_the_command(self):
        argv = tend_security.card_argv(card_args(title="Is this a false alarm?", keep_label="Leave it open", dismiss_label="Close the alarm"))
        self.assertRegex(values(argv, "--command")[0], r"\AIs this a false alarm\? \(o/r code-scanning 4, false positive, [0-9a-f]{10}\)\Z")
        keep, dismiss = values(argv, "--option")
        self.assertEqual(keep, "Leave it open")
        label, _, command = dismiss.partition("=")
        self.assertEqual((label, command), ("Close the alarm", tend_security.dismiss_command("o/r", "code-scanning", 4, "false positive")))

    def test_a_card_with_another_reason_is_another_task_and_question_so_no_old_answer_counts_for_it(self):
        cards = [tend_security.card_argv(card_args(reason=reason)) for reason in ("false positive", "won't fix")]
        self.assertEqual(len({argv[3] for argv in cards}), 2)
        self.assertEqual(len({values(argv, "--command")[0] for argv in cards}), 2)
        for argv in cards:
            self.assertRegex(argv[3], SLUG)

    def test_other_labels_evidence_or_question_make_another_task_so_no_old_answer_counts_for_them(self):
        changes = ({}, {"keep_label": "Dismiss", "dismiss_label": "Keep open"}, {"evidence": "reachable from main()"}, {"title": "Keep this alert?"})
        cards = [tend_security.card_argv(card_args(**changed)) for changed in changes]
        self.assertEqual(len({argv[3] for argv in cards}), len(changes))
        self.assertEqual(len({values(argv, "--command")[0] for argv in cards}), len(changes))
        self.assertEqual(tend_security.card_argv(card_args()), cards[0])

    def test_two_repositories_never_share_a_task_name_and_each_is_one_the_register_takes(self):
        names = [tend_security.card_argv(card_args(repo=repo))[3] for repo in ("a-b/c", "a/b-c", "o/.github", "O/R")]
        self.assertEqual(len({name.rsplit("-", 1)[0] for name in names}), len(names))
        for name in names:
            self.assertRegex(name, SLUG)

    def test_the_longest_repository_names_still_give_a_task_the_hub_takes_and_no_two_share(self):
        repos = [f"{'o' * 39}/{'r' * 99}{end}" for end in ("a", "b")]
        names = [tend_security.card_argv(card_args(repo=repo, kind="secret-scanning", reason="used_in_tests", number=123456))[3] for repo in repos]
        self.assertEqual(len(set(names)), 2)
        for name in names:
            self.assertRegex(name, SLUG)
            self.assertIsNotNone(signing.TASK.fullmatch(f"operator/{name}"), name)
            self.assertLessEqual(len(name), 200)

    def test_yes_and_no_are_no_answers_as_the_orchestrator_accepts_such_a_card_as_yes(self):
        for keep, dismiss in (("No", "Yes"), ("Yes", "No"), ("no", " YES ")):
            with self.subTest(keep=keep, dismiss=dismiss), self.assertRaises(ValueError):
                tend_security.card_argv(card_args(keep_label=keep, dismiss_label=dismiss))
        self.assertEqual(len(values(tend_security.card_argv(card_args(keep_label="No", dismiss_label="Dismiss")), "--option")), 2)

    def test_two_labels_the_hub_cannot_tell_apart_are_refused_and_blanks_count_once(self):
        with self.assertRaisesRegex(ValueError, "read the same"):
            tend_security.card_argv(card_args(keep_label="Leave it", dismiss_label="Leave  it"))
        self.assertEqual(values(tend_security.card_argv(card_args(keep_label="Keep  it\nopen")), "--option")[0], "Keep it open")

    def test_an_empty_text_a_pull_request_form_or_a_label_that_starts_a_description_is_refused(self):
        for changed in ({"evidence": "  "}, {"title": ""}, {"keep_label": " "}, {"dismiss_label": ""},
                        {"evidence": "see o/r#4"}, {"title": "Dismiss o/r#4?"}, {"dismiss_label": "a=b"}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                tend_security.card_argv(card_args(**changed))
        self.assertEqual(values(tend_security.card_argv(card_args(evidence="docs/a.md, https://x.example/o/r#4")), "--check"), ["decision"])


class TestSecret(unittest.TestCase):
    def test_a_failed_call_is_not_acked(self):
        calls = []
        answer = subprocess.CompletedProcess([], 0, "{}", "")
        with mock.patch.object(tend_security.subprocess, "run", side_effect=lambda argv, **_: calls.append(argv) or answer), \
                mock.patch.object(tend_security.TEND, "call", return_value=False), self.assertRaises(tend_security.Failed):
            tend_security.cmd_secret(argparse.Namespace(repo="o/r", number=5, fp="a1b2c3d4e5f6"))
        self.assertEqual(len(calls), 1)


TOKEN = "ghp_" + "realAlertTokenValue0123456789abcdefAB"
MADE = {"path": "/w/sidetree", "branch": "fix/security/dependabot-3", "origin": "new from origin/main", "slot": 2, "hook": "none", "flow": None,
        "warnings": [f"fetch failed: https://x-access-token:{TOKEN}@github.com/o/r"]}


def fix_args(kind: str, evidence: str) -> argparse.Namespace:
    return argparse.Namespace(repo="o/r", kind=kind, number=3, fp="a1b2c3d4e5f6", evidence=evidence, dir="/w/clone", base="origin/main", path="/w/sidetree")


HOOKED = subprocess.CompletedProcess([], 1, json.dumps({**MADE, "hook": "worktree-init failed (2)"}), "")
READY = subprocess.CompletedProcess([], 0, json.dumps(MADE), "")
OK = subprocess.CompletedProcess([], 0, "", "")
TASK = "tend/o/r/dependabot-3"


class TestRealAlert(unittest.TestCase):
    def setUp(self):
        self.rows: dict[str, dict] = {}

    def fixed(self, answers: dict[str, subprocess.CompletedProcess]) -> tuple[list[tuple[list[str], str | None]], str | Exception]:
        """Args:
            answers: per program name (pkgmgr, rasci.py, track.py) or per
                program and subcommand (rasci.py kr) what it answers, the
                subcommand's entry first; every other program fails the test.
                The register reads self.rows.

        Returns:
            (argv, cwd) per started program, and cmd_fix's output or the
            exception it raised.
        """
        calls = []

        def answer(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess:
            calls.append((argv, kwargs.get("cwd")))
            name, sub = self.step(argv)
            found = answers.get(f"{name} {sub}", answers.get(name))
            self.assertIsNotNone(found, argv)
            return found

        with mock.patch.object(tend_security.subprocess, "run", side_effect=answer), mock.patch.object(tend_security.REGISTER, "merged", side_effect=lambda _done: self.rows):
            try:
                return calls, tend_security.cmd_fix(fix_args("dependabot", "lockfile pins lib 1.2 imported by app.py:4"))
            except tend_security.Failed as error:
                return calls, error

    def step(self, argv: list[str]) -> list[str]:
        return [Path(argv[1]).name, argv[2]] if argv[0] == tend_security.sys.executable else argv[:2]

    def steps(self, calls: list[tuple[list[str], str | None]]) -> list[list[str]]:
        return [self.step(argv) for argv, _ in calls]

    def test_a_real_alert_gets_its_sidetree_registered_blocked_then_its_open_key_result_then_running_and_then_its_ack(self):
        calls, out = self.fixed({"pkgmgr": READY, "rasci.py": OK, "track.py": OK})
        self.assertEqual(calls[0], (["pkgmgr", "worktree", "up", "fix/security/dependabot-3", "--base", "origin/main", "--path", "/w/sidetree", "--json"], "/w/clone"))
        self.assertEqual(self.steps(calls), [["pkgmgr", "worktree"], ["rasci.py", "set"], ["rasci.py", "kr"], ["rasci.py", "set"], ["track.py", "ack"]])
        row, result, running, ack = (argv[2:] for argv, _ in calls[1:])
        self.assertEqual((row[:2], row[row.index("--status") + 1]), (["set", TASK], "blocked"))
        self.assertLessEqual({"--branch=fix/security/dependabot-3", "--base=origin/main", "--workdir=/w/sidetree"}, set(row))
        self.assertEqual((result[:3], len(result)), (["kr", TASK, "add"], 4))
        self.assertEqual(running, ["set", TASK, "--status", "running"])
        self.assertEqual(ack[:2], ["ack", "a1b2c3d4e5f6"])
        self.assertNotIn(TOKEN, out)
        self.assertFalse(any(argv[0] == "gh" for argv, _ in calls))

    def test_an_existing_branch_whose_base_pkgmgr_ignored_is_registered_without_a_base(self):
        calls, _ = self.fixed({"pkgmgr": subprocess.CompletedProcess([], 0, json.dumps({**MADE, "origin": "existing"}), ""), "rasci.py": OK, "track.py": OK})
        rows = [argv for argv, _ in calls if argv[2:3] == ["set"]]
        self.assertEqual(len(rows), 2)
        self.assertFalse(any(word == "--base" or word.startswith("--base=") for row in rows for word in row), rows)

    def test_a_failed_init_hook_registers_the_task_blocked_with_a_second_open_result_and_leaves_the_alert_unacked(self):
        calls, out = self.fixed({"pkgmgr": HOOKED, "rasci.py": OK})
        self.assertIsInstance(out, tend_security.Failed)
        self.assertEqual(self.steps(calls), [["pkgmgr", "worktree"], ["rasci.py", "set"], ["rasci.py", "kr"], ["rasci.py", "kr"]])
        row = calls[1][0]
        self.assertEqual(row[row.index("--status") + 1], "blocked")
        self.assertEqual(len({argv[-1] for argv, _ in calls[2:]}), 2)
        self.assertNotIn(TOKEN, str(out))

    def test_an_answer_naming_another_branch_or_path_or_no_json_at_exit_0_is_neither_registered_nor_acked(self):
        for answer in (json.dumps({**MADE, "path": "/w/elsewhere"}), json.dumps({**MADE, "branch": "fix/security/dependabot-4"}), "worktree made"):
            with self.subTest(answer=answer):
                calls, out = self.fixed({"pkgmgr": subprocess.CompletedProcess([], 0, answer, "")})
                self.assertIsInstance(out, tend_security.Failed)
                self.assertEqual(self.steps(calls), [["pkgmgr", "worktree"]])

    def test_a_refused_sidetree_or_a_failed_one_without_an_answer_is_neither_registered_nor_acked_and_hides_the_token(self):
        for code, answer in ((2, ""), (1, ""), (2, json.dumps(MADE))):
            with self.subTest(code=code, answer=bool(answer)):
                refused = subprocess.CompletedProcess([], code, answer, f"Refusing: fatal: unable to access 'https://x-access-token:{TOKEN}@github.com/o/r/'\n")
                calls, out = self.fixed({"pkgmgr": refused})
                self.assertIsInstance(out, tend_security.Failed)
                self.assertEqual(self.steps(calls), [["pkgmgr", "worktree"]])
                self.assertNotIn(TOKEN, str(out))

    def test_a_failed_register_leaves_the_alert_unacked(self):
        failed = subprocess.CompletedProcess([], 2, "", "rasci: invalid task\n")
        calls, out = self.fixed({"pkgmgr": READY, "rasci.py": failed})
        self.assertIsInstance(out, tend_security.Failed)
        self.assertEqual(self.steps(calls), [["pkgmgr", "worktree"], ["rasci.py", "set"]])

    def test_a_register_step_failing_after_the_blocked_row_starts_nothing_after_it_so_the_task_never_runs_and_the_alert_stays_unacked(self):
        calls, out = self.fixed({"pkgmgr": READY, "rasci.py": OK, "rasci.py kr": subprocess.CompletedProcess([], 1, "", "rasci: locked\n"), "track.py": OK})
        self.assertIsInstance(out, tend_security.Failed)
        self.assertEqual(self.steps(calls)[1:], [["rasci.py", "set"], ["rasci.py", "kr"]])

    def test_a_rerun_whose_hook_ran_marks_the_open_hook_result_of_its_path_met_and_removes_one_of_another_path(self):
        earlier, _ = self.fixed({"pkgmgr": HOOKED, "rasci.py": OK})
        bar, hook = [argv[-1] for argv, _ in earlier if argv[2:3] == ["kr"]]
        moved = hook.replace(MADE["path"], "/w/old")
        for results, closed in (([(bar, False), (moved, False), (hook, False)], [["kr", TASK, "met", "3"], ["kr", TASK, "rm", "2"]]),
                                ([(bar, False), (moved, True), (hook, True)], [])):
            with self.subTest(closed=closed):
                self.rows = {TASK: {"status": "blocked", "key_results": [{"text": text, "met": met} for text, met in results]}}
                calls, out = self.fixed({"pkgmgr": READY, "rasci.py": OK, "track.py": OK})
                self.assertNotIsInstance(out, tend_security.Failed)
                self.assertEqual([argv[2:] for argv, _ in calls if argv[2:3] == ["kr"]][1:], closed)
                self.assertEqual(self.steps(calls)[-2:], [["rasci.py", "set"], ["track.py", "ack"]])

    def test_a_rerun_on_a_running_task_whose_hook_ran_never_sets_it_blocked(self):
        for status, made, first in (("running", READY, None), ("blocked", READY, "blocked"), ("running", HOOKED, "blocked")):
            with self.subTest(status=status, ready=made is READY):
                self.rows = {TASK: {"status": status}}
                calls, _ = self.fixed({"pkgmgr": made, "rasci.py": OK, "track.py": OK})
                row = calls[1][0]
                self.assertEqual(row[row.index("--status") + 1] if "--status" in row else None, first)

    def test_a_secret_alert_and_a_real_alert_without_evidence_or_with_a_relative_path_start_nothing(self):
        relative = argparse.Namespace(**{**vars(fix_args("dependabot", "lib 1.2 imported by app.py:4")), "path": "sidetree"})
        with mock.patch.object(tend_security.subprocess, "run") as started:
            for args in (fix_args("secret-scanning", "leaked in app.py:3"), fix_args("dependabot", "  "), relative):
                with self.subTest(args=args), self.assertRaises(ValueError):
                    tend_security.cmd_fix(args)
        started.assert_not_called()


if __name__ == "__main__":
    unittest.main()
