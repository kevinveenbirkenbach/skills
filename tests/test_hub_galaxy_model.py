from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

from hub_support import GIT_ENV, iso, scan_item
from kvb_orchestrator.council import NEWS
from kvb_orchestrator.galaxy import facts, orbits, world
from kvb_orchestrator.github import GITHUB_FILE, VERSION
from kvb_orchestrator.register import REGISTER
from kvb_orchestrator.tree import Tree

NOW = 1797600000
MINUTE = 60
HOUR = 3600
SCANNED = "2026-12-19T00:00:00+00:00"
INSIDE = NOW - 23 * HOUR - 59 * MINUTE
OUTSIDE = NOW - 24 * HOUR - MINUTE
NO_README = {"path": None, "text": "", "length": 0, "truncated": False}


def run_git(cwd: Path, args: list[str], when: int) -> str:
    stamp = f"@{when} +0000"
    done = subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **GIT_ENV, "GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp}, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def commit(path: Path, files: dict[str, str], when: int) -> str:
    """Returns:
        The head after one commit at when that writes files.
    """
    for name, text in files.items():
        target = path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    run_git(path, ["add", "-A"], when)
    run_git(path, ["commit", "-q", "--allow-empty", "-m", f"at {when}"], when)
    return run_git(path, ["rev-parse", "HEAD"], when)


def checkout(path: Path, files: dict[str, str], when: int) -> str:
    """Returns:
        The head of a fresh repository at path on main, its one commit at
        when tracking files.
    """
    path.mkdir(parents=True)
    run_git(path, ["init", "-q", "-b", "main"], when)
    return commit(path, files, when)


def fake_sha(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()


def entry(path: Path, items: list[dict]) -> dict:
    return {"path": str(path), "remote": None, "default": "main", "missing": False, "known": True, "forge": "none", "scanned_at": SCANNED, "warnings": [], "items": items}


def bare(path: Path, branches: list[str]) -> dict:
    """Returns:
        A tree repository at path, which holds no checkout, with one branch
        row per name; main has its worktree at path.
    """
    return entry(path, [scan_item(name, str(path) if name == "main" else None, "unmerged", fake_sha(f"{path}@{name}")) for name in branches])


def write_tree(file: Path, repos: list[dict]) -> Tree:
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps({"generated_at": SCANNED, "delete_ready": False, "delete_reason": "", "repos": repos}), encoding="utf-8")
    return Tree(file=file, heartbeat=file.with_name("beat"), lock=threading.Lock(), cached=None, stamp=None)


def write_sample(folder: Path, sample: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / GITHUB_FILE).write_text(json.dumps({"version": VERSION, **sample}), encoding="utf-8")


def pull(repo: str, head: str, state: str, checks: str) -> dict:
    return {"url": f"https://github.com/{repo}/pull/1", "repo": repo, "number": 1, "title": "t", "author": "a", "created": "2026-12-18T00:00:00Z", "updated": "2026-12-18T01:00:00Z", "state": state, "head": head, "base": "main", "checks": checks}


def planet_facts(size: int, commits: list[int], moons: dict) -> dict:
    """Returns:
        A planet's facts as client/planets.py posts them: size, commits and
        moons as given, no README, requirement, folder or tag.
    """
    return {"size": size, "commits": commits, "readme": dict(NO_README), "requirements": [], "folders": [], "tags": [], "moons": moons}


def moon_facts(behind: int, ahead: int) -> dict:
    return {"behind": behind, "ahead": ahead, "houses": [], "requirements": []}


class GalaxyCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.council = self.base / "council"
        self.council.mkdir()
        self.github = self.base / "kept" / "github"
        self.checkouts: dict[str, dict] = {}

    def repo_path(self, name: str) -> Path:
        return self.base / "repos" / name

    def sources(self, repos: list[dict], history: list[dict]) -> world.Sources:
        tree = write_tree(self.base / "tree" / "branch-tree.json", repos)
        return world.Sources(tree, self.council, self.github, history, [], lambda: None, self.checkouts)

    def read(self, repos: list[dict], history: list[dict], now: float) -> dict:
        return world.view(self.sources(repos, history), now)

    def two_owners(self) -> list[dict]:
        return [
            bare(self.repo_path("github.com/alpha/one"), ["main", "feature/x"]),
            bare(self.repo_path("github.com/alpha/two"), ["main"]),
            bare(self.repo_path("git.example.org/beta/three"), ["main", "dev"]),
        ]

    def orbit_rows(self, feed: dict) -> list:
        return [(one["id"], one["orbit"]) for kind in ("suns", "planets", "moons") for one in feed[kind]]


