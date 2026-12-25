from __future__ import annotations

import json
import tempfile
import time
import types
import unittest
from pathlib import Path

from github_fake import MEMBERS, OWNERS, FakeGitHub, world
from github_support import sampler
from hub_support import iso
from kvb_orchestrator import harbour_mail, harbour_release
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.github import GITHUB_FILE
from kvb_orchestrator.jobs import CLI_FIELD
from kvb_orchestrator.register import REGISTER

T = 1_700_000_000
NOW = 1_800_000_000
SKILLS = "kevinveenbirkenbach/skills"
CORE = "infinito-nexus/core"


class Keys:
    def key(self, name: str, ts: float) -> str:
        return f"s-{name.lower()}"


def branch(head: float, rollup: str | None, tags: list[tuple[str, float, bool]], commits: list[float]) -> dict:
    """Args:
        head: the default branch head's commit time.
        rollup: its statusCheckRollup state, None for none.
        tags: (name, time, annotated) of each tag, newest commit first.
        commits: the commit times of the default branch, newest first.

    Returns:
        The defaultBranchRef and refs fields of a member node as GitHub
        answers github_ci.FIELDS.
    """
    return {
        "defaultBranchRef": {"target": {"committedDate": iso(head), "statusCheckRollup": {"state": rollup} if rollup else None, "history": {"nodes": [{"committedDate": iso(at)} for at in commits]}}},
        "refs": {"nodes": [{"name": name, "target": {"tagger": {"date": iso(at)}} if annotated else {"committedDate": iso(at)}} for name, at, annotated in tags]},
    }


SHIPPED = [("latest", NOW - 100, False), ("stable", NOW - 50, True), ("v1.2.0", NOW - 500, True), ("1.1.0", NOW - 900, False), ("v0.9.0", NOW - 2000, False)]


