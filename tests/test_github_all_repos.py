"""Exercise requirement 144: the sampler reads every repository the operator touches, splits long repository lists
across searches, logs changes as Stream events and acts on every sampled repository."""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from github_fake import (
    CORE_ISSUE,
    MEMBER_PR,
    MEMBERS,
    OWNERS,
    SKILLS_PR,
    THIRD_ISSUE,
    THIRD_PR,
    FakeGitHub,
    issue,
    world,
)
from github_support import sampler
from hub_case import HubCase
from kvb_orchestrator import github

github_sources = sampler.github_sources
NOW = 1_800_000_000
SCOPE = github_sources.SCOPE


def config(**changes) -> dict:
    return {**github_sources.HOST_DEFAULTS, "owners": OWNERS, **changes}


class SampleCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "kept" / "github"
        self.out.mkdir(parents=True)
        self.sources = self.root / "github-sources.json"

    def run_sample(self, host: dict, fake: FakeGitHub, now: int) -> dict:
        self.sources.write_text(json.dumps(host), encoding="utf-8")
        return sampler.sample(self.out, self.sources, fake, now)

    @staticmethod
    def urls(result: dict) -> set[str]:
        return {row["url"] for row in result["prs"] + result["issues"]}


class TestQueryBuilding(unittest.TestCase):
    def test_scope_all_searches_the_operator_across_github_and_the_repository_wide_sources_per_repository(self):
        repos = {"guild/shared": "WRITE", "acme/widget": "READ", "kevinveenbirkenbach/skills": "ADMIN"}
        plan = {alias: query for alias, _, _, _, query in sampler.searches(config(open_prs=True, admin_issues=True), repos)}
        self.assertEqual(plan["review"], "is:open is:pr review-requested:@me archived:false")
        self.assertEqual(plan["prs_0"], "is:open is:pr user:infinito-nexus user:kevinveenbirkenbach repo:acme/widget repo:guild/shared archived:false")
        self.assertEqual(plan["admin_0"], "is:open is:issue user:infinito-nexus user:kevinveenbirkenbach archived:false")
        self.assertFalse([query for alias, query in plan.items() if not alias.startswith(("prs", "admin")) and ("user:" in query or "repo:" in query)])

    def test_scope_owners_limits_every_search_to_the_owners_as_before(self):
        plan = sampler.searches(config(open_prs=True, **{SCOPE: "owners"}), {"acme/widget": "READ"})
        self.assertEqual([alias for alias, *_ in plan], ["review", "assigned", "mentioned", "mine", "prs"])
        self.assertTrue(all(query.endswith("user:infinito-nexus user:kevinveenbirkenbach archived:false") and "repo:" not in query for *_, query in plan))
        self.assertEqual(sampler.probe_queries(config(**{SCOPE: "owners"}), {}), ["user:infinito-nexus user:kevinveenbirkenbach"])

    def test_the_probe_covers_the_operator_and_the_scope_chunks_of_scope_all_and_of_a_repository_wide_source(self):
        chunk = "user:infinito-nexus user:kevinveenbirkenbach repo:acme/widget"
        self.assertEqual(sampler.probe_queries(config(), {"acme/widget": "READ"}), [*sampler.PROBES, chunk])
        self.assertEqual(sampler.probe_queries(config(**{SCOPE: "owned"}), {"acme/widget": "READ"}), list(sampler.PROBES))
        self.assertEqual(sampler.probe_queries(config(open_prs=True, **{SCOPE: "owned"}), {"acme/widget": "READ"}), [*sampler.PROBES, chunk])
        found = sampler.probe_queries(config(open_prs=True), {"acme/widget": "READ"})
        self.assertEqual(found, [*sampler.PROBES, "user:infinito-nexus user:kevinveenbirkenbach repo:acme/widget"])
        body = sampler.probe(found, NOW)
        self.assertEqual(sorted(body["variables"]), ["q_p0", "q_p1", "q_p2"])
        self.assertTrue(all("updated:>=" in value for value in body["variables"].values()))

    def test_a_long_repository_list_is_split_into_searches_under_the_length_limit(self):
        repos = {f"org-{index:03}/repository-with-a-long-name-{index:03}": "WRITE" for index in range(60)}
        plan = sampler.searches(config(open_prs=True), repos)
        wide = [(alias, query) for alias, name, *_, query in plan if name == "prs"]
        self.assertGreater(len(wide), 5)
        self.assertTrue(all(len(query) <= sampler.SEARCH_LIMIT for _, query in wide), max(len(query) for _, query in wide))
        terms = [term for _, query in wide for term in query.split() if term.startswith(("repo:", "user:"))]
        self.assertEqual(sorted(terms), sorted([*(f"user:{owner}" for owner in OWNERS), *(f"repo:{repo}" for repo in repos)]))
        self.assertEqual([alias for alias, _ in wide], [f"prs_{index}" for index in range(len(wide))])

    def test_packing_keeps_order_and_puts_an_overlong_term_alone(self):
        self.assertEqual(sampler.packed(["aa", "bb", "cc"], 5), ["aa bb", "cc"])
        self.assertEqual(sampler.packed(["a" * 9, "b"], 5), ["a" * 9, "b"])
        self.assertEqual(sampler.packed([], 5), [])

    def test_the_host_file_takes_a_scope_and_refuses_an_unknown_one(self):
        for scope in github_sources.SCOPES:
            self.assertEqual(github_sources.host_problem(config(**{SCOPE: scope})), "")
        legacy = {key: value for key, value in config().items() if key != SCOPE}
        self.assertEqual((github_sources.host_problem(legacy), github_sources.scoped(legacy)[SCOPE]), ("", "all"))
        self.assertIn("scope must be one of", github_sources.host_problem(config(**{SCOPE: "everything"})))
        self.assertTrue(github_sources.command(config(**{SCOPE: "owned"})).endswith("--scope owned"))


