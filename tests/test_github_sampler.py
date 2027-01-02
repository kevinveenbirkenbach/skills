from __future__ import annotations

import datetime
import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from github_support import (
    ALL_ON,
    FIXTURES,
    SAMPLER,
    Flaky,
    Recorded,
    answer,
    fixture,
    parts,
    sampler,
    write_settings,
)

NOW = 1_800_000_000
CORE_PR = "https://github.com/infinito-nexus/core/pull/101"
FORK_PR = "https://github.com/kevinveenbirkenbach/infinito-nexus-core/pull/7"
SKILLS_PR = "https://github.com/kevinveenbirkenbach/skills/pull/55"
CORE_ISSUE = "https://github.com/infinito-nexus/core/issues/200"
SKILLS_ISSUE = "https://github.com/kevinveenbirkenbach/skills/issues/9"
GUI_ISSUE = "https://github.com/infinito-nexus/gui/issues/3"
STUB_GH = """#!{python}
import json, os, sys
sys.path.insert(0, {tests!r})
from github_support import answer, fixture
body = json.loads(sys.stdin.read())
with open(os.environ["STUB_RECORD"], "a", encoding="utf-8") as record:
    record.write(json.dumps({{"argv": sys.argv[1:], "token": [key for key in ("GH_TOKEN", "GITHUB_TOKEN") if key in os.environ], "prompt": os.environ.get("GH_PROMPT_DISABLED")}}) + "\\n")
print(json.dumps(answer(body, fixture("searches.json"), fixture("nodes.json"), 0)))
"""


class SamplerCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "kept" / "github"
        self.out.mkdir(parents=True)
        self.settings = self.root / "state" / "settings.json"
        self.settings.parent.mkdir()

    def run_sample(self, run: Recorded, now: int) -> dict:
        written = sampler.sample(self.out, self.settings, run, now)
        self.assertEqual(json.loads((self.out / sampler.OUTPUT).read_text(encoding="utf-8")), written)
        return written

    def by_url(self, result: dict) -> dict:
        return {row["url"]: row for row in result["prs"] + result["issues"]}