class TestHierarchy(GalaxyCase):
    def test_every_tree_repository_is_one_planet_under_the_sun_of_its_host_and_owner(self):
        feed = self.read(self.two_owners(), [], NOW)
        planets = {one["id"]: one["sun"] for one in feed["planets"]}
        self.assertEqual(len(feed["planets"]), len(planets))
        self.assertEqual(planets, {"github.com/alpha/one": "github.com/alpha", "github.com/alpha/two": "github.com/alpha", "git.example.org/beta/three": "git.example.org/beta"})
        self.assertEqual(sorted(one["id"] for one in feed["suns"]), ["git.example.org/beta", "github.com/alpha"])

    def test_every_branch_row_is_one_moon_of_its_planet(self):
        feed = self.read(self.two_owners(), [], NOW)
        moons = [(one["planet"], one["branch"]) for one in feed["moons"]]
        self.assertEqual(sorted(moons), sorted([("github.com/alpha/one", "main"), ("github.com/alpha/one", "feature/x"), ("github.com/alpha/two", "main"), ("git.example.org/beta/three", "main"), ("git.example.org/beta/three", "dev")]))
        self.assertTrue(all(one["id"] == f"{one['planet']}@{one['branch']}" for one in feed["moons"]))

    def test_an_owner_the_hubs_account_does_not_read_still_has_a_sun_marked_unlinked(self):
        repos = [*self.two_owners(), bare(self.repo_path("github.com/gamma/four"), ["main"]), bare(self.repo_path("github.com/delta/five"), ["main"])]
        write_sample(self.github, {"viewer": "Alpha", "owners": [], "repos": {"gamma/four": "WRITE"}, "prs": [], "issues": []})
        suns = {one["id"]: (one["linked"], one["kind"], one["provider"]) for one in self.read(repos, [], NOW)["suns"]}
        self.assertEqual(suns["github.com/alpha"], (True, "user", "github"))
        self.assertEqual(suns["github.com/gamma"], (True, "organization", "github"))
        self.assertEqual(suns["github.com/delta"], (False, "unknown", "github"))
        self.assertEqual(suns["git.example.org/beta"], (False, "unknown", "git"))

    def test_the_one_galaxy_is_the_own_hub_and_every_sun_names_it(self):
        feed = self.read(self.two_owners(), [], NOW)
        self.assertEqual(len(feed["galaxies"]), 1)
        home = feed["galaxies"][0]
        self.assertIs(home["home"], True)
        self.assertEqual(feed["galaxy"], home)
        self.assertTrue(feed["suns"])
        self.assertTrue(all(one["galaxy"] == home["id"] for one in feed["suns"]))

    def test_a_tree_name_of_other_than_three_parts_founds_no_planet(self):
        self.assertIsNone(world.name_parts("github.com/alpha"))
        self.assertIsNone(world.name_parts("github.com/alpha/one/extra"))
        self.assertIsNone(world.name_parts("github.com/../one"))
        self.assertEqual(world.name_parts("github.com/alpha/one"), ["github.com", "alpha", "one"])