class TestScope(SampleCase):
    def test_with_default_settings_the_third_owners_pr_and_the_member_repository_are_read(self):
        fake = FakeGitHub(world(), MEMBERS)
        result = self.run_sample(config(), fake, NOW)
        self.assertEqual(self.urls(result), {THIRD_PR, MEMBER_PR, CORE_ISSUE, SKILLS_PR})
        self.assertEqual((result[SCOPE], result["cut"]), ("all", []))
        self.assertEqual(next(row for row in result["prs"] if row["url"] == MEMBER_PR)["sources"], ["member"])
        self.assertIn("is:open user:infinito-nexus user:kevinveenbirkenbach repo:guild/shared archived:false", fake.searched().values())
        self.assertNotIn("involved: search(", json.dumps(fake.scope_calls()))

    def test_negative_control_scope_owned_with_default_settings_does_not_read_the_member_repository(self):
        fake = FakeGitHub(world(), MEMBERS)
        result = self.run_sample(config(**{SCOPE: "owned"}), fake, NOW)
        self.assertEqual(self.urls(result), {CORE_ISSUE, SKILLS_PR})
        self.assertEqual(fake.scope_calls(), [])
        self.assertFalse([alias for alias in fake.searched() if alias.startswith("member")])

    def test_the_rate_budget_cuts_the_oldest_member_repositories_first_and_keeps_the_sample(self):
        members = [("guild/shared", "WRITE"), *((f"org-{index:03}/repository-with-a-long-name-{index:03}", "WRITE") for index in range(200))]
        roomy = self.run_sample(config(), FakeGitHub(world(), members), NOW)
        (self.out / sampler.OUTPUT).unlink()
        (self.out / sampler.STATE).write_text(json.dumps({"window": "2099-01-01T00:00:00Z", "spent": 494, "limit": 5000, "full_cost": 3}), encoding="utf-8")
        with unittest.mock.patch("sys.stderr") as stderr:
            tight = self.run_sample(config(), FakeGitHub(world(), members), NOW)
        self.assertEqual(roomy["cut"], [])
        names = [name for name, _ in members]
        self.assertTrue(tight["cut"], tight)
        self.assertEqual(tight["cut"], names[len(names) - len(tight["cut"]) :])
        self.assertIn(MEMBER_PR, self.urls(tight))
        self.assertEqual((tight["t"], tight["skipped"]), (NOW, ""))
        self.assertIn("rate budget cut", "".join(str(call) for call in stderr.write.call_args_list))
        stored = json.loads((self.out / sampler.STATE).read_text(encoding="utf-8"))
        self.assertLessEqual(stored["spent"], 500)

    def test_a_member_repository_without_own_items_is_read_once_open_prs_is_on(self):
        fake = FakeGitHub(world(), MEMBERS)
        result = self.run_sample(config(open_prs=True), fake, NOW)
        self.assertEqual(self.urls(result), {THIRD_PR, MEMBER_PR, CORE_ISSUE, SKILLS_PR})
        self.assertEqual(result["repos"], {"acme/widget": "READ", "guild/shared": "WRITE", "infinito-nexus/core": "ADMIN", "kevinveenbirkenbach/skills": "ADMIN"})
        self.assertIn("repo:guild/shared", fake.searched()["prs_0"])
        self.assertIn("repo:acme/widget", fake.searched()["prs_0"])

    def test_scope_owned_drops_the_third_owner_and_the_member_repository(self):
        fake = FakeGitHub(world(), MEMBERS)
        result = self.run_sample(config(open_prs=True, **{SCOPE: "owned"}), fake, NOW)
        self.assertEqual(self.urls(result), {CORE_ISSUE, SKILLS_PR})
        self.assertNotIn("guild/shared", result["repos"])
        self.assertNotIn("involved: search(", json.dumps(fake.scope_calls()))

    def test_negative_control_with_the_owner_filter_forced_the_third_owner_and_member_items_are_gone(self):
        fake = FakeGitHub(world(), MEMBERS)
        result = self.run_sample(config(open_prs=True, **{SCOPE: "owners"}), fake, NOW)
        self.assertEqual(self.urls(result), {CORE_ISSUE, SKILLS_PR})
        self.assertTrue(all("user:infinito-nexus user:kevinveenbirkenbach" in query for query in fake.searched().values()))
        with unittest.mock.patch.object(sampler, "wide", return_value=False), unittest.mock.patch.object(sampler, "in_scope", lambda host, entry: sampler.owner_of(entry["repo"]) in OWNERS):
            forced = self.run_sample(config(open_prs=True), FakeGitHub(world(), MEMBERS), NOW + sampler.FULL_SECONDS)
        self.assertNotIn(THIRD_PR, self.urls(forced))

    def test_searches_go_out_at_most_search_batch_per_request(self):
        members = [(f"org-{index:03}/repository-with-a-long-name-{index:03}", "WRITE") for index in range(200)]
        fake = FakeGitHub(world(), members)
        self.run_sample(config(open_prs=True, created=True), fake, NOW)
        per_request = fake.searches_per_request()
        self.assertGreater(len(per_request), 1)
        self.assertTrue(all(count <= sampler.SEARCH_BATCH for count in per_request), per_request)
        self.assertTrue(all(len(query) <= sampler.SEARCH_LIMIT for query in fake.searched().values()))

    def test_a_quiet_probe_of_every_scope_chunk_keeps_the_sample(self):
        fake = FakeGitHub(world(), MEMBERS)
        first = self.run_sample(config(open_prs=True), fake, NOW)
        quiet = FakeGitHub(world(), MEMBERS)
        kept = self.run_sample(config(open_prs=True), quiet, NOW + 300)
        self.assertEqual(len(quiet.calls), 1)
        self.assertEqual(sorted(quiet.calls[0]["variables"]), ["q_p0", "q_p1", "q_p2"])
        self.assertEqual((kept["t"], kept["prs"]), (first["t"], first["prs"]))


