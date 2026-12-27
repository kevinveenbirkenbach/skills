from __future__ import annotations

import json
import subprocess
import unittest
import unittest.mock

import test_merge_gate as base

merge_gate, run, thread = base.merge_gate, base.run, base.thread
ACTIONS = 15368
HEAD = "0123456789abcdef"


def pull(contexts: list[dict], threads: list[dict]) -> dict:
    """Returns:
        A pull request that is ready, with every field the gate asks for.
    """
    checks = [{**check, "checkSuite": {"app": {"databaseId": ACTIONS}}} if check["__typename"] == "CheckRun" else check for check in contexts]
    asked = base.pull(checks, threads)
    asked["commits"]["nodes"][0]["commit"]["statusCheckRollup"]["state"] = "SUCCESS"
    asked["reviewThreads"]["pageInfo"] = {"hasNextPage": False}
    return {**asked, "mergeable": "MERGEABLE", "isDraft": False, "reviewDecision": "REVIEW_REQUIRED", "headRefOid": HEAD, "baseRefName": "main", "headRefName": "fix/a"}


def ran(conclusion: str, workflow: int) -> dict:
    return {"name": f"ci{workflow}", "workflow_id": workflow, "event": "pull_request", "conclusion": conclusion, "html_url": f"https://ci/run{workflow}"}


def rule(kind: str, held: int, **parameters: object) -> dict:
    return {"type": kind, "ruleset_id": held, "parameters": parameters}


def wants(approvals: int, **more: object) -> dict:
    return {"required_approving_review_count": approvals, "require_code_owner_review": False, "required_reviewers": [], "dismissal_restriction": {"allowed_actors": [], "enabled": False}, "allowed_merge_methods": ["merge"], "require_extra_approval_for_unattributed_changes": True, **more}


def needs(name: str, app: int | None, strict: bool) -> dict:
    """Returns:
        The parameters of a rule that wants this check from one app.
    """
    return {"required_status_checks": [{"context": name, "integration_id": app}], "strict_required_status_checks_policy": strict}


def ran_all(*found: dict) -> dict:
    return {"total_count": len(found), "workflow_runs": list(found)}


def said(asked: dict | None, **more: object) -> dict:
    """Returns:
        What the stand-in for gh answers, by the last words of each path.
    """
    return {"graphql": {"data": {"repository": {"pullRequest": asked}}}, "actions/runs": ran_all(ran("success", 1)), "all runs": {"total_count": 9}, "rulesets": [], "rules/branches/main": [], "compare": {"behind_by": 0}, **more}