class TestOrbits(GalaxyCase):
    def stored(self) -> dict:
        return json.loads((self.council / orbits.ORBITS_FILE).read_text(encoding="utf-8"))

    def test_a_new_planet_takes_the_lowest_free_slot_of_its_sun_and_the_store_keeps_it(self):
        feed = self.read(self.two_owners(), [], NOW)
        stored = self.stored()["planets"]["github.com/alpha"]
        self.assertEqual(stored, {"github.com/alpha/one": 0, "github.com/alpha/two": 1})
        shown = {one["id"]: one["orbit"] for one in feed["planets"]}
        self.assertEqual(shown["github.com/alpha/two"], {"ring": 1, "slot": 1})

    def test_two_reads_of_one_tree_give_byte_identical_orbits(self):
        first = json.dumps(self.orbit_rows(self.read(self.two_owners(), [], NOW)))
        self.assertEqual(first, json.dumps(self.orbit_rows(self.read(self.two_owners(), [], NOW + 15))))

    def test_a_removed_planet_moves_no_other_and_its_slot_stays_empty(self):
        before = {one["id"]: one["orbit"] for one in self.read(self.two_owners(), [], NOW)["planets"]}
        left = [repo for repo in self.two_owners() if not repo["path"].endswith("alpha/one")]
        after = {one["id"]: one["orbit"] for one in self.read([*left, bare(self.repo_path("github.com/alpha/zeta"), ["main"])], [], NOW)["planets"]}
        self.assertEqual(after["github.com/alpha/two"], before["github.com/alpha/two"])
        self.assertEqual(after["git.example.org/beta/three"], before["git.example.org/beta/three"])
        self.assertEqual(after["github.com/alpha/zeta"]["slot"], 2)
        self.assertNotIn("github.com/alpha/one", after)

    def test_a_new_branch_never_moves_an_older_moon(self):
        before = {one["id"]: one["orbit"] for one in self.read(self.two_owners(), [], NOW)["moons"]}
        repos = self.two_owners()
        repos[0] = bare(Path(repos[0]["path"]), ["main", "feature/x", "a-first-by-name"])
        after = {one["id"]: one["orbit"] for one in self.read(repos, [], NOW)["moons"]}
        self.assertEqual({key: after[key] for key in before}, before)
        self.assertEqual(after["github.com/alpha/one@a-first-by-name"], {"slot": 2})

    def test_a_corrupt_store_is_the_error_state_and_stays_untouched(self):
        path = self.council / orbits.ORBITS_FILE
        path.write_text('{"version": 1, "suns": [', encoding="utf-8")
        feed = self.read(self.two_owners(), [], NOW)
        self.assertIsNone(feed["orbits"])
        self.assertTrue(all(orbit is None for _, orbit in self.orbit_rows(feed)))
        self.assertEqual(path.read_text(encoding="utf-8"), '{"version": 1, "suns": [')

    def test_a_store_gone_after_the_first_read_is_the_error_state_and_nothing_is_written(self):
        self.assertEqual(self.read(self.two_owners(), [], NOW)["orbits"], "ok")
        (self.council / orbits.ORBITS_FILE).unlink()
        feed = self.read(self.two_owners(), [], NOW)
        self.assertIsNone(feed["orbits"])
        self.assertFalse((self.council / orbits.ORBITS_FILE).exists())

    def test_a_slot_lies_on_a_ring_that_grows_outward(self):
        rings = [orbits.ring_of(slot) for slot in range(40)]
        self.assertEqual(rings, sorted(rings))
        self.assertEqual(rings[0], 1)
        counts = [rings.count(ring) for ring in sorted(set(rings))[:-1]]
        self.assertEqual(counts, sorted(counts))
        self.assertLess(counts[0], counts[-1])