def changed_world() -> dict[str, dict]:
    """Returns:
        world() a while later: erin approved the third owner's PR, the
        member PR was merged, the infinito-nexus issue was updated and a new
        issue of the third owner is assigned to ME.
    """
    nodes = copy.deepcopy(world())
    third = nodes["third_pr"]
    third["latestReviews"]["nodes"].append({"author": {"login": "erin"}, "state": "APPROVED", "submittedAt": "2026-11-26T08:00:00Z"})
    third["updatedAt"] = "2026-11-26T08:00:00Z"
    nodes["member_pr"].update(state="MERGED", updatedAt="2026-11-26T09:00:00Z")
    nodes["core_issue"]["updatedAt"] = "2026-11-26T10:00:00Z"
    nodes["third_issue"] = issue("third_issue", "acme/widget", "READ", 6, "frank", "2026-11-26T11:00:00Z", ["kevinveenbirkenbach"])
    return nodes


class TestEvents(SampleCase):
    def sampled_twice(self) -> dict:
        self.run_sample(config(open_prs=True), FakeGitHub(world(), MEMBERS), NOW)
        return self.run_sample(config(open_prs=True), FakeGitHub(changed_world(), MEMBERS), NOW + sampler.FULL_SECONDS)

    def test_the_first_sample_is_the_baseline_and_logs_no_event(self):
        self.assertEqual(self.run_sample(config(open_prs=True), FakeGitHub(world(), MEMBERS), NOW)["events"], [])

    def test_a_review_a_merge_an_update_and_a_new_issue_of_three_owners_become_events(self):
        result = self.sampled_twice()
        found = {(row["event"], row["url"], row["actor"]) for row in result["events"]}
        self.assertEqual(found, {("review", THIRD_PR, "erin"), ("merged", MEMBER_PR, "carol"), ("updated", CORE_ISSUE, "alice"), ("new", THIRD_ISSUE, "frank")})
        self.assertEqual(sorted({row["repo"].split("/")[0] for row in result["events"]}), ["acme", "guild", "infinito-nexus"])
        updated = {THIRD_PR: "2026-11-26T08:00:00Z", MEMBER_PR: "2026-11-26T09:00:00Z", CORE_ISSUE: "2026-11-26T10:00:00Z", THIRD_ISSUE: "2026-11-26T11:00:00Z"}
        self.assertEqual(sorted(row["id"] for row in result["events"]), sorted(f"{url}@{stamp}" for url, stamp in updated.items()))

    def test_an_unchanged_sample_adds_no_duplicate(self):
        first = self.sampled_twice()
        again = self.run_sample(config(open_prs=True), FakeGitHub(changed_world(), MEMBERS), NOW + 2 * sampler.FULL_SECONDS)
        self.assertEqual(again["events"], first["events"])

    def test_a_scope_switch_starts_a_new_baseline_without_events(self):
        self.run_sample(config(open_prs=True), FakeGitHub(world(), MEMBERS), NOW)
        switched = self.run_sample(config(open_prs=True, **{SCOPE: "owned"}), FakeGitHub(changed_world(), MEMBERS), NOW + 60)
        self.assertEqual(switched["events"], [])

    def test_the_event_log_keeps_the_last_limit(self):
        kept = [{"id": f"e{index}"} for index in range(sampler.EVENTS_LIMIT)]
        logged = sampler.logged(kept, [{"id": "new"}, {"id": "e3"}])
        self.assertEqual((len(logged), logged[-1]["id"], logged[0]["id"]), (sampler.EVENTS_LIMIT, "new", "e1"))