class TestFacts(unittest.TestCase):
    """What the gate asks GitHub beside the checks: runs that never started and what blocks the merge."""

    def items(self, asked: dict, **more: object) -> list[str]:
        answers = said(asked, **more)
        words = {"head_sha": "actions/runs", "event=pull_request": "all runs", "rulesets": "rulesets", "rules/branches": "rules/branches/main", "compare": "compare", "graphql": "graphql"}

        def gh(argv, **_options):
            word = next(name for mark, name in words.items() if mark in argv[2])
            return subprocess.CompletedProcess(argv, 0, json.dumps(answers[word]), "")

        with unittest.mock.patch.object(merge_gate.subprocess, "run", gh):
            return merge_gate.every_item("o/r", merge_gate.fetch("o/r", 5), [])

    def runs(self, *found: dict) -> dict:
        return {"actions/runs": ran_all(*found)}

    def test_a_run_that_never_started_is_named_although_it_left_no_check(self):
        self.assertEqual(self.items(pull([run("lint")], []), **self.runs(ran("startup_failure", 2), ran("success", 1))), ["run ci2 startup_failure https://ci/run2"])

    def test_a_run_without_a_job_yet_is_named(self):
        waiting = {**ran("", 2), "conclusion": None, "status": "queued"}
        self.assertEqual(self.items(pull([], []), **self.runs(waiting, ran("success", 1))), ["run ci2 queued https://ci/run2"])

    def test_a_later_run_of_the_same_workflow_that_started_settles_it(self):
        self.assertEqual(self.items(pull([], []), **self.runs(ran("success", 1), ran("startup_failure", 1))), [])

    def test_a_head_commit_without_a_passed_run_is_open_where_pull_requests_run_workflows(self):
        for found in ((), (ran("skipped", 1),), ({**ran("success", 1), "event": "pull_request_target"},), ({**ran("success", 1), "event": "dynamic"},)):
            with self.subTest(found=found):
                self.assertEqual(self.items(pull([], []), **self.runs(*found)), ["run none on 0123456789ab missing -"])
        self.assertEqual(self.items(pull([], []), **{**self.runs(), "all runs": {"total_count": 0}}), [])

    def test_a_skipped_run_hides_no_older_one_that_ended_badly(self):
        for conclusion in ("startup_failure", "cancelled", "failure"):
            with self.subTest(conclusion=conclusion):
                found = self.runs(ran("skipped", 2), ran(conclusion, 2), ran("success", 1))
                self.assertEqual(self.items(pull([], []), **found), [f"run ci2 {conclusion} https://ci/run2"])

    def test_runs_the_first_page_does_not_hold_are_named(self):
        many = {"actions/runs": {**ran_all(ran("success", 1)), "total_count": 101}}
        self.assertEqual(self.items(pull([], []), **many), ["run more than 100 on 0123456789ab unread -"])

    def test_talk_the_gate_could_not_read_is_named(self):
        for name in ("threadTotal", "commentTotal", "reviewTotal"):
            with self.subTest(name=name):
                asked = {**pull([], []), name: {"totalCount": 101}}
                [item] = self.items(asked, **self.runs(ran("success", 1)))
                self.assertTrue(item.startswith("merge full:"), item)

    def test_a_github_that_never_answers_is_no_yes(self):
        silent = unittest.mock.Mock(side_effect=subprocess.TimeoutExpired("gh", 30))
        with unittest.mock.patch.object(merge_gate.subprocess, "run", silent), self.assertRaises(merge_gate.Unanswered):
            merge_gate.fetch("o/r", 5)
        self.assertTrue(silent.call_args.kwargs["timeout"])

    def test_an_answer_in_an_unknown_shape_is_no_yes(self):
        with self.assertRaises(merge_gate.Unanswered):
            self.items(pull([], []), **{"actions/runs": {"message": "moved"}})

    def test_the_lock_that_spares_the_operator_blocks_no_merge(self):
        self.assertEqual(self.locked(), [])

    def test_a_block_that_is_not_the_lock_alone_stays(self):
        for other in (rule("pull_request", 8, **wants(1)), rule("pull_request", 8, **wants(0, require_code_owner_review=True)), rule("pull_request", 8, **wants(0, a_wish_of_tomorrow=True)),
                      rule("update", 8), rule("workflows", 8), rule("workflows", 7), rule("required_status_checks", 8, **needs("e2e", ACTIONS, False)), rule("required_status_checks", 8, **needs("lint", 6133624, False))):
            with self.subTest(other=other):
                self.assertEqual(self.locked(other), [f"merge blocked: the rule {other['type']} is open -"])
        self.assertEqual(self.locked(rule("pull_request", 8, **wants(0)), rule("deletion", 8), rule("file_path_restriction", 9), rule("required_status_checks", 8, **needs("lint", ACTIONS, False)), rule("required_status_checks", 8, **needs("lint", None, False))), [])

    def test_a_commit_status_does_not_prove_a_check_an_app_has_to_report(self):
        status = {"__typename": "StatusContext", "context": "merge-approved", "state": "SUCCESS", "targetUrl": None, "isRequired": False}
        self.assertEqual(self.locked(rule("required_status_checks", 8, **needs("merge-approved", 6133624, False)), check=status), ["merge blocked: the rule required_status_checks is open -"])

    def test_a_branch_behind_its_base_stays_blocked_only_where_a_rule_wants_it_current(self):
        for strict, behind, wanted in ((True, 3, ["merge blocked: the rule required_status_checks is open -"]), (True, 0, []), (False, 3, [])):
            with self.subTest(strict=strict, behind=behind):
                self.assertEqual(self.locked(rule("required_status_checks", 8, **needs("lint", ACTIONS, strict)), compare={"behind_by": behind}), wanted)

    def test_what_the_lock_would_hide_is_named(self):
        rollup = pull([run("lint")], [])["commits"]["nodes"][0]["commit"]["statusCheckRollup"]
        for asked, words in (({"isDraft": True}, "it is a draft"), ({"reviewDecision": "CHANGES_REQUESTED"}, "a review asks for changes"),
                             ({"mergeable": "CONFLICTING"}, "it is conflicting"), ({"reviewThreads": {"pageInfo": {"hasNextPage": True}, "nodes": []}}, "it has more than 100 review threads"),
                             ({"commits": {"nodes": [{"commit": {"statusCheckRollup": {**rollup, "state": "PENDING"}}}]}}, "not every check is green"),
                             ({"baseRef": {"refUpdateRule": {"requiredStatusCheckContexts": [], "requiresSignatures": True}}}, "the older branch protection asks for more")):
            with self.subTest(words=words):
                self.assertEqual(self.locked(asked=asked), [f"merge blocked: {words} -"])

    def test_a_block_without_the_lock_or_with_one_that_holds_nobody_back_stays(self):
        self.assertEqual(self.locked(name="somebody elses rule"), ["merge blocked -"])
        self.assertEqual(self.locked(lock=[rule("pull_request", 7, **wants(0))]), ["merge blocked -"])

    def test_a_red_check_stays_open_behind_the_lock(self):
        self.assertEqual(self.locked(check=run("lint", conclusion="FAILURE")), ["check lint failure https://ci/lint"])

    def locked(self, *others: dict, **more: object) -> list[str]:
        """Args:
            others: the rules beside the lock.
            more: name and lock, the name and the rules of the lock; check,
                the one check; asked, other facts of the pull request;
                anything else is an answer of GitHub.
        """
        name, check = more.pop("name", merge_gate.LOCK), more.pop("check", run("lint"))
        held = more.pop("lock", [rule("pull_request", 7, **wants(1)), rule("update", 7)])
        asked = {**pull([check], []), "mergeStateStatus": "BLOCKED", **more.pop("asked", {})}
        return self.items(asked, **{"rulesets": [{"id": 7, "name": name}, {"id": 8, "name": "older"}], "rules/branches/main": [*held, *others], **more})