class TestParsing(SamplerCase):
    def test_one_run_writes_the_open_prs_and_issues_of_both_owners_as_the_recorded_answers_define_them(self):
        write_settings(self.settings, ALL_ON)
        run = Recorded(0, "")
        result = self.run_sample(run, NOW)
        self.assertEqual([row["url"] for row in result["prs"]], [FORK_PR, CORE_PR, SKILLS_PR])
        self.assertEqual([row["url"] for row in result["issues"]], [CORE_ISSUE, SKILLS_ISSUE, GUI_ISSUE])
        rows = self.by_url(result)
        self.assertEqual(rows[CORE_PR], {
            "kind": "pr", "repo": "infinito-nexus/core", "number": 101, "title": "Pin the Mastodon image", "author": "alice", "labels": ["dependencies"], "label_colors": {},
            "created": "2026-11-20T08:00:00Z", "updated": "2026-11-29T09:00:00Z", "url": CORE_PR, "infinito": True, "node": "core_review", "state": "", "permission": "ADMIN", "reviews": [],
            "draft": False, "review_decision": "REVIEW_REQUIRED",
            "reviewers": ["kevinveenbirkenbach", "maintainers"], "checks": "SUCCESS", "runs": {"first": [], "counts": {}}, "open_threads": 0, "base": "main", "head": "update/mastodon-pin", "fork": False, "files": 3,
            "paths": [
                {"path": "roles/web-app-mastodon/vars/main.yml", "status": "M", "additions": 2, "deletions": 2}, {"path": "roles/web-app-mastodon/README.md", "status": "A", "additions": 5, "deletions": 0},
                {"path": "roles/web-app-mastodon/old.yml", "status": "D", "additions": 0, "deletions": 9},
            ],
            "pushed": "2026-11-28T10:00:00Z", "sha": "1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d",
            "closes": [{"repo": "infinito-nexus/core", "number": 200, "url": CORE_ISSUE}], "sources": ["open_prs", "waits"], "waits": ["review_requested"],
        })
        self.assertEqual(rows[CORE_ISSUE], {
            "kind": "issue", "repo": "infinito-nexus/core", "number": 200, "title": "Mastodon image drifts", "author": "alice", "labels": ["bug"], "label_colors": {},
            "created": "2026-11-18T08:00:00Z", "updated": "2026-11-29T09:05:00Z", "url": CORE_ISSUE, "infinito": True, "node": "core_assigned", "state": "", "permission": "ADMIN", "assignees": ["kevinveenbirkenbach"],
            "prs": [{"repo": "infinito-nexus/core", "number": 101, "url": CORE_PR}], "sources": ["admin_issues", "waits"], "waits": ["assigned"],
        })
        self.assertEqual((rows[FORK_PR]["infinito"], rows[FORK_PR]["draft"], rows[FORK_PR]["fork"], rows[FORK_PR]["sources"]), (True, True, True, ["created", "open_prs", "waits"]))
        self.assertEqual((rows[SKILLS_PR]["infinito"], rows[SKILLS_PR]["sources"], rows[SKILLS_PR]["waits"]), (False, ["created", "open_prs"], []))
        self.assertEqual((rows[SKILLS_ISSUE]["sources"], rows[GUI_ISSUE]["sources"]), (["waits"], ["admin_issues"]))
        self.assertEqual((result["viewer"], result["t"], result["checked"], result["error"], result["skipped"]), ("kevinveenbirkenbach", NOW, NOW, "", ""))

    def test_every_search_goes_in_one_batch_per_page_limited_to_the_owners(self):
        write_settings(self.settings, ALL_ON)
        run = Recorded(0, "")
        self.run_sample(run, NOW)
        first, second = run.batches()
        self.assertEqual(sorted(name[2:] for name in first["variables"] if name.startswith("q_")), sorted(name for name, *_ in sampler.SEARCHES))
        self.assertEqual(sorted(name for name in second["variables"] if name.startswith("q_")), ["q_admin"])
        self.assertEqual(second["variables"]["a_admin"], "Y3Vyc29yOjM=")
        for name, value in first["variables"].items():
            if name.startswith("q_"):
                with self.subTest(search=name):
                    self.assertIn("user:infinito-nexus user:kevinveenbirkenbach", value)
        self.assertNotIn("infinito-nexus", first["query"])

    def test_a_node_without_its_repository_is_dropped_and_its_neighbours_kept(self):
        write_settings(self.settings, ALL_ON)
        result = self.run_sample(Recorded(0, ""), NOW)
        self.assertNotIn("https://github.com/infinito-nexus/gui/issues/4", self.by_url(result))
        self.assertIsNone(sampler.item({"__typename": "Discussion", "number": 1, "url": "u", "repository": {"nameWithOwner": "a/b"}}))


GUI_CREATED = int(datetime.datetime(2026, 10, 1, 8, tzinfo=datetime.UTC).timestamp())


class TestHistory(SamplerCase):
    def test_each_hour_keeps_one_point_of_the_open_counts_waits_and_the_oldest_item(self):
        write_settings(self.settings, ALL_ON)
        first = self.run_sample(Recorded(0, ""), NOW)
        self.assertEqual(first["history"], [[NOW, 3, 3, 4, GUI_CREATED]])
        later = self.run_sample(Recorded(1, ""), NOW + 300)
        self.assertEqual(later["history"], [[NOW + 300, 3, 3, 4, GUI_CREATED]])
        hour = self.run_sample(Recorded(1, ""), NOW + 3600)
        self.assertEqual(hour["history"], [[NOW + 300, 3, 3, 4, GUI_CREATED], [NOW + 3600, 3, 3, 4, GUI_CREATED]])

    def test_switching_sources_off_lowers_the_next_point(self):
        write_settings(self.settings, ALL_ON)
        self.run_sample(Recorded(0, ""), NOW)
        write_settings(self.settings, {**ALL_ON, "admin_issues": False, "open_prs": False, "created": False})
        point = self.run_sample(Recorded(0, ""), NOW + 3600)["history"][-1]
        self.assertEqual(point[0], NOW + 3600)
        self.assertLess(point[1] + point[2], 6)

    def test_a_doctored_history_keeps_only_whole_points_and_the_last_limit(self):
        kept = [[1, 2, 3, 4, 5], ["x", 1, 1, 1, 1], [2, 1, 1], [3, 1.5, 1, 1, 1], *([[10 + n, 0, 0, 0, 0] for n in range(sampler.HISTORY_LIMIT)])]
        found = sampler.history(kept, [], [], NOW)
        self.assertEqual(len(found), sampler.HISTORY_LIMIT)
        self.assertEqual(found[-1], [NOW, 0, 0, 0, 0])
        self.assertNotIn([1, 2, 3, 4, 5], found)
        self.assertEqual(sampler.history("junk", [], [{"created": "never", "waits": ["assigned"]}], NOW), [[NOW, 0, 1, 1, 0]])

    def test_a_first_failed_run_writes_no_point(self):
        write_settings(self.settings, ALL_ON)
        self.assertEqual(self.run_sample(Recorded(0, "gh: HTTP 401"), NOW)["history"], [])

    def test_negative_control_without_the_hour_bucket_every_run_adds_a_point(self):
        write_settings(self.settings, ALL_ON)
        self.run_sample(Recorded(0, ""), NOW)
        with unittest.mock.patch.object(sampler, "HOUR", 1):
            self.assertEqual(len(self.run_sample(Recorded(1, ""), NOW + 300)["history"]), 2)