class TestHubAndStream(HubCase):
    def test_stubbed_items_of_three_owners_reach_the_hub_and_the_stream(self):
        folder = self.kept / github.GITHUB
        folder.mkdir(parents=True, exist_ok=True)
        sources = self.kept.parent / "github-sources.json"
        sources.write_text(json.dumps(config(open_prs=True)), encoding="utf-8")
        sampler.sample(folder, sources, FakeGitHub(world(), MEMBERS), NOW)
        sampler.sample(folder, sources, FakeGitHub(changed_world(), MEMBERS), NOW + sampler.FULL_SECONDS)
        status, _, body = self.get("/api/github")
        self.assertEqual(status, 200, body)
        view = json.loads(body)
        self.assertEqual(sorted({row["repo"].split("/")[0] for row in view["prs"] + view["issues"]}), ["acme", "infinito-nexus", "kevinveenbirkenbach"])
        self.assertEqual(view["host"]["scope"], "all")
        status, _, body = self.get("/api/events?from=0&kinds=github")
        self.assertEqual(status, 200, body)
        events = json.loads(body)["events"]
        self.assertEqual({(row["kind"], row["part"], row["ref"]["owner"]) for row in events}, {("github", "review", "acme"), ("github", "new", "acme"), ("github", "merged", "guild"), ("github", "updated", "infinito-nexus")})
        merged = next(row for row in events if row["part"] == "merged")
        self.assertEqual((merged["title"], merged["ref"]["url"], merged["id"]), ("PR guild/shared#9 merged", MEMBER_PR, f"github:{MEMBER_PR}@2026-11-26T09:00:00Z"))
        status, _, body = self.get("/api/events?from=0&view=arbeit")
        self.assertEqual(len([row for row in json.loads(body)["events"] if row["kind"] == "github"]), 4)

    def test_negative_control_a_doctored_event_never_reaches_the_stream(self):
        folder = self.kept / github.GITHUB
        folder.mkdir(parents=True, exist_ok=True)
        good = {"id": "x@1", "ts": 1_700_000_000, "event": "new", "kind": "pr", "repo": "a/b", "number": 1, "title": "t", "url": "https://github.com/a/b/pull/1", "actor": "z", "state": "OPEN"}
        bad = [{**good, "url": "https://evil.example/x"}, {**good, "event": "deleted"}, {**good, "kind": "discussion"}, {**good, "ts": "soon"}, {**good, "number": True}, {**good, "repo": "nobody"}]
        (folder / github.GITHUB_FILE).write_text(json.dumps({"version": 1, "events": [good, *bad, "junk"]}), encoding="utf-8")
        status, _, body = self.get("/api/events?from=0&kinds=github")
        self.assertEqual(status, 200, body)
        self.assertEqual([row["id"] for row in json.loads(body)["events"]], ["github:x@1"])


if __name__ == "__main__":
    unittest.main()