class TestRow(unittest.TestCase):
    """What the hook answers to a row that merges."""

    def setUp(self):
        quiet = unittest.mock.patch.object(merge_gate, "rest", lambda path: {"total_count": 0, "workflow_runs": []} if "actions/runs" in path else [])
        quiet.start()
        self.addCleanup(quiet.stop)

    def refusal(self, row: str, asked: dict | Exception) -> str | None:
        with unittest.mock.patch.object(merge_gate, "fetch", side_effect=[asked, asked]):
            return merge_gate.refusal(row)

    def test_a_merge_row_names_the_gated_commit(self):
        for row in (f"gh pr merge 5 --repo o/r --admin --match-head-commit {HEAD}", f"gh pr merge 5 --repo o/r --merge --match-head-commit={HEAD}", "make test"):
            with self.subTest(row=row):
                self.assertIsNone(self.refusal(row, pull([], [])))
        for row in ("gh pr merge 5 --repo o/r --merge", "gh pr merge 5 --repo o/r --admin", "gh pr merge 5 --repo o/r --admin --match-head-commit 99999999"):
            with self.subTest(row=row):
                self.assertIn(f"--match-head-commit {HEAD}", self.refusal(row, pull([], [])))

    def test_the_second_merge_of_a_row_is_gated_too(self):
        row = " && ".join(f"gh pr merge {number} --repo o/r --merge --match-head-commit {HEAD}" for number in (5, 6))
        with unittest.mock.patch.object(merge_gate, "fetch", side_effect=[pull([], []), pull([], [thread(False)])]):
            self.assertIn("o/r#6 is not ready: thread coderabbitai", merge_gate.refusal(row))

    def test_a_gate_that_cannot_read_says_no(self):
        for error in (KeyError("nodes"), TypeError("None"), FileNotFoundError("gh"), merge_gate.Unanswered("HTTP 502")):
            with self.subTest(error=error):
                self.assertTrue(self.refusal("gh pr merge 5 --repo o/r --merge", error))


if __name__ == "__main__":
    unittest.main()
