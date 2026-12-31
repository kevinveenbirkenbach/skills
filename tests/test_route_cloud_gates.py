from __future__ import annotations

import json
import time
import unittest

from test_route_cloud import BRANCH, CONFIRMED, READS_ENV, REPO, ROW, SECRETS, CloudCase

CLOUD = {"where": "cloud", "rule": "default"}


class GateCase(CloudCase):
    commits = 0

    def place(self, repos: list[str], confirmed: dict, jobs: int | None) -> dict:
        matrix = self.matrix()
        self.commits += 1
        cloud = {"start": ROW, "repos": repos, "confirmed": confirmed, "secrets": SECRETS, "hub": self.council}
        files = [self.ready(f"a{self.commits}.py", READS_ENV)]
        return self.route.place(matrix, ("judgement", "cloud"), "claude-code", self.route.Ask(files=files, branch="feature/t1", jobs=jobs), cloud)

    def ok(self, repos: list[str]) -> dict:
        return self.place(repos, {REPO: CONFIRMED}, 2)

    def jobs(self, repos: list[str], count: int | None) -> dict:
        return self.place(repos, {REPO: CONFIRMED}, count)

    def confirmed(self, repos: list[str], confirmed: dict) -> dict:
        return self.place(repos, confirmed, 2)

    def matrix(self) -> dict:
        return self.route.load_matrix(self.route.MATRIX)


class TestPublicRepository(GateCase):
    def test_a_public_repository_goes_to_the_cloud_without_an_opt_in(self):
        self.asked.return_value = True
        self.assertEqual(self.ok([]), CLOUD)
        self.asked.assert_called_once_with(REPO)

    def test_an_unanswered_or_private_repository_stays_local_until_it_is_opted_in(self):
        for answer in (None, False):
            with self.subTest(answer=answer):
                self.asked.return_value = answer
                self.assertEqual(self.ok([]), {"where": "local", "rule": f"opt-in:{REPO}"})
        self.assertEqual(self.ok([REPO]), CLOUD)

    def test_an_answer_is_kept_for_the_time_to_live_and_asked_again_after_it(self):
        self.asked.return_value = True
        self.ok([])
        self.ok([])
        self.assertEqual(self.asked.call_count, 1)
        cache = self.council / self.route.PLACE.VISIBILITY.FILE
        kept = json.loads(cache.read_text(encoding="utf-8"))
        self.assertEqual(kept[REPO]["public"], True)
        cache.write_text(json.dumps({REPO: {"public": True, "time": time.time() - self.route.PLACE.VISIBILITY.TTL - 1}}), encoding="utf-8")
        self.ok([])
        self.assertEqual(self.asked.call_count, 2)

    def test_a_failed_answer_is_not_kept_so_the_next_resolve_asks_again(self):
        self.asked.return_value = None
        self.ok([])
        self.ok([])
        self.assertEqual(self.asked.call_count, 2)
        self.assertFalse((self.council / self.route.PLACE.VISIBILITY.FILE).exists())


class TestConfirmations(GateCase):
    def test_every_confirmation_true_goes_to_the_cloud(self):
        self.assertEqual(self.ok([REPO]), CLOUD)

    def test_each_missing_confirmation_keeps_the_lane_local_and_names_its_key(self):
        for key in ("ruleset", "app"):
            with self.subTest(key=key):
                found = self.confirmed([REPO], {REPO: {**CONFIRMED, key: False}})
                self.assertEqual(found, {"where": "local", "rule": f"confirm:{key}:{REPO}"})

    def test_a_non_core_repository_without_card146_goes_to_the_cloud(self):
        self.assertEqual(self.confirmed([REPO], {REPO: {"ruleset": True, "app": True}}), CLOUD)

    def test_core_without_card146_is_refused_and_with_it_passes(self):
        refs = self.route.PLACE.REFS
        ready = {"ruleset": True, "app": True}
        self.assertEqual(refs.confirm_refusal("infinito-nexus/core", {"infinito-nexus/core": ready}), {"rule": "confirm:card146:infinito-nexus/core"})
        self.assertIsNone(refs.confirm_refusal("infinito-nexus/core", {"infinito-nexus/core": {**ready, "card146": True}}))

    def test_a_repository_without_a_confirmation_map_is_refused_at_the_first_key(self):
        self.assertEqual(self.confirmed([REPO], {"me/other": CONFIRMED}), {"where": "local", "rule": f"confirm:ruleset:{REPO}"})


class TestLimits(GateCase):
    def test_a_start_below_every_limit_goes_to_the_cloud(self):
        self.limits(five=79, week=10, running=8)
        self.assertEqual(self.ok([REPO]), CLOUD)

    def test_the_five_hour_window_at_the_threshold_refuses_and_names_the_reset(self):
        self.limits(five=80, week=10, running=0)
        found = self.ok([REPO])
        self.assertEqual((found["where"], found["rule"]), ("local", "usage:five_hour"))
        self.assertRegex(found["retry"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00$")
        self.assertEqual(self.route.placed_why(found), f"rule usage:five_hour, retry after {found['retry']}")

    def test_a_weekly_pace_that_runs_out_before_its_reset_refuses(self):
        self.limits(five=10, week=60, running=0)
        self.assertEqual(self.ok([REPO])["rule"], "usage:seven_day")

    def test_no_captured_rate_limits_refuses_with_no_data(self):
        (self.council / "rate-limits.json").unlink()
        self.assertEqual(self.ok([REPO]), {"where": "local", "rule": "usage:no-data"})

    def test_the_ci_caps_refuse_a_lane_over_eight_jobs_and_a_total_over_sixteen(self):
        self.limits(five=10, week=10, running=10)
        self.assertEqual(self.jobs([REPO], 6), CLOUD)
        self.assertEqual(self.jobs([REPO], 7), {"where": "local", "rule": "ci:total-cap"})
        self.limits(five=10, week=10, running=0)
        self.assertEqual(self.jobs([REPO], 9), {"where": "local", "rule": "ci:lane-cap"})

    def test_missing_runner_data_or_job_count_refuses(self):
        self.assertEqual(self.jobs([REPO], None), {"where": "local", "rule": "ci:no-jobs"})
        (self.council / "ci-runners.json").unlink()
        self.assertEqual(self.ok([REPO]), {"where": "local", "rule": "ci:no-data"})

    def test_resolve_without_a_job_count_stays_local_and_logs_the_rule(self):
        clean = self.ready("b.py", READS_ENV)
        self.asked.return_value = True
        found = self.resolve("judgement", "claude-code", clean, extra=("--branch", "feature/t1"))
        self.assertIn("where: local", found)
        self.assertEqual(self.decisions()[-1]["rule"], "ci:no-jobs")
        self.assertIn("where: cloud", self.resolve("judgement", "claude-code", clean, extra=BRANCH))


if __name__ == "__main__":
    unittest.main()