class TestWaits(unittest.TestCase):
    def test_own_prs_wait_on_a_new_review_from_someone_else_or_red_checks_only(self):
        nodes = fixture("nodes.json")
        self.assertEqual(sampler.own_reasons(nodes["fork_mine"], "kevinveenbirkenbach"), ["new_review", "red_checks"])
        self.assertEqual(sampler.own_reasons(nodes["skills_mine_quiet"], "kevinveenbirkenbach"), [])
        own = {**nodes["skills_mine_quiet"], "latestReviews": {"nodes": [{"author": {"login": "kevinveenbirkenbach"}, "state": "CHANGES_REQUESTED", "submittedAt": "2026-11-29T09:00:00Z"}]}}
        self.assertEqual(sampler.own_reasons(own, "kevinveenbirkenbach"), [])
        pending = {**nodes["skills_mine_quiet"], "latestReviews": {"nodes": [{"author": {"login": "bob"}, "state": "PENDING", "submittedAt": "2026-11-29T09:00:00Z"}]}}
        self.assertEqual(sampler.own_reasons(pending, "kevinveenbirkenbach"), [])
        later = {**nodes["skills_mine_quiet"], "latestReviews": {"nodes": [{"author": {"login": "bob"}, "state": "APPROVED", "submittedAt": "2026-11-29T09:00:00Z"}]}}
        self.assertEqual(sampler.own_reasons(later, "kevinveenbirkenbach"), ["new_review"])
        errored = {**nodes["skills_mine_quiet"], "commits": {"nodes": [{"commit": {"committedDate": "2026-11-29T07:30:00Z", "statusCheckRollup": {"state": "ERROR"}}}]}}
        self.assertEqual(sampler.own_reasons(errored, "kevinveenbirkenbach"), ["red_checks"])

    def test_admin_issues_keep_only_repositories_the_operator_administers_and_no_prs(self):
        nodes = fixture("nodes.json")
        self.assertEqual(sampler.kept("admin", nodes["core_assigned"], "me"), (True, []))
        self.assertEqual(sampler.kept("admin", nodes["skills_mention_write"], "me"), (False, []))
        self.assertEqual(sampler.kept("admin", nodes["core_review"], "me"), (False, []))


