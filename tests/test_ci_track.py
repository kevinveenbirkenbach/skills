from __future__ import annotations

import importlib.util
import io
import itertools
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
TRACK = REPO_ROOT / "skills" / "kvb-ci-observe" / "scripts" / "track.py"
ALIAS = REPO_ROOT / "skills" / "kvb-ci-track" / "scripts" / "track.py"
REPO = "owner/core"
ANSIBLE = 'TASK [web-app-a : Wait for health] ***\nfatal: [localhost]: FAILED! => {"msg": "timeout 120"}\n##[error]Process completed with exit code 2.\n'
PLAYWRIGHT = (
    "  ✘  3 [chromium] › roles/web-app-a/playwright/login.spec.js:98:5 › logs in (30.0s)\n"
    "  1) [chromium] › roles/web-app-a/playwright/login.spec.js:98:5 › logs in\n"
    "    Error: expect(locator).toBeVisible() failed\n"
    "##[error]Process completed with exit code 1.\n"
)
PYTEST = (
    "tests/test_a.py::TestA::test_x FAILED\n----- Captured stdout -----\nFAILED tests/other.py::test_nested - inner\nFAIL: test_inner (mod.Case.test_inner)\n"
    "2026-12-30T10:00:00.0000000Z \x1b[36m=========== short test summary info ===========\x1b[0m\n"
    "FAILED tests/test_a.py::TestA::test_step_2_of_the_long_way_home - AssertionError: 1 != 2\n"
    "SUBFAILED[limit='a::b c'] tests/test_b.py::test_it[abcdefghijklmnopqrstuvwxyz0123] - x\nFAILED tests/test_b.py::test_it[abcdefghijklmnopqrstuvwxyz0123] - x\n"
    "======= 2 failed, 3 passed, 1 warning in 4.20s =======\nFAILED tests/after.py::test_of_another_print - x\n##[error]Process completed with exit code 1.\n"
)
RULES = {
    "job_name": ["^roles / "],
    "lines": [
        {"id": "playwright", "match": r"✘ .*\.spec\.js:\d+:\d+", "pick": "first", "context": "^Error:", "side": "after"},
        {"id": "ansible", "match": r"fatal: \[[^]]*\]: FAILED!", "pick": "last", "context": r"^TASK \[", "side": "before"},
    ],
}