class TestFacts(GalaxyCase):
    def test_size_is_the_byte_count_the_host_client_posted_and_unknown_without_its_facts(self):
        self.checkouts["github.com/alpha/one"] = planet_facts(12, [], {})
        repos = [bare(self.repo_path("github.com/alpha/one"), ["main"]), bare(self.repo_path("github.com/alpha/two"), ["main"])]
        sizes = {one["id"]: one["size"] for one in self.read(repos, [], NOW)["planets"]}
        self.assertEqual(sizes, {"github.com/alpha/one": 12, "github.com/alpha/two": None})

    def test_activity_counts_commits_jobs_task_changes_and_posts_of_the_last_24_hours(self):
        path = self.repo_path("github.com/alpha/one")
        self.checkouts["github.com/alpha/one"] = planet_facts(1, [INSIDE, OUTSIDE], {})
        history = [{"workdir": str(path), "start": INSIDE}, {"workdir": str(path / "sub"), "start": OUTSIDE}, {"workdir": "/elsewhere", "start": NOW - MINUTE}]
        register = {"task-in": {"title": "In", "workdir": str(path), "updated": iso(INSIDE)}, "task-out": {"title": "Out", "workdir": str(path), "updated": iso(OUTSIDE)}}
        (self.council / REGISTER).write_text(json.dumps(register), encoding="utf-8")
        news = [{"ts": INSIDE, "text": "merged Alpha/One today"}, {"ts": OUTSIDE, "text": "alpha/one again"}, {"ts": NOW - MINUTE, "text": "alpha/onesie is another"}]
        (self.council / NEWS).write_text("".join(json.dumps(row) + "\n" for row in news), encoding="utf-8")
        feed = self.read([bare(path, ["main"])], history, NOW)
        self.assertEqual(feed["planets"][0]["activity"], 4)
        self.assertEqual(facts.activity([[INSIDE], [OUTSIDE], [None]], NOW), 1)

    def test_a_planets_ci_is_green_red_pending_or_null_from_its_release_facts(self):
        for state in ("green", "red", "pending"):
            self.assertEqual(facts.planet_ci({"ci": {"state": state, "ts": NOW}}), state)
        self.assertIsNone(facts.planet_ci({"ci": None}))
        self.assertIsNone(facts.planet_ci(None))
        self.assertIsNone(facts.planet_ci({"ci": {"state": "purple", "ts": NOW}}))

    def test_a_moons_distance_is_ahead_plus_behind_as_the_host_client_counted_and_null_without_its_facts(self):
        self.checkouts["github.com/alpha/one"] = planet_facts(1, [], {"main": moon_facts(0, 0), "feature/x": moon_facts(1, 3)})
        repos = [bare(self.repo_path("github.com/alpha/one"), ["main", "feature/x"]), bare(self.repo_path("github.com/alpha/two"), ["main"])]
        moons = {one["id"]: (one["ahead"], one["behind"], one["distance"]) for one in self.read(repos, [], NOW)["moons"]}
        self.assertEqual(moons, {"github.com/alpha/one@main": (0, 0, 0), "github.com/alpha/one@feature/x": (3, 1, 4), "github.com/alpha/two@main": (None, None, None)})

    def test_a_moons_ci_is_its_open_pull_requests_checks_and_null_without_a_run(self):
        now = time.time()
        repos = [bare(self.repo_path("github.com/alpha/one"), ["main", "feature/green", "feature/none", "feature/red", "feature/wait"])]
        prs = [pull("alpha/one", "feature/green", "OPEN", "SUCCESS"), pull("alpha/one", "feature/red", "OPEN", "FAILURE"), pull("alpha/one", "feature/none", "MERGED", "SUCCESS"), pull("alpha/one", "feature/wait", "OPEN", "PENDING")]
        write_sample(self.github, {"t": int(now), "viewer": "alpha", "prs": prs, "issues": [], "ci": {"alpha/one": {"state": "red", "ts": int(now) - 60, "tags": [], "merged": []}}})
        feed = self.read(repos, [], now)
        moons = {one["branch"]: one["ci"] for one in feed["moons"]}
        self.assertEqual(moons, {"main": "red", "feature/green": "green", "feature/none": None, "feature/red": "red", "feature/wait": "pending"})
        self.assertEqual(feed["planets"][0]["ci"], "red")

    def test_heat_holds_from_the_light_step_and_is_null_while_a_reading_is_missing(self):
        limits = {"temp_cap_c": 95, "light_span_c": 10}
        self.assertEqual(facts.heat_of(85.0, limits), {"temp": 85.0, "light": 85.0, "cap": 95.0, "held": True})
        self.assertFalse(facts.heat_of(84.9, limits)["held"])
        for temp, given in ((None, limits), (90.0, None), (90.0, {"temp_cap_c": 95}), (90.0, {**limits, "light_span_c": True})):
            with self.subTest(temp=temp, given=given):
                self.assertIsNone(facts.heat_of(temp, given))

    def test_the_release_light_is_the_newest_run_of_a_pkgmgr_release_row_in_the_planets_homes(self):
        path = self.repo_path("github.com/alpha/one")
        repo = bare(path, ["main"])
        register = {"operator/release-one": {"title": "pkgmgr release patch", "workdir": str(path)}, "operator/other": {"title": "make test", "workdir": str(path)},
                    "operator/release-elsewhere": {"title": "pkgmgr release minor", "workdir": "/elsewhere"}}
        older = {"task": "operator/release-one", "status": "failed", "started": NOW - HOUR}
        foreign = [{"task": "operator/other", "status": "done", "started": NOW}, {"task": "operator/release-elsewhere", "status": "done", "started": NOW}]
        cases = [([], None), ([older, *foreign], "red"), ([older, {**older, "status": "done", "started": NOW}], "green"), ([older, {**older, "status": "running", "started": NOW}], "pending")]
        for runner, light in cases:
            with self.subTest(light=light):
                self.assertEqual(facts.release_light(register, runner, repo), light)


if __name__ == "__main__":
    unittest.main()