class TestSamplerFacts(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out, self.sources = Path(folder.name) / "github", Path(folder.name) / "github-sources.json"
        self.out.mkdir()
        self.scoped("all")

    def scoped(self, scope: str) -> None:
        self.sources.write_text(json.dumps({**sampler.github_sources.HOST_DEFAULTS, "owners": OWNERS, sampler.github_sources.SCOPE: scope}), encoding="utf-8")

    def sample(self, run, now: float) -> dict:
        sampler.sample(self.out, self.sources, run, now)
        return json.loads((self.out / sampler.OUTPUT).read_text(encoding="utf-8"))

    @staticmethod
    def fake(tags: list[tuple[str, float, bool]]) -> FakeGitHub:
        return FakeGitHub(world(), MEMBERS, {SKILLS: branch(NOW, "FAILURE", tags, [NOW, NOW - 50, NOW - 1000]), CORE: branch(NOW - 3600, None, [], [])})

    def test_the_scope_query_carries_each_members_ci_head_version_tags_and_commits_and_a_floating_tag_never_counts(self):
        first = self.sample(self.fake(SHIPPED), NOW)["ci"]
        self.assertEqual(first, {
            SKILLS: {"state": "red", "ts": NOW, "tags": [[NOW - 2000, "0.9.0"], [NOW - 900, "1.1.0"], [NOW - 500, "1.2.0"]], "merged": [NOW - 1000, NOW - 50, NOW]},
            CORE: {"state": None, "ts": NOW - 3600, "tags": [], "merged": []},
        })
        again = self.sample(self.fake([("v1.3.0", NOW + 100, True), *SHIPPED]), NOW + sampler.FULL_SECONDS)["ci"]
        self.assertEqual(again[SKILLS]["tags"], [[NOW - 900, "1.1.0"], [NOW - 500, "1.2.0"], [NOW + 100, "1.3.0"]])

    def test_without_the_scope_pass_no_member_has_facts(self):
        self.scoped("owners")
        self.assertEqual(self.sample(self.fake(SHIPPED), NOW)["ci"], {})

    def test_a_failed_sample_keeps_the_last_facts_and_the_hub_answers_none_of_them(self):
        first = self.sample(self.fake(SHIPPED), NOW)
        self.assertEqual(set(harbour_release.answered(self.out, NOW + 1)), {SKILLS, CORE})
        failed = self.sample(lambda body: (None, "gh: HTTP 502"), NOW + sampler.FULL_SECONDS)
        self.assertEqual((failed["ci"], failed["t"], bool(failed["error"])), (first["ci"], NOW, True))
        self.assertEqual(harbour_release.answered(self.out, NOW + sampler.FULL_SECONDS + 1), {})

    def test_a_stored_ci_map_keeps_only_entries_the_sampler_could_have_written(self):
        good = {"state": "green", "ts": 5, "tags": [[4, "1.0.0"]], "merged": [3]}
        raw = {
            "a/b": good, "c/d": {**good, "state": None, "tags": [], "merged": []}, "e/f": {"state": "green", "ts": 5}, "g/h": {**good, "ts": 1.5}, "i/j": {**good, "ts": 10**11},
            "k/l": {**good, "tags": [[4, "latest"]]}, "m/n": {**good, "state": "SUCCESS"}, "no name": good, "o/p": None,
        }
        self.assertEqual(sampler.github_ci.stored(raw, sampler.REPO_NAME), {"a/b": good, "c/d": {**good, "state": None, "tags": [], "merged": []}})


class TestHarbourReleases(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.github = self.root / "github"
        self.github.mkdir()
        self.feature = "/worktrees/alpha-feature"
        repos = [
            {"name": "github.com/me/alpha", "path": "/repos/alpha", "branches": [{"name": "feature", "worktrees": [{"path": self.feature}]}], "detached": []},
            {"name": "github.com/me/beta", "path": "/repos/beta", "branches": [], "detached": []},
            {"name": "github.com/me/gamma", "path": "/repos/gamma", "branches": [], "detached": []},
            {"name": "gitlab.com/me/delta", "path": "/repos/delta", "branches": [], "detached": []},
        ]
        self.tree = types.SimpleNamespace(file=self.root / "branch-tree.json", get=lambda: {"repos": repos})
        release, queued = {"title": "pkgmgr release patch", "workdir": "/repos/alpha", "status": "queued", "start": iso(T + 100)}, iso(T + 100)
        (self.root / REGISTER).write_text(json.dumps({
            "operator/release-alpha": {**release, "workdir": self.feature, "status": "done", "updated": iso(T + 700)},
            "operator/release-alpha-cli": {**release, CLI_FIELD: {"state": "running", "started": iso(T + 800), "source": "cli"}},
            "operator/release-alpha-hub": release,
            "operator/release-alpha-waiting": {**release, CLI_FIELD: {"state": "queued", "started": queued, "source": "cli"}},
            "operator/release-alpha-never": release,
            "operator/test-alpha": {**release, "title": "make test", "status": "done", "updated": iso(T + 600)},
            "work/release-alpha": {**release, "status": "done", "updated": iso(T + 650)},
            "operator/release-elsewhere": {**release, "workdir": "/elsewhere", "status": "done", "updated": iso(T + 660)},
            "operator/release-alpha-failed": release,
        }), encoding="utf-8")
        self.jobs = [
            {"task": "operator/release-alpha-hub", "started": T + 950.0, "status": "done"}, {"task": "operator/release-alpha-hub", "started": T + 900.0, "status": "running"},
            {"task": "operator/release-alpha-never", "started": None, "status": "running"}, {"task": "operator/release-alpha-failed", "started": T + 850.0, "status": "failed"},
        ]
        self.history = [
            {"kind": "gate", "workdir": self.feature, "end": T + 400, "exit": 0},
            {"kind": "test-unit", "workdir": "/repos/alpha", "end": T + 500, "exit": 2},
            {"kind": "deploy", "workdir": self.feature, "end": T + 450, "exit": 0},
            {"kind": "gate", "workdir": "/elsewhere", "end": T + 600, "exit": 0},
        ]
        self.facts = {
            "Me/Alpha": {"state": None, "ts": T + 1000, "tags": [[T + 200, "0.2.0"]], "merged": [T + 300, T + 1000]},
            "me/beta": {"state": None, "ts": T, "tags": [["soon", "1.0.0"]], "merged": []},
        }
        self.fresh = self.sampled(self.facts, time.time() - 10)

    @staticmethod
    def sampled(facts: dict, t: float, checked: float | None = None, error: str = "", skipped: str = "") -> str:
        return json.dumps({"t": t, "checked": t if checked is None else checked, "error": error, "skipped": skipped, "ci": facts})

    def found(self, text: str) -> dict:
        (self.github / GITHUB_FILE).write_text(text, encoding="utf-8")
        return harbour_release.releases(self.tree, self.root, self.history, self.jobs, self.github)

    def test_the_samplers_facts_give_a_repository_its_ship_and_a_broken_unanswered_or_other_host_one_is_unknown(self):
        self.assertEqual(self.found(self.fresh), {"github.com/me/alpha": {
            "merged": [T + 300.0, T + 1000.0], "changelog": [T + 700.0, T + 800.0, T + 900.0], "gates": [[T + 400.0, True], [T + 500.0, False]], "deploys": [[T + 450.0, True]],
            "ci": None, "tags": [[T + 200.0, "0.2.0"]], "dependabot": 0,
        }, "github.com/me/beta": None, "github.com/me/gamma": None, "gitlab.com/me/delta": None})

    def test_the_queue_history_is_read_once_per_call_and_a_run_belongs_to_each_home_holding_its_workdir(self):
        reads = []

        class Counted(list):
            def __iter__(self):
                reads.append(1)
                return super().__iter__()

        side = [("gate", "/repos/alpha/.state/side", 410, 0), ("gate", "/repos/alphabet", 420, 0), ("deploy", "/repos/gamma/", 430, 1)]
        self.history = Counted([*self.history, *({"kind": kind, "workdir": workdir, "end": T + end, "exit": code} for kind, workdir, end, code in side)])
        found = self.found(self.sampled({**self.facts, "me/gamma": {**self.facts["Me/Alpha"], "tags": [], "merged": []}}, time.time() - 10))
        self.assertEqual(len(reads), 1)
        self.assertEqual(found["github.com/me/alpha"]["gates"], [[T + 400.0, True], [T + 410.0, True], [T + 500.0, False]])
        self.assertEqual(found["github.com/me/gamma"]["deploys"], [[T + 430.0, False]])

    def test_open_dependabot_pull_requests_load_the_supply_barge_and_an_untrusted_sample_leaves_it_unknown(self):
        now = time.time()
        bot = {"repo": "Me/Alpha", "author": "dependabot[bot]", "state": "open"}
        prs = [bot, {**bot, "author": "app/dependabot"}, {**bot, "state": "MERGED"}, {**bot, "author": "kevin"}, {**bot, "repo": "me/beta"}, "odd"]
        sample = json.loads(self.sampled(self.facts, now - 10))
        self.assertEqual(self.found(json.dumps({**sample, "prs": prs}))["github.com/me/alpha"]["dependabot"], 2)
        (self.github / GITHUB_FILE).write_text(json.dumps({**sample, "prs": prs}), encoding="utf-8")
        self.assertEqual(harbour_release.bots(self.github, now), {"me/alpha": 2, "me/beta": 1})
        self.assertIsNone(harbour_release.bots(self.github, now + harbour_release.FRESH_SECONDS + 60))

    def test_masts_rise_only_from_release_runs_still_running_or_ended_with_exit_0(self):
        jobs = self.jobs
        for status in ("failed", "refused"):
            with self.subTest(status=status):
                self.jobs = [{**job, "status": status} for job in jobs]
                self.assertEqual(self.found(self.fresh)["github.com/me/alpha"]["changelog"], [T + 700.0, T + 800.0])
        self.jobs = []
        self.assertEqual(self.found(self.fresh)["github.com/me/alpha"]["changelog"], [T + 700.0, T + 800.0])

    def test_the_samplers_ci_reaches_its_repository_and_an_odd_state_stays_unknown(self):
        now = time.time()
        green = self.found(self.sampled({"me/alpha": {**self.facts["Me/Alpha"], "state": "green"}}, now - 10))["github.com/me/alpha"]
        odd = self.found(self.sampled({"me/alpha": {**self.facts["Me/Alpha"], "state": "SUCCESS"}}, now - 10))["github.com/me/alpha"]
        self.assertEqual((green["ci"], odd["ci"], odd["tags"]), ({"state": "green", "ts": T + 1000.0}, None, [[T + 200.0, "0.2.0"]]))

    def test_a_stale_failed_skipped_or_broken_sample_leaves_every_repository_unknown(self):
        now = time.time()
        cases = {
            "stale": self.sampled(self.facts, now - harbour_release.FRESH_SECONDS - 60),
            "failed": self.sampled(self.facts, now - 600, now - 10, error="gh: HTTP 502"),
            "skipped": self.sampled(self.facts, now - 600, now - 10, skipped="rate budget"),
            "broken": "{",
            "no facts": json.dumps({"t": now - 10, "checked": now - 10}),
        }
        for name, text in cases.items():
            with self.subTest(case=name):
                self.assertEqual(set(self.found(text).values()), {None})
        self.assertIsNotNone(self.found(self.sampled(self.facts, now - 600, now - 10))["github.com/me/alpha"])

    def test_the_cpu_band_reports_the_newest_cpu_and_the_bands_upper_edge_or_none(self):
        limits = {"limits": {"cpu": {"lower": 60, "upper": 80}, "ram": {"lower": 50, "upper": 70}}}

        def failing() -> dict:
            raise ToolError("no limits")

        self.assertEqual(harbour_release.cpu_band({"cpu": 91.5}, lambda: limits), {"cpu": 91.5, "upper": 80.0})
        self.assertEqual(harbour_release.cpu_band({"cpu": None}, lambda: {"limits": None}), {"cpu": None, "upper": None})
        self.assertEqual(harbour_release.cpu_band({"cpu": True}, failing), {"cpu": None, "upper": None})


MAIL_ROWS = [
    {"ts": 1.0, "class": "post", "from": "Ann", "to": ["Bob"]},
    {"ts": 2.0, "class": "call", "from": "Ann", "to": ["Bob"]},
    {"ts": 3.0, "class": "newsletter", "from": "Bob", "to": []},
]


class TestHarbourMail(unittest.TestCase):
    def test_mail_rows_carry_their_readers_and_a_row_the_readers_lack_has_none(self):
        readers = [{"session": "s-bob", "name": "Bob", "read": 5.0, "approximate": False}]
        found = harbour_mail.mail_rows(MAIL_ROWS, {1.0: {"readers": readers, "acks": []}, 2.0: {"readers": [], "acks": []}}, Keys())
        self.assertEqual(found, [
            {"ts": 1.0, "class": "post", "from": "Ann", "to": ["Bob"], "source": "s-ann", "targets": ["s-bob"], "readers": readers},
            {"ts": 3.0, "class": "newsletter", "from": "Bob", "to": [], "source": "s-bob", "targets": [], "readers": None},
        ])

    def test_mail_whose_readers_could_not_be_read_is_unknown(self):
        self.assertIsNone(harbour_mail.mail_rows(MAIL_ROWS, {}, Keys()))
        self.assertEqual(harbour_mail.mail_rows(MAIL_ROWS[1:2], {}, Keys()), [])


if __name__ == "__main__":
    unittest.main()