class TestSources(SamplerCase):
    def test_without_settings_only_the_waits_on_me_searches_run_across_github(self):
        run = Recorded(0, "")
        unread = {"hits": {}, "nodes": {}, "cut": [], "error": ""}
        with unittest.mock.patch.object(sampler, "member_pass", return_value=(unread, "")) as member:
            result = self.run_sample(run, NOW)
        self.assertEqual(member.call_count, 1)
        (batch, *_) = [call for call in run.batches() if "members:" not in call["query"]]
        self.assertEqual(sorted(name[2:] for name in batch["variables"] if name.startswith("q_")), ["assigned", "mentioned", "mine", "review"])
        self.assertFalse([value for name, value in batch["variables"].items() if name.startswith("q_") and "user:" in value])
        self.assertEqual([row["url"] for row in result["prs"]], [FORK_PR, CORE_PR])
        self.assertEqual([row["url"] for row in result["issues"]], [CORE_ISSUE, SKILLS_ISSUE])
        self.assertEqual((result["owners"], result["scope"], result["sources"]), (["infinito-nexus", "kevinveenbirkenbach"], "all", {"waits": True, "admin_issues": False, "open_prs": False, "created": False}))

    def test_switching_a_source_off_removes_its_items_at_the_next_sample(self):
        write_settings(self.settings, ALL_ON)
        self.run_sample(Recorded(0, ""), NOW)
        write_settings(self.settings, {**ALL_ON, "admin_issues": False, "open_prs": False, "created": False})
        run = Recorded(0, "")
        result = self.run_sample(run, NOW + 300)
        self.assertEqual(len(run.batches()), 1)
        self.assertNotIn(SKILLS_PR, self.by_url(result))
        self.assertNotIn(GUI_ISSUE, self.by_url(result))
        self.assertEqual(self.by_url(result)[CORE_PR]["sources"], ["waits"])
        write_settings(self.settings, {**ALL_ON, "waits": False})
        result = self.run_sample(Recorded(0, ""), NOW + 600)
        self.assertEqual(sorted(self.by_url(result)), sorted([CORE_PR, FORK_PR, SKILLS_PR, CORE_ISSUE, GUI_ISSUE]))
        self.assertTrue(all(not row["waits"] for row in result["prs"] + result["issues"]))

    def test_invalid_settings_fall_back_to_the_defaults_and_never_reach_the_query(self):
        for broken in ({**ALL_ON, "owners": ["evil user:x"]}, {**ALL_ON, "owners": []}, {**ALL_ON, "owners": ["a", "A"]}, {**ALL_ON, "waits": "yes"}, {**ALL_ON, "extra": 1}):
            with self.subTest(broken=broken):
                write_settings(self.settings, broken)
                self.assertEqual(sampler.chosen(self.settings), sampler.github_sources.HOST_DEFAULTS)
        self.settings.write_text("{not json", encoding="utf-8")
        self.assertEqual(sampler.chosen(self.settings), sampler.github_sources.HOST_DEFAULTS)
        write_settings(self.settings, {**ALL_ON, "owners": ["someone"]})
        self.assertEqual(sampler.chosen(self.settings)["owners"], ["someone"])

    def test_the_hub_settings_never_pick_the_owners(self):
        hub_settings = self.root / "state" / "hub-settings.json"
        hub_settings.write_text(json.dumps({"github": {**ALL_ON, "owners": ["evil"]}}), encoding="utf-8")
        self.assertEqual(sampler.chosen(hub_settings), sampler.github_sources.HOST_DEFAULTS)
        write_settings(self.settings, {**ALL_ON, "owners": ["someone"]})
        run = Recorded(0, "")
        self.run_sample(run, NOW)
        self.assertNotIn("user:evil", json.dumps(run.batches()))
        steered = Recorded(0, "")
        with unittest.mock.patch.object(sampler, "chosen", lambda _path: json.loads(hub_settings.read_text(encoding="utf-8"))["github"]):
            self.run_sample(steered, NOW + sampler.FULL_SECONDS)
        self.assertIn("user:evil", json.dumps(steered.batches()))

    def test_the_operator_row_writes_the_host_file_with_mode_0600(self):
        target = self.root / "config" / "github-sources.json"
        command = sampler.github_sources.command({**sampler.github_sources.HOST_DEFAULTS, "open_prs": True})
        self.assertIn("--owners infinito-nexus kevinveenbirkenbach --on waits open_prs", command)
        done = subprocess.run([sys.executable, str(SAMPLER.with_name("github_owners.py")), "--file", str(target), "--owners", "someone", "--on", "created"], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(sampler.chosen(target), {"owners": ["someone"], "waits": False, "admin_issues": False, "open_prs": False, "created": True, "scope": "all"})
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        refused = subprocess.run([sys.executable, str(SAMPLER.with_name("github_owners.py")), "--file", str(target), "--owners", "user:evil"], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(refused.returncode, 2)
        self.assertEqual(sampler.chosen(target)["owners"], ["someone"])


class TestConditional(SamplerCase):
    def test_a_quiet_probe_keeps_the_items_without_a_search_and_an_update_samples_again(self):
        write_settings(self.settings, ALL_ON)
        first = self.run_sample(Recorded(0, ""), NOW)
        quiet = Recorded(0, "")
        kept = self.run_sample(quiet, NOW + 300)
        self.assertEqual((len(quiet.probes()), len(quiet.batches())), (1, 0))
        self.assertEqual((kept["prs"], kept["issues"], kept["t"], kept["checked"]), (first["prs"], first["issues"], NOW, NOW + 300))
        self.assertIn("updated:>=", quiet.probes()[0]["variables"]["q_p0"])
        busy = Recorded(1, "")
        again = self.run_sample(busy, NOW + 600)
        self.assertEqual((len(busy.probes()), len(busy.batches()), again["t"]), (1, 2, NOW + 600))

    def test_a_sample_older_than_full_seconds_is_redone_without_a_probe(self):
        write_settings(self.settings, ALL_ON)
        self.run_sample(Recorded(0, ""), NOW)
        late = Recorded(0, "")
        self.run_sample(late, NOW + sampler.FULL_SECONDS)
        self.assertEqual((len(late.probes()), len(late.batches())), (0, 2))


class TestRateBudget(SamplerCase):
    def spend(self, spent: int, window: str) -> None:
        (self.out / sampler.STATE).write_text(json.dumps({"window": window, "spent": spent, "limit": 5000, "full_cost": 6}), encoding="utf-8")

    def test_the_sampler_stops_before_its_spend_would_cross_ten_percent_of_the_hourly_limit(self):
        write_settings(self.settings, ALL_ON)
        first = self.run_sample(Recorded(0, ""), NOW)
        self.assertEqual({key: first["rate"][key] for key in ("limit", "remaining", "cost", "spent", "budget")}, {"limit": 5000, "remaining": 4880, "cost": 3, "spent": 9, "budget": 500})
        self.spend(495, "2099-01-01T00:00:00Z")
        blocked = Recorded(0, "")
        result = self.run_sample(blocked, NOW + sampler.FULL_SECONDS)
        self.assertEqual((blocked.calls, result["skipped"], result["prs"], result["t"]), ([], "rate budget", first["prs"], NOW))

    def test_spend_within_the_budget_or_from_a_passed_window_still_samples(self):
        write_settings(self.settings, ALL_ON)
        for spent, window in ((490, "2099-01-01T00:00:00Z"), (500, "2000-01-01T00:00:00Z")):
            with self.subTest(spent=spent, window=window):
                (self.out / sampler.OUTPUT).unlink(missing_ok=True)
                self.spend(spent, window)
                run = Recorded(0, "")
                result = self.run_sample(run, NOW)
                self.assertEqual((len(run.batches()), result["skipped"]), (2, ""))
                stored = json.loads((self.out / sampler.STATE).read_text(encoding="utf-8"))
                self.assertEqual((stored["window"], stored["spent"]), ("2099-01-01T00:00:00Z", (spent if window.startswith("2099") else 0) + 9))

    def test_a_probe_past_the_budget_is_skipped_too(self):
        write_settings(self.settings, ALL_ON)
        self.run_sample(Recorded(0, ""), NOW)
        self.spend(500, "2099-01-01T00:00:00Z")
        run = Recorded(0, "")
        result = self.run_sample(run, NOW + 300)
        self.assertEqual((run.calls, result["skipped"]), ([], "rate budget"))


class TestFailures(SamplerCase):
    def test_a_failed_request_keeps_the_items_and_records_the_error(self):
        write_settings(self.settings, ALL_ON)
        first = self.run_sample(Recorded(0, ""), NOW)
        result = self.run_sample(Recorded(0, "gh: To get started with GitHub CLI, please run:  gh auth login"), NOW + sampler.FULL_SECONDS)
        self.assertEqual((result["prs"], result["issues"], result["t"], result["checked"]), (first["prs"], first["issues"], NOW, NOW + sampler.FULL_SECONDS))
        self.assertIn("gh auth login", result["error"])

    def test_a_first_failed_run_writes_an_empty_inbox_with_the_error(self):
        result = self.run_sample(Recorded(0, "gh not found"), NOW)
        self.assertEqual((result["prs"], result["issues"], result["t"], result["error"]), ([], [], None, "gh not found"))

    def test_graphql_errors_beside_data_are_kept_as_the_error(self):
        body = sampler.batch([("review", "is:open", None)])
        response = {**answer(body, fixture("searches.json"), fixture("nodes.json"), 0), "errors": [{"message": "Something went wrong while executing your query."}]}
        self.assertEqual(sampler.errors_of(response), "Something went wrong while executing your query.")


class TestSplitPasses(SamplerCase):
    def test_the_search_pass_asks_ids_only_and_the_detail_pass_batches_the_fields(self):
        write_settings(self.settings, ALL_ON)
        run = Recorded(0, "")
        self.run_sample(run, NOW)
        searched, detailed = run.batches(), run.details()
        self.assertTrue(all("...Pr" not in call["query"] and "latestReviews" not in call["query"] for call in searched))
        self.assertEqual([sorted(call["variables"]["ids"]) for call in detailed], [sorted(["core_review", "fork_mine", "skills_mine_quiet", "core_assigned", "skills_mention_write", "broken", "gui_admin"])])
        self.assertTrue(all(len(call["variables"]["ids"]) <= sampler.DETAIL_BATCH for call in detailed))

    def test_a_502_is_retried_once_with_each_half_before_the_error_is_recorded(self):
        write_settings(self.settings, ALL_ON)
        whole_run = self.run_sample(Recorded(0, ""), NOW)
        (self.out / sampler.OUTPUT).unlink()
        flaky = Flaky(0, 4)
        halved = self.run_sample(flaky, NOW)
        self.assertEqual((halved["prs"], halved["issues"], halved["error"]), (whole_run["prs"], whole_run["issues"], ""))
        self.assertEqual([parts(call) for call in flaky.batches()], [7, 3, 4, 1])
        self.assertEqual([parts(call) for call in flaky.details()], [7, 3, 4])
        broken = Flaky(0, 1)
        result = self.run_sample(broken, NOW + sampler.FULL_SECONDS)
        self.assertEqual((result["error"], result["prs"], result["t"]), ("gh: HTTP 502", whole_run["prs"], NOW))
        self.assertEqual([parts(call) for call in broken.calls], [7, 3])

    def test_a_request_that_fails_otherwise_is_not_retried(self):
        write_settings(self.settings, ALL_ON)
        run = Recorded(0, "gh: HTTP 401: Bad credentials")
        result = self.run_sample(run, NOW)
        self.assertEqual((len(run.calls), result["error"]), (1, "gh: HTTP 401: Bad credentials"))


class TestStubGh(SamplerCase):
    def test_the_cli_runs_gh_api_graphql_with_the_operators_login_and_no_token_of_its_own(self):
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        stub = bin_dir / "gh"
        stub.write_text(STUB_GH.format(python=sys.executable, tests=str(FIXTURES.parents[1])), encoding="utf-8")
        stub.chmod(0o755)
        record = self.root / "record.jsonl"
        write_settings(self.settings, ALL_ON)
        env = {key: value for key, value in os.environ.items() if key not in ("GH_TOKEN", "GITHUB_TOKEN")}
        env = {**env, "PATH": str(bin_dir), "STUB_RECORD": str(record)}
        done = subprocess.run([sys.executable, str(SAMPLER), "--out", str(self.out), "--sources", str(self.settings)], env=env, capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        calls = [json.loads(line) for line in record.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([call["argv"] for call in calls], [["api", "graphql", "--input", "-"]] * 3)
        self.assertEqual({(tuple(call["token"]), call["prompt"]) for call in calls}, {((), "1")})
        written = json.loads((self.out / sampler.OUTPUT).read_text(encoding="utf-8"))
        self.assertEqual(len(written["prs"] + written["issues"]), 6)
        self.assertEqual(sorted(path.name for path in self.out.iterdir()), sorted([sampler.OUTPUT, sampler.STATE, sampler.github_belts.OUTPUT]))

    def test_the_sampler_never_reads_or_passes_a_token(self):
        source = SAMPLER.read_text(encoding="utf-8")
        for needle in ("GH_TOKEN", "GITHUB_TOKEN", "hosts.yml", "auth token", "Authorization"):
            with self.subTest(needle=needle):
                self.assertNotIn(needle, source)


if __name__ == "__main__":
    unittest.main()
