from __future__ import annotations

import unittest

from kvb_orchestrator.errors import Missing, ToolError
from kvb_orchestrator.galaxy import surface
from test_hub_galaxy_model import (
    HOUR,
    NOW,
    GalaxyCase,
    bare,
    moon_facts,
    planet_facts,
    write_sample,
)

PLANET = "github.com/alpha/one"
BOOK = {"file": "101-walls.md", "number": 101, "title": "101 - Walls", "open": 2, "total": 3, "storeys": [{"title": "Acceptance Criteria", "boxes": [False, True, False]}], "roof": []}
README = {"path": "README.md", "text": "# One\n", "length": 6, "truncated": False}
ROOT = {"name": "", "root": True, "files": 1, "buildings": [{"name": "", "own": True, "files": 1, "storeys": 1}], "block": None}
SRC = {"name": "src", "root": False, "files": 1, "buildings": [{"name": "src", "own": True, "files": 1, "storeys": 1}], "block": None}


class SurfaceCase(GalaxyCase):
    def surface(self, repos: list[dict], query: dict[str, list[str]]) -> dict:
        return surface.surface(self.sources(repos, []), query, NOW)

    def posted(self, found: dict) -> list[dict]:
        """Returns:
            The tree of PLANET with branches main and feature/x, whose facts
            the host client posted as found.
        """
        self.checkouts[PLANET] = found
        return [bare(self.repo_path(PLANET), ["main", "feature/x"])]


class TestReader(SurfaceCase):
    def test_the_posted_facts_fill_the_readme_the_books_and_the_folders(self):
        repos = self.posted({**planet_facts(9, [], {}), "readme": README, "requirements": [BOOK], "folders": [ROOT, SRC]})
        found = self.surface(repos, {"planet": [PLANET]})
        self.assertEqual((found["checkout"], found["readme"]), (True, README))
        self.assertEqual(found["requirements"], [{"file": "101-walls.md", "number": 101, "title": "101 - Walls", "open": 2, "total": 3}])
        self.assertEqual([(one["name"], one["files"], [building["name"] for building in one["buildings"]]) for one in found["folders"]], [("one", 1, ["one"]), ("src", 1, ["src"])])
        self.assertEqual([(site["number"], site["stage"]) for site in found["sites"]], [(101, "scaffold")])

    def test_a_planet_without_posted_facts_answers_checkout_false_and_null_reads(self):
        found = self.surface([bare(self.repo_path(PLANET), ["main", "feature/x"])], {"planet": [PLANET]})
        self.assertEqual((found["checkout"], found["readme"], found["requirements"], found["folders"]), (False, None, None, None))
        self.assertEqual([one["moon"] for one in found["workshop"]], [f"{PLANET}@main", f"{PLANET}@feature/x"])

    def test_the_posted_tags_stand_and_without_facts_the_release_tags_do(self):
        repos = self.posted({**planet_facts(1, [], {}), "tags": [{"name": "v2.0.0", "ts": NOW - HOUR}]})
        self.assertEqual(self.surface(repos, {"planet": [PLANET]})["tags"], [{"name": "v2.0.0", "ts": NOW - HOUR}])
        self.assertEqual(surface.tags_of(None, {"tags": [[NOW - 2 * HOUR, "v1.0.0"], [NOW - HOUR, "v1.1.0"]]}), [{"name": "v1.1.0", "ts": NOW - HOUR}, {"name": "v1.0.0", "ts": NOW - 2 * HOUR}])
        self.assertEqual(surface.tags_of(None, None), [])

    def test_an_unknown_body_is_missing_and_a_malformed_ask_is_refused(self):
        repos = [bare(self.repo_path(PLANET), ["main"])]
        for query in ({"planet": ["github.com/alpha/nine"]}, {"moon": [f"{PLANET}@gone"]}):
            with self.assertRaises(Missing):
                self.surface(repos, query)
        refused = ({"planet": [f"{PLANET}/extra"]}, {"planet": ["github.com/alpha"]}, {"moon": [PLANET]}, {}, {"planet": [PLANET], "moon": [f"{PLANET}@main"]}, {"planet": [PLANET, PLANET]}, {"planet": [f"{PLANET}\n"]})
        for query in refused:
            with self.assertRaises(ToolError):
                self.surface(repos, query)

    def test_open_issues_stand_in_one_stall_per_label_only_for_a_tracker_the_account_reads(self):
        issue = {"url": "https://github.com/alpha/one/issues/1", "repo": "alpha/one", "number": 1, "title": "t", "author": "a", "created": "c", "updated": "u", "state": "OPEN"}
        issues = [{**issue, "labels": ["bug"]}, {**issue, "labels": ["bug", "ui"]}, {**issue, "labels": []}, {**issue, "state": "CLOSED", "labels": ["bug"]}, {**issue, "repo": "alpha/two", "labels": ["bug"]}]
        write_sample(self.github, {"viewer": "alpha", "prs": [], "issues": issues})
        repos = [bare(self.repo_path(PLANET), ["main"]), bare(self.repo_path("git.example.org/alpha/one"), ["main"]), bare(self.repo_path("github.com/delta/one"), ["main"])]
        found = self.surface(repos, {"planet": [PLANET]})["issues"]
        self.assertEqual((found["open"], [(stall["label"], stall["count"]) for stall in found["stalls"]]), (3, [("bug", 2), ("", 1), ("ui", 1)]))
        self.assertIsNone(self.surface(repos, {"planet": ["git.example.org/alpha/one"]})["issues"])
        self.assertIsNone(self.surface(repos, {"planet": ["github.com/delta/one"]})["issues"])


class TestMoons(SurfaceCase):
    def test_a_moon_shows_the_counts_and_houses_the_host_client_posted(self):
        houses = [{"commit": "c" * 40, "ts": NOW - at * HOUR} for at in range(4)]
        repos = self.posted(planet_facts(1, [], {"main": moon_facts(0, 0), "feature/x": {**moon_facts(2, 4), "houses": houses}}))
        found = self.surface(repos, {"moon": [f"{PLANET}@feature/x"]})
        self.assertEqual((found["moon"], found["ahead"], found["behind"], found["distance"], found["checkout"], found["houses"]), (f"{PLANET}@feature/x", 4, 2, 6, True, houses))
        self.assertEqual(found["worktrees"], [])

    def test_a_moon_without_posted_facts_answers_checkout_false_and_null_counts(self):
        found = self.surface([bare(self.repo_path(PLANET), ["main", "feature/x"])], {"moon": [f"{PLANET}@main"]})
        self.assertEqual((found["checkout"], found["ahead"], found["behind"], found["distance"], found["houses"]), (False, None, None, None, []))
        self.assertEqual(found["worktrees"], [str(self.repo_path(PLANET))])


if __name__ == "__main__":
    unittest.main()
