from __future__ import annotations

import unittest

from github_support import sampler
from test_hub_galaxy_model import NOW, GalaxyCase, bare, write_sample

checks = sampler.checkruns
ONE = "github.com/alpha/one"


def run(status: str, conclusion: str | None) -> dict:
    return {"__typename": "CheckRun", "status": status, "conclusion": conclusion}


def status(state: str) -> dict:
    return {"__typename": "StatusContext", "state": state}


def commit(listed: list[dict], runs: dict[str, int], statuses: dict[str, int]) -> dict:
    """Returns:
        A head commit as GitHub answers the rollup FIELDS: the listed
        contexts and the counts by state of its check runs and statuses.
    """
    counted = {"checkRunCountsByState": [{"state": key, "count": value} for key, value in runs.items()], "statusContextCountsByState": [{"state": key, "count": value} for key, value in statuses.items()]}
    return {"oid": "a" * 40, "committedDate": "2026-12-18T08:00:00Z", "statusCheckRollup": {"state": "PENDING", "contexts": {**counted, "nodes": listed}}}


def node(head: str, number: int, head_commit: dict) -> dict:
    return {
        "__typename": "PullRequest", "id": f"pr-{number}", "number": number, "url": f"https://github.com/alpha/one/pull/{number}", "title": "t", "state": "OPEN",
        "createdAt": "2026-12-18T00:00:00Z", "updatedAt": "2026-12-18T01:00:00Z", "isDraft": False, "reviewDecision": "REVIEW_REQUIRED", "baseRefName": "main", "headRefName": head,
        "author": {"login": "a"}, "repository": {"nameWithOwner": "alpha/one", "viewerPermission": "ADMIN"}, "commits": {"nodes": [{"commit": head_commit}]},
    }


class TestRuns(unittest.TestCase):
    def test_three_checks_keep_their_order_and_states(self):
        head = commit([run("COMPLETED", "SUCCESS"), status("FAILURE"), run("IN_PROGRESS", None)], {"SUCCESS": 1, "IN_PROGRESS": 1}, {"FAILURE": 1})
        self.assertEqual(checks.runs(head), {"first": ["SUCCESS", "FAILURE", "PENDING"], "counts": {"SUCCESS": 1, "FAILURE": 1, "PENDING": 1}})

    def test_twenty_checks_list_the_first_twelve_and_count_all_twenty(self):
        listed = [run("COMPLETED", "SUCCESS")] * 11 + [run("QUEUED", None)]
        found = checks.runs(commit(listed, {"SUCCESS": 16, "QUEUED": 1, "WAITING": 1, "TIMED_OUT": 1}, {"SUCCESS": 1}))
        self.assertEqual(found["first"], ["SUCCESS"] * 11 + ["PENDING"])
        self.assertEqual(found["counts"], {"SUCCESS": 17, "PENDING": 2, "FAILURE": 1})

    def test_every_github_state_is_passed_failed_or_waiting(self):
        cases = {
            "SUCCESS": [run("COMPLETED", "NEUTRAL"), run("COMPLETED", "SKIPPED"), status("SUCCESS")],
            "FAILURE": [run("COMPLETED", "CANCELLED"), run("COMPLETED", "TIMED_OUT"), run("COMPLETED", "ACTION_REQUIRED"), run("COMPLETED", "STARTUP_FAILURE"), status("ERROR")],
            "PENDING": [run("COMPLETED", None), run("QUEUED", None), run("WAITING", None), run("REQUESTED", None), status("EXPECTED"), status("PENDING"), {"__typename": "CheckRun"}],
        }
        for state, listed in cases.items():
            with self.subTest(state=state):
                self.assertEqual(set(checks.runs(commit(listed, {}, {}))["first"]), {state})

    def test_negative_control_no_rollup_gives_no_checks_and_missing_counts_count_the_listed(self):
        self.assertEqual(checks.runs({"oid": "a"}), {"first": [], "counts": {}})
        self.assertEqual(checks.runs({"statusCheckRollup": {"state": "SUCCESS"}}), {"first": [], "counts": {}})
        listed = commit([run("COMPLETED", "FAILURE")], {"SUCCESS": True, "FAILURE": -2}, {})
        self.assertEqual(checks.runs(listed)["counts"], {"FAILURE": 1})


class TestSampled(unittest.TestCase):
    def test_a_pr_item_keeps_its_checks_and_a_gone_event_its_head(self):
        found = sampler.item(node("feature/x", 1, commit([run("COMPLETED", "SUCCESS")], {"SUCCESS": 1}, {})))
        self.assertEqual((found["checks"], found["runs"]), ("PENDING", {"first": ["SUCCESS"], "counts": {"SUCCESS": 1}}))
        self.assertEqual(sampler.change(found, "merged", None, NOW)["head"], "feature/x")

    def test_negative_control_an_issue_event_carries_no_head(self):
        issue = {"kind": "issue", "repo": "alpha/one", "number": 2, "title": "t", "updated": "2026-12-18T01:00:00Z", "url": "https://github.com/alpha/one/issues/2", "author": "a", "state": "CLOSED"}
        self.assertIsNone(sampler.change(issue, "closed", None, NOW)["head"])


class TestSampledShips(GalaxyCase):
    def test_a_sampled_pr_with_success_failure_and_running_checks_sails_green_red_and_amber(self):
        head = commit([run("COMPLETED", "SUCCESS"), run("COMPLETED", "FAILURE"), run("IN_PROGRESS", None)], {"SUCCESS": 1, "FAILURE": 1, "IN_PROGRESS": 1}, {})
        write_sample(self.github, {"t": NOW, "viewer": "alpha", "prs": [sampler.item(node("feature/x", 1, head))], "issues": []})
        feed = self.read([bare(self.repo_path(ONE), ["main", "feature/x"])], [], NOW)
        self.assertEqual([(ship["id"], ship["sails"]) for ship in feed["ships"]], [(f"pr:{ONE}#1", ["green", "red", "amber"])])


if __name__ == "__main__":
    unittest.main()