def _load():
    spec = importlib.util.spec_from_file_location("track", TRACK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


track = _load()


def standing(status: str, conclusion: str | None = None) -> str:
    """Returns:
        A run as GitHub names it: with a conclusion once it completed.
    """
    return json.dumps({"id": 7, "status": status, "conclusion": conclusion if conclusion else {"completed": "failure"}.get(status)})


def job(number: int, name: str, conclusion: str) -> str:
    return json.dumps({"id": number, "name": name, "status": "completed", "conclusion": conclusion})


class FakeGh:
    def __init__(self, answers: dict[str, tuple[int, str, str]]):
        self.answers, self.calls = answers, []

    def __call__(self, argv: list[str]) -> tuple[int, str, str]:
        self.calls.append(argv)
        key = next((item for item in argv if item.startswith("/repos/")), " ".join(argv[:2]))
        return self.answers[key]

    def logs(self) -> int:
        return sum(any(item.endswith("/logs") for item in argv) for argv in self.calls)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.hints = []

    def hint(self, line: str) -> str | None:
        self.hints.append(line)
        return "hotfix/wait-health (merged)" if "timeout" in line else None

    def add(self, *argv: str) -> str:
        return track.add(self.folder, track.parser().parse_args(["add", *argv]))

    def poll(self, gh: FakeGh, *targets: str) -> tuple[int, list[str], str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = track.poll(self.folder, list(targets), track.Clients(gh, self.hint))
        return code, stdout.getvalue().splitlines(), stderr.getvalue()

    def run_answers(self, status: str, jobs: list[str]) -> dict[str, tuple[int, str, str]]:
        return {
            f"/repos/{REPO}/actions/runs/7": (0, standing(status), ""),
            f"/repos/{REPO}/actions/runs/7/jobs?per_page=30": (0, "\n".join(jobs), ""),
            f"/repos/{REPO}/actions/jobs/1/logs": (0, ANSIBLE, ""),
            f"/repos/{REPO}/actions/jobs/2/logs": (0, ANSIBLE.replace("120", "121"), ""),
        }


class TestLinks(Base):
    def test_no_state_or_lock_is_written_through_a_link(self):
        outside = self.enterContext(tempfile.TemporaryDirectory())
        mine = Path(outside) / "mine"
        mine.write_text("mine", encoding="utf-8")
        state = self.folder / "state.json"
        (self.folder / f".state.json.{os.getpid()}").symlink_to(mine)
        track.write(state, {"a": 1})
        self.assertEqual((mine.read_text(encoding="utf-8"), track.read(state)), ("mine", {"a": 1}))
        (self.folder / "acks.lock").symlink_to(Path(outside) / "made")
        with self.assertRaises(OSError), track.locked(self.folder, "acks"):
            pass
        self.assertFalse((Path(outside) / "made").exists())


class TestRun(Base):
    def test_matrix_jobs_with_one_failing_line_are_one_cluster_reported_once(self):
        target = self.add("run", REPO, "7")
        jobs = [job(1, "deploy (web-app-a, compose)", "failure"), job(2, "deploy (web-app-a, swarm)", "failure"), job(3, "lint", "success")]
        gh = FakeGh(self.run_answers("in_progress", jobs))
        code, lines, _ = self.poll(gh, target)
        self.assertEqual(code, track.NEW)
        self.assertEqual(len(lines), 1)
        fp, name, label, count, text, hint = lines[0].split("\t")
        self.assertEqual((name, label, count, hint), (target, "deploy", "2", "hotfix/wait-health (merged)"))
        self.assertEqual(text, 'TASK [web-app-a : Wait for health] *** fatal: [localhost]: FAILED! => {"msg": "timeout <n>"}')
        self.assertIn("timeout 120", self.hints[0])
        self.assertEqual((self.poll(gh, target)[:2], gh.logs()), ((0, []), 2))
        gh.answers[f"/repos/{REPO}/actions/runs/7"] = (0, standing("completed"), "")
        self.assertEqual(self.poll(gh, target)[0], track.STUCK)
        track.ack(self.folder, fp, "fixed by hotfix/wait-health")
        calls = len(gh.calls)
        self.assertEqual(self.poll(gh, target)[0], track.TERMINAL)
        self.assertEqual(len(gh.calls), calls)

    def test_an_ack_silences_the_cluster_in_the_next_run_and_needs_a_known_fingerprint(self):
        first = self.add("run", REPO, "7")
        gh = FakeGh(self.run_answers("completed", [job(1, "deploy (web-app-a, compose)", "failure")]))
        fp = self.poll(gh, first)[1][0].split("\t")[0]
        with self.assertRaises(ValueError):
            track.ack(self.folder, "0" * 12, "nothing")
        with self.assertRaises(ValueError):
            track.ack(self.folder, fp, " ")
        track.ack(self.folder, fp, "flake, proven transient")
        second = self.add("run", "owner/fork", "7")
        answers = {key.replace(REPO, "owner/fork"): value for key, value in gh.answers.items()}
        self.assertEqual(self.poll(FakeGh(answers), second)[:2], (track.TERMINAL, []))

    def test_cancelled_jobs_are_not_fetched_and_a_gone_log_is_its_own_cluster(self):
        target = self.add("run", REPO, "7")
        answers = self.run_answers("in_progress", [job(1, "build", "cancelled"), job(2, "test", "timed_out")])
        answers[f"/repos/{REPO}/actions/jobs/2/logs"] = (1, "", "gh: Not Found (HTTP 404)")
        gh = FakeGh(answers)
        lines = self.poll(gh, target)[1]
        self.assertEqual(sorted(line.split("\t")[4] for line in lines), ["cancelled", "no log"])
        self.assertEqual(gh.logs(), 1)

    def test_a_gh_failure_is_exit_3_and_retried_on_the_next_poll(self):
        target = self.add("run", REPO, "7")
        answers = self.run_answers("in_progress", [job(1, "deploy", "failure")])
        answers[f"/repos/{REPO}/actions/jobs/1/logs"] = (1, "", "gh: Server Error (HTTP 502)\nmore")
        gh = FakeGh(answers)
        code, lines, stderr = self.poll(gh, target)
        self.assertEqual((code, lines, stderr.strip()), (track.BROKEN, [], f"track: {target}: gh: Server Error (HTTP 502); it is read again at the next look"))
        answers[f"/repos/{REPO}/actions/jobs/1/logs"] = (0, ANSIBLE, "")
        self.assertEqual(self.poll(gh, target)[0], track.NEW)


class TestPullRequest(Base):
    def test_every_run_of_the_head_counts_and_a_closed_pull_request_is_terminal(self):
        target = self.add("pr", REPO, "42")
        head = "a" * 40
        answers = self.run_answers("completed", [job(1, "deploy (web-app-a, compose)", "failure")])
        answers[f"/repos/{REPO}/pulls/42"] = (0, json.dumps({"state": "open", "head": {"sha": head}}), "")
        answers[f"/repos/{REPO}/actions/runs?head_sha={head}&per_page=100"] = (0, f"{standing('in_progress')}\n", "")
        gh = FakeGh(answers)
        self.assertEqual(self.poll(gh, target)[0], track.NEW)
        answers[f"/repos/{REPO}/pulls/42"] = (0, json.dumps({"state": "closed", "head": {"sha": head}}), "")
        self.assertEqual(self.poll(gh, target)[0], track.STUCK)


class TestRules(Base):
    def test_rules_pick_the_playwright_and_ansible_lines_and_cut_job_names(self):
        rules = dict(RULES)
        self.assertEqual(
            track.failing_line(PLAYWRIGHT, rules),
            "✘  3 [chromium] › roles/web-app-a/playwright/login.spec.js:98:5 › logs in (30.0s) Error: expect(locator).toBeVisible() failed",
        )
        self.assertEqual(track.failing_line(ANSIBLE, rules), 'TASK [web-app-a : Wait for health] *** fatal: [localhost]: FAILED! => {"msg": "timeout 120"}')
        self.assertEqual(track.failing_line("ok\nError: disk full\n", rules), track.CI.failing("ok\nError: disk full\n"))
        self.assertEqual(track.job_label("roles / deploy (web-app-a, compose) (debian)", rules), "deploy")

    def test_a_rules_file_is_checked_when_added(self):
        path = self.folder / "rules.json"
        path.write_text(json.dumps(RULES), encoding="utf-8")
        target = self.add("run", REPO, "7", "--rules", str(path))
        self.assertEqual(track.read(self.folder / f"{target}.json")["rules"], str(path.resolve()))
        for broken in ({"lines": [{"id": "x", "match": "(a+)+", "pick": "last"}]}, {"lines": [{"id": "x", "match": "a", "pick": "any"}]},
                       {"lines": [{"id": "x", "match": "a", "pick": "last", "context": "b"}]}, {"job_name": ["("]}, []):
            with self.subTest(rules=broken):
                path.write_text(json.dumps(broken), encoding="utf-8")
                with self.assertRaises(ValueError):
                    self.add("run", REPO, "8", "--rules", str(path))

    def test_secrets_in_a_failing_line_are_masked_and_paths_kept(self):
        line = "curl https://bot:pa55@host/x token=abc123 ghp_ABCDEFGHIJKLMNOPQRSTUVWX1234 roles/web-app-a2/tasks/main.yml"
        self.assertEqual(track.masked(line), "curl https://<auth>@host/x token=<masked> <token> roles/web-app-a2/tasks/main.yml")

    def test_control_and_zero_width_characters_never_reach_a_cell(self):
        line = "fail\tfake\x1b]0;title\x07 ghp_ABCDEFGHIJKL\u200bMNOPQRSTUVWX1234"
        self.assertEqual(track.masked(line), "fail fake]0;title <token>")
        self.assertEqual(track.report(track.Clients(None, lambda _: None), "run:1", {"fp": "a" * 12, "label": "job\tforged", "text": "x\u200by", "line": None}, 1), "\t".join(["a" * 12, "run:1", "job forged", "1", "xy"]))

    def test_failing_keeps_the_raw_line_that_signature_normalises(self):
        self.assertEqual(track.CI.failing(ANSIBLE), 'TASK [web-app-a : Wait for health] *** fatal: [localhost]: FAILED! => {"msg": "timeout 120"}')
        self.assertEqual(track.CI.signature(ANSIBLE), track.CI.normalise(track.CI.failing(ANSIBLE)))


class TestAlertsAndIssues(Base):
    def test_alerts_carry_rule_type_and_place_and_secret_locations_are_read_once(self):
        target = self.add("alerts", REPO, "--codeql", "--secrets")
        gh = FakeGh({
            f"/repos/{REPO}/code-scanning/alerts?state=open&per_page=30": (0, '{"number": 5, "rule": "py/sql-injection", "path": "app.py", "line": 12}\n', ""),
            f"/repos/{REPO}/secret-scanning/alerts?state=open&per_page=30": (0, '{"number": 9, "type": "github_personal_access_token"}\n', ""),
            f"/repos/{REPO}/secret-scanning/alerts/9/locations": (0, '{"path": "config/.env", "line": 3}\n', ""),
        })
        code, lines, _ = self.poll(gh, target)
        self.assertEqual(code, track.NEW)
        self.assertEqual(sorted(line.split("\t", 2)[2] for line in lines), ["codeql py/sql-injection\t1\tapp.py:12", "secret github_personal_access_token\t1\tconfig/.env:3"])
        self.assertEqual(self.poll(gh, target)[:2], (0, []))
        self.assertEqual(sum(argv[1].endswith("/locations") for argv in gh.calls), 1)
        self.assertEqual(self.hints, [])

    def test_an_alert_of_a_style_rule_says_so_unless_its_tool_marks_it_as_security(self):
        said = {
            ("clean.comment", None, None, "quality/quality"): "style",
            ("coding.import-both-forms", "[]", None, "quality/ruff"): "style",
            ("py/unused-import", '["maintainability", "useless-code"]', None, None): "style",
            ("py/sql-injection", '["external/cwe/cwe-089", "security"]', "high", None): "codeql",
            ("py/bad-tag-filter", '["maintainability", "security"]', None, None): "security",
            ("clean.inline-sql", None, "high", "quality/quality"): "security",
            ("test.world-writable", None, None, ".github/workflows/other.yml:scan"): "scan",
            ("clean.open-port", None, None, None): "scan",
            ("coding.workflow-lint", None, None, "quality/zizmor"): "codeql",
            ("coding.dockerfile", None, None, "quality/hadolint"): "codeql",
            ("coding.structural", None, None, "quality/semgrep"): "codeql",
            ("clean.refused-waiver", None, None, "quality/quality"): "codeql",
            (None, None, None, None): "codeql",
            ("security.shell", None, None, "quality/quality"): "codeql",
            ("legal.licence", None, None, "quality/quality"): "codeql",
            ("py/unknown", None, None, None): "codeql",
        }
        target = self.add("alerts", REPO, "--codeql")
        alerts = [{"number": number, "rule": rule, "tags": json.loads(tags) if tags else None, "severity": severity, "path": "app.py", "line": 12, "category": category} for number, (rule, tags, severity, category) in enumerate(said, start=1)]
        gh = FakeGh({f"/repos/{REPO}/code-scanning/alerts?state=open&per_page=30": (0, "".join(json.dumps(alert) + "\n" for alert in alerts), "")})
        lines = self.poll(gh, target)[1]
        self.assertEqual([line.split("\t")[2] for line in lines], [f"{kind} {rule}" for (rule, *_), kind in said.items()])

    def test_an_alert_of_another_scanner_kept_as_style_by_its_name_is_printed_once_more(self):
        target = self.add("alerts", REPO, "--codeql")
        alert = {"number": 6, "rule": "test.world-writable", "tags": None, "severity": None, "path": "app.py", "line": 12}
        source = f"/repos/{REPO}/code-scanning/alerts?state=open&per_page=30"
        labels = [[line.split("\t")[2] for line in self.poll(FakeGh({source: (0, json.dumps({**alert, "category": category}) + "\n", "")}), target)[1]] for category in ("quality/quality", "other", "other")]
        self.assertEqual(labels, [["style test.world-writable"], ["scan test.world-writable"], []])

    def test_an_alert_seen_as_style_is_printed_again_once_it_is_marked_as_security(self):
        target = self.add("alerts", REPO, "--codeql")
        alert = {"number": 5, "rule": "py/unused-import", "tags": ["maintainability"], "severity": None, "path": "app.py", "line": 12}
        source = f"/repos/{REPO}/code-scanning/alerts?state=open&per_page=30"
        labels = [[line.split("\t")[2] for line in self.poll(FakeGh({source: (0, json.dumps(found) + "\n", "")}), target)[1]] for found in (alert, alert, {**alert, "severity": "high"}, {**alert, "severity": "high"})]
        self.assertEqual(labels, [["style py/unused-import"], [], ["security py/unused-import"], []])

    def test_a_dependabot_alert_names_its_advisory_manifest_and_package_and_asks_no_other_source(self):
        target = self.add("alerts", REPO, "--dependabot")
        gh = FakeGh({f"/repos/{REPO}/dependabot/alerts?state=open&per_page=30": (0, '{"number": 3, "rule": "GHSA-aaaa-bbbb-cccc", "path": "requirements.txt", "package": "requests"}\n', "")})
        code, lines, _ = self.poll(gh, target)
        self.assertEqual((code, [line.split("\t")[1:] for line in lines]), (track.NEW, [[target, "dependabot GHSA-aaaa-bbbb-cccc", "1", "requirements.txt requests"]]))
        self.assertEqual((self.poll(gh, target)[:2], len(gh.calls)), ((0, []), 2))

    def test_issues_pass_the_labels_and_mask_the_title(self):
        target = self.add("issues", REPO, "--label", "bug", "--label", "ci")
        gh = FakeGh({"issue list": (0, json.dumps([{"number": 12, "title": "Leak token=abc in log"}]), "")})
        code, lines, _ = self.poll(gh, target)
        self.assertEqual((code, lines[0].split("\t")[1:]), (track.NEW, [target, "#12", "1", "Leak token=<masked> in log"]))
        self.assertEqual(gh.calls[0][-4:], ["--label", "bug", "--label", "ci"])
        self.assertTrue(target.endswith("-bug+ci"))


class TestWait(Base):
    def test_wait_returns_on_news_after_repeated_errors_or_at_the_timeout(self):
        target = self.add("run", REPO, "7")
        quiet = FakeGh(self.run_answers("in_progress", []))
        with mock.patch.object(track.time, "monotonic", side_effect=itertools.count()), mock.patch.object(track.time, "sleep") as sleep:
            self.assertEqual(track.wait(self.folder, [target], track.Clients(quiet, self.hint), 1, 3), 0)
        self.assertEqual((len(quiet.calls), sleep.call_count), (6, 2))
        broken = FakeGh({f"/repos/{REPO}/actions/runs/7": (1, "", "HTTP 502")})
        with mock.patch.object(track.time, "sleep"), redirect_stderr(io.StringIO()):
            self.assertEqual(track.wait(self.folder, [target], track.Clients(broken, self.hint), 1, 3600), track.BROKEN)
        self.assertEqual(len(broken.calls), track.ERRORS)
        news = FakeGh(self.run_answers("in_progress", [job(1, "deploy", "failure")]))
        with redirect_stdout(io.StringIO()):
            self.assertEqual(track.wait(self.folder, [target], track.Clients(news, self.hint), 1, 3600), track.NEW)

    def waited(self, gh: FakeGh, *targets: str) -> tuple[int, list[str]]:
        stdout = io.StringIO()
        with mock.patch.object(track.time, "monotonic", side_effect=itertools.count()), mock.patch.object(track.time, "sleep"), redirect_stdout(stdout):
            code = track.wait(self.folder, list(targets), track.Clients(gh, self.hint), 1, 3)
        return code, stdout.getvalue().splitlines()

    def test_wait_ends_with_the_name_of_every_red_test_and_how_many_jobs_it_is_red_in(self):
        target = self.add("run", REPO, "7")
        answers = self.run_answers("completed", [job(1, "unit (3.12)", "failure"), job(2, "unit (3.13)", "failure"), job(3, "lint", "cancelled"), job(4, "docs", "success")])
        answers[f"/repos/{REPO}/actions/jobs/1/logs"] = (0, PYTEST, "")
        answers[f"/repos/{REPO}/actions/jobs/2/logs"] = (0, PYTEST.replace("FAILED tests/test_a.py::TestA::test_step_2_of_the_long_way_home", "PASSED"), "")
        gh = FakeGh(answers)
        code, lines = self.waited(gh, target)
        self.assertEqual(code, track.NEW)
        self.assertEqual([line.split("\t") for line in lines if line.startswith("red\t")], [
            ["red", target, "unit", "1", "tests/test_a.py::TestA::test_step_2_of_the_long_way_home"], ["red", target, "unit", "2", "tests/test_b.py::test_it[<token>]"],
            ["red", target, "lint", "1", "no test named: cancelled"]])
        self.assertTrue(lines[-1].startswith("red\t"))
        fetched = gh.logs()
        code, again = self.waited(gh, target)
        self.assertEqual((code, again, gh.logs()), (track.STUCK, [line for line in lines if line.startswith("red\t")], fetched))

    def test_a_wait_only_reads_from_github(self):
        targets = [self.add("run", REPO, "7"), self.add("pr", REPO, "9")]
        head = "a" * 40
        gh = FakeGh({**self.run_answers("completed", [job(1, "unit", "failure")]), f"/repos/{REPO}/pulls/9": (0, json.dumps({"state": "open", "head": {"sha": head}}), ""),
                     f"/repos/{REPO}/actions/runs?head_sha={head}&per_page=100": (0, standing("completed"), "")})
        self.assertEqual(self.waited(gh, *targets)[0], track.NEW)
        words = {word for call in gh.calls for word in call if not word.startswith(("/repos/", ".", "{"))}
        self.assertEqual((words, {call[0] for call in gh.calls}), ({"api", "--jq", "--paginate", "--allow-escape-sequences"}, {"api"}))

    def test_two_red_tests_that_differ_behind_a_dash_in_their_brackets_are_two(self):
        lines = ["=== short test summary info ===", *(f"FAILED tests/a.py::test_x[a - {end}] - assert [1] - 2" for end in "bc"), "FAILED tests/a.py::T::test_y - assert [1] - 2", "== 3 failed in 1.00s =="]
        self.assertEqual(sorted(track.CI.red_tests("\n".join(lines))), ["tests/a.py::T::test_y", "tests/a.py::test_x[a - b]", "tests/a.py::test_x[a - c]"])

    def test_wait_ends_with_one_line_once_every_run_of_every_target_is_green(self):
        targets = [self.add("run", REPO, "7"), self.add("run", REPO, "8")]
        answers = self.run_answers("completed", [job(4, "docs", "success")])
        answers[f"/repos/{REPO}/actions/runs/7"] = (0, standing("completed", "success"), "")
        answers[f"/repos/{REPO}/actions/runs/8"] = (0, standing("completed", "skipped"), "")
        answers[f"/repos/{REPO}/actions/runs/8/jobs?per_page=30"] = (0, "", "")
        self.assertEqual(self.waited(FakeGh(answers), *targets), (track.TERMINAL, [f"green\t{' '.join(targets)}\t2 runs"]))
        self.assertEqual(self.waited(FakeGh({}), *targets), (track.TERMINAL, [f"green\t{' '.join(targets)}\t2 runs"]))
        self.add("run", REPO, "7")
        answers[f"/repos/{REPO}/actions/runs/7"] = (0, standing("in_progress"), "")
        self.assertEqual(self.waited(FakeGh(answers), *targets), (0, []))

    def test_a_run_that_ended_badly_without_a_red_job_is_never_green(self):
        target = self.add("run", REPO, "7")
        answers = self.run_answers("completed", [])
        answers[f"/repos/{REPO}/actions/runs/7"] = (0, standing("completed", "startup_failure"), "")
        self.assertEqual(self.waited(FakeGh(answers), target)[1], [f"red\t{target}\trun 7\t1\tno test named: it ended with startup_failure"])

    def test_a_closed_pull_request_with_a_run_at_work_is_unfinished_and_old_heads_name_no_red_test(self):
        target = self.add("pr", REPO, "9")
        answers = {**self.run_answers("completed", [job(1, "unit", "failure")]), f"/repos/{REPO}/actions/jobs/1/logs": (0, PYTEST, "")}
        for head, state, runs in (("a" * 40, "open", standing("completed")), ("b" * 40, "closed", standing("in_progress").replace("7", "8"))):
            answers[f"/repos/{REPO}/pulls/9"] = (0, json.dumps({"state": state, "head": {"sha": head}}), "")
            answers[f"/repos/{REPO}/actions/runs?head_sha={head}&per_page=100"] = (0, runs, "")
            answers[f"/repos/{REPO}/actions/runs/8/jobs?per_page=30"] = (0, "", "")
            code, lines = self.waited(FakeGh(answers), target)
            self.add("pr", REPO, "9")
        self.assertEqual((code, lines), (track.STUCK, [f"unfinished\t{target}\t1 runs"]))

    def test_a_target_kept_before_the_names_were_written_down_is_read_once_more(self):
        target = self.add("run", REPO, "7")
        gh = FakeGh({**self.run_answers("completed", [job(1, "unit", "failure")]), f"/repos/{REPO}/actions/jobs/1/logs": (0, PYTEST, "")})
        self.poll(gh, target)
        kept = track.read(self.folder / f"{target}.json")
        del kept["runs"], kept["jobs"]["1"]["tests"]
        track.write(self.folder / f"{target}.json", kept)
        self.assertEqual(len(self.waited(gh, target)[1]), 2)

    def test_a_long_list_of_red_tests_ends_with_how_many_more_there_are(self):
        target = self.add("run", REPO, "7")
        log = "\n".join(f"FAILED tests/test_a.py::test_{number} - x" for number in range(track.NAMES + 5))
        lines = self.waited(FakeGh({**self.run_answers("completed", [job(1, "unit", "failure")]), f"/repos/{REPO}/actions/jobs/1/logs": (0, log, "")}), target)[1]
        self.assertEqual((len(lines), lines[-1]), (track.NAMES + 2, f"red\t{target}\t-\t5\tmore"))

    def test_no_red_test_forges_a_line_of_its_own(self):
        target = self.add("run", REPO, "7")
        log = "not ok 1 - a\tgreen\u202e\x1b]0;x\x07 token=abcdefgh\n"
        lines = self.waited(FakeGh({**self.run_answers("completed", [job(1, "un\tit\x1b", "failure")]), f"/repos/{REPO}/actions/jobs/1/logs": (0, log, "")}), target)[1]
        self.assertEqual(lines[-1], f"red\t{target}\tun it\t1\ta green]0;x token=<masked>")


class TestCommandLine(Base):
    def test_add_refuses_malformed_targets_and_unknown_targets_exit_2(self):
        for argv in (["run", "owner", "7"], ["pr", REPO, "x"], ["alerts", REPO]):
            with self.subTest(argv=argv), self.assertRaises(ValueError):
                self.add(*argv)
        with mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": str(self.folder / "council")}), redirect_stderr(io.StringIO()) as stderr:
            self.assertEqual(track.main(["poll", "run-owner_core-7"]), track.USAGE)
            self.assertEqual(track.main(["poll", "../acks"]), track.USAGE)
        self.assertIn("unknown target", stderr.getvalue())

    def test_adding_again_keeps_the_clusters_and_polls_an_ended_target_again(self):
        target = self.add("run", REPO, "7")
        self.poll(FakeGh(self.run_answers("completed", [job(1, "deploy", "failure")])), target)
        self.assertEqual(self.add("run", REPO, "7"), target)
        state = track.read(self.folder / f"{target}.json")
        self.assertEqual((len(state["clusters"]), state["terminal"]), (1, False))

    def test_the_kvb_ci_track_alias_runs_the_observer_script(self):
        done = subprocess.run([sys.executable, str(ALIAS), "add", "run", "owner", "7"], capture_output=True, text=True, timeout=60, check=False,
                              env={**os.environ, "AGENTS_COUNCIL_ROOT": str(self.folder / "council")})
        self.assertEqual((done.returncode, done.stderr.strip()), (track.USAGE, "track: 'owner' is no owner/repo"))


HEAD = "a" * 40


def thread(node: str, resolved: bool, who: str, body: str) -> dict:
    return {"id": node, "isResolved": resolved, "path": "app.py", "line": 4, "comments": {"nodes": [{"author": {"login": who}, "body": body}]}}


def comment(node: str, who: str, body: str) -> dict:
    return {"id": node, "author": {"login": who}, "body": body}


class TestBranchAndComments(Base):
    def branch_answers(self, jobs: list[str]) -> dict[str, tuple[int, str, str]]:
        answers = self.run_answers("completed", jobs)
        answers[f"/repos/{REPO}/branches/feature/x"] = (0, HEAD + "\n", "")
        answers[f"/repos/{REPO}/actions/runs?head_sha={HEAD}&per_page=100"] = (0, standing("completed"), "")
        return answers

    def test_a_branch_watches_the_runs_of_its_head_and_never_ends(self):
        target = self.add("branch", REPO, "feature/x")
        self.assertEqual(target, "branch-owner_core-feature_x")
        code, lines, _ = self.poll(FakeGh(self.branch_answers([job(1, "deploy", "failure")])), target)
        self.assertEqual((code, [line.split("\t")[2] for line in lines]), (track.NEW, ["deploy"]))
        self.assertFalse(track.read(self.folder / f"{target}.json")["terminal"])
        for bad in ("../x", "a..b", "/x", "x/", "a b"):
            with self.subTest(branch=bad), self.assertRaises(ValueError):
                self.add("branch", REPO, bad)

    def test_comments_report_open_unanswered_threads_and_comments_after_the_authors_last_reply(self):
        pull = {"state": "OPEN", "author": {"login": "kevin"}, "reviewThreads": {"nodes": [
            thread("T1", False, "coderabbitai", "Potential issue: unchecked index\nmore"), thread("T2", True, "coderabbitai", "nit"), thread("T3", False, "kevin", "done"),
        ]}, "comments": {"nodes": [comment("C1", "quality-bot", "Score 80"), comment("C2", "kevin", "fixed"), comment("C3", "alma", "token=abcd1234 please check")]}}
        gh = FakeGh({"api graphql": (0, json.dumps({"data": {"repository": {"pullRequest": pull}}}), "")})
        target = self.add("comments", REPO, "9")
        code, lines, _ = self.poll(gh, target)
        found = sorted((cells[2], cells[4]) for cells in (line.split("\t") for line in lines))
        self.assertEqual((code, found), (track.NEW, [("comment alma", "token=<masked> please check"), ("thread coderabbitai", "app.py:4 Potential issue: unchecked index")]))
        self.assertIn("-F", gh.calls[0])
        self.assertEqual(gh.calls[0][gh.calls[0].index("-F") + 1], "number=9")
        gh.answers["api graphql"] = (0, json.dumps({"data": {"repository": {"pullRequest": {**pull, "state": "MERGED"}}}}), "")
        self.assertEqual(self.poll(gh, target)[0], track.STUCK)


if __name__ == "__main__":
    unittest.main()
