from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

import hub_support
import planets
from kvb_orchestrator.galaxy import surface
from test_hub_galaxy_model import (
    HOUR,
    INSIDE,
    NOW,
    OUTSIDE,
    GalaxyCase,
    checkout,
    commit,
    entry,
    fake_sha,
    run_git,
)

PLANET = "github.com/alpha/one"
SINCE = NOW - 24 * HOUR
THREE_BOXES = "# 101 - Walls\n\n## Acceptance Criteria\n\n- [ ] one\n- [x] two\n- [ ] three\n"
FRESH = "# 102 - Fresh\n\n## Acceptance Criteria\n\n- [x] one\n"
LEAKED = "# 103 - Leaked\n\n## Acceptance Criteria\n\n- [ ] secret-box\n"


def paths(folders: dict[str, int]) -> list[str]:
    """Returns:
        Tracked paths: per folder path as many files as its count.
    """
    return [f"{folder}/f{at}.txt" for folder, count in folders.items() for at in range(count)]


class PlanetCase(GalaxyCase):
    def planet(self, files: dict[str, str]) -> tuple[Path, dict]:
        """Returns:
            (path, tree entry) of a fresh checkout of PLANET on main whose
            one commit tracks files.
        """
        path = self.repo_path(PLANET)
        head = checkout(path, files, NOW - HOUR)
        return path, entry(path, [hub_support.scan_item("main", str(path), "unmerged", head)])

    def facts(self, tree_entry: dict) -> dict | None:
        return planets.facts_of(planets.planets_of({"repos": [tree_entry]})[PLANET], SINCE)


class TestReader(PlanetCase):
    def test_the_facts_count_only_what_git_tracks_and_an_untracked_file_appears_nowhere(self):
        files = {"README.md": "# One\n", "docs/requirements/101-walls.md": THREE_BOXES, "src/app.py": "print()\n"}
        path, tree_entry = self.planet(files)
        (path / "docs" / "requirements" / "102-untracked.md").write_text(FRESH, encoding="utf-8")
        (path / "extra").mkdir()
        (path / "extra" / "loose.txt").write_text("loose", encoding="utf-8")
        (path / "untracked.bin").write_bytes(b"x" * 1000)
        found = self.facts(tree_entry)
        self.assertEqual(found["size"], sum(len(text) for text in files.values()))
        self.assertEqual(found["readme"], {"path": "README.md", "text": "# One\n", "length": 6, "truncated": False})
        self.assertEqual([(one["file"], one["number"], one["title"], one["open"], one["total"]) for one in found["requirements"]], [("101-walls.md", 101, "101 - Walls", 2, 3)])
        self.assertEqual({one["name"]: one["files"] for one in found["folders"]}, {"": 1, "docs": 1, "src": 1})

    def test_a_tracked_link_out_of_the_checkout_counts_as_one_file_and_is_never_read(self):
        outside = self.base / "outside.md"
        outside.write_text(LEAKED, encoding="utf-8")
        path = self.repo_path(PLANET)
        (path / "docs" / "requirements").mkdir(parents=True)
        os.symlink(outside, path / "README.md")
        os.symlink(outside, path / "docs" / "requirements" / "103-leaked.md")
        run_git(path, ["init", "-q", "-b", "main"], NOW)
        head = commit(path, {"docs/requirements/101-walls.md": THREE_BOXES}, NOW)
        found = self.facts(entry(path, [hub_support.scan_item("main", str(path), "unmerged", head)]))
        self.assertNotIn("Leaked", json.dumps(found))
        self.assertEqual(found["readme"], {"path": None, "text": "", "length": 0, "truncated": False})
        self.assertEqual([one["file"] for one in found["requirements"]], ["101-walls.md"])
        self.assertEqual({one["name"]: one["files"] for one in found["folders"]}, {"": 1, "docs": 2})

    def test_a_checkout_behind_a_link_or_with_a_linked_git_entry_is_never_read(self):
        real = self.base / "real"
        head = checkout(real, {"README.md": "# Real\n"}, NOW - HOUR)
        linked = self.repo_path(PLANET)
        linked.parent.mkdir(parents=True)
        linked.symlink_to(real)
        self.assertIsNone(self.facts(entry(linked, [hub_support.scan_item("main", str(linked), "unmerged", head)])))
        borrowed = self.base / "borrowed" / PLANET
        borrowed.mkdir(parents=True)
        (borrowed / ".git").symlink_to(real / ".git")
        self.assertIsNone(self.facts(entry(borrowed, [hub_support.scan_item("main", str(borrowed), "unmerged", head)])))
        self.assertIsNotNone(planets.facts_of({"path": str(real), "default": "main", "heads": {"main": head}}, SINCE))

    def test_a_readme_past_the_window_is_cut_and_marked_truncated(self):
        _, tree_entry = self.planet({"README.md": "x" * (planets.README_LIMIT + 10)})
        found = self.facts(tree_entry)["readme"]
        self.assertEqual((len(found["text"]), found["length"], found["truncated"]), (planets.README_LIMIT, planets.README_LIMIT + 10, True))

    def test_a_planet_without_a_checkout_or_a_readable_default_tip_has_no_facts(self):
        path, tree_entry = self.planet({"README.md": "# One\n"})
        self.assertIsNone(self.facts({**tree_entry, "items": [hub_support.scan_item("main", str(path), "unmerged", fake_sha("gone"))]}))
        self.assertIsNone(self.facts({**tree_entry, "default": "trunk"}))
        self.assertIsNone(self.facts({**tree_entry, "path": str(self.base / "nowhere" / PLANET)}))
        self.assertIsNotNone(self.facts(tree_entry))

    def test_commits_count_from_the_window_start_and_tags_stand_newest_first(self):
        path = self.repo_path(PLANET)
        checkout(path, {"a.txt": "a"}, OUTSIDE)
        head = commit(path, {"b.txt": "b"}, INSIDE)
        for at in range(3):
            run_git(path, ["tag", "-a", "-m", f"v0.{at}.0", f"v0.{at}.0"], INSIDE + at * 60)
        found = self.facts(entry(path, [hub_support.scan_item("main", str(path), "unmerged", head)]))
        self.assertEqual(found["commits"], [INSIDE])
        self.assertEqual(found["tags"], [{"name": f"v0.{at}.0", "ts": INSIDE + at * 60} for at in reversed(range(3))])


class TestMoons(PlanetCase):
    def branched(self, behind: int, ahead: int, files: dict[str, str]) -> dict:
        """Returns:
            The facts of PLANET whose feature/x is ahead commits ahead of
            main and behind commits behind it, its tip adding files.
        """
        path = self.repo_path(PLANET)
        checkout(path, {"a.txt": "a", "docs/requirements/101-walls.md": THREE_BOXES}, NOW - 200 * HOUR)
        run_git(path, ["branch", "feature/x"], NOW)
        main = [commit(path, {f"m{step}.txt": "m"}, NOW - (190 - step) * HOUR) for step in range(behind)][-1]
        run_git(path, ["checkout", "-q", "feature/x"], NOW)
        for step in range(ahead):
            run_git(path, ["commit", "-q", "--allow-empty", "-m", f"f{step}"], NOW - (100 - step) * HOUR)
        tip = commit(path, files, NOW - 20 * HOUR) if files else run_git(path, ["rev-parse", "HEAD"], NOW)
        return self.facts(entry(path, [hub_support.scan_item("main", None, "unmerged", main), hub_support.scan_item("feature/x", str(path), "unmerged", tip)]))

    def test_a_branch_four_ahead_and_two_behind_has_four_houses_newest_first(self):
        found = self.branched(2, 4, {})["moons"]
        moon = found["feature/x"]
        self.assertEqual((moon["ahead"], moon["behind"], len(moon["houses"]), moon["requirements"]), (4, 2, 4, []))
        stamps = [house["ts"] for house in moon["houses"]]
        self.assertEqual(stamps, sorted(stamps, reverse=True))
        self.assertEqual(found["main"], {"behind": 0, "ahead": 0, "houses": [], "requirements": []})

    def test_a_branch_eighty_ahead_keeps_fifty_houses_and_the_true_number(self):
        moon = self.branched(1, 80, {})["moons"]["feature/x"]
        self.assertEqual((moon["ahead"], len(moon["houses"])), (80, planets.HOUSE_LIMIT))
        self.assertEqual(moon["houses"][0]["ts"], NOW - 21 * HOUR)

    def test_a_branch_parses_only_the_documents_it_holds_apart_from_the_default_branch(self):
        moon = self.branched(1, 1, {"docs/requirements/102-fresh.md": FRESH})["moons"]["feature/x"]
        self.assertEqual([(one["file"], one["open"], one["total"]) for one in moon["requirements"]], [("102-fresh.md", 0, 1)])


class TestTreeNames(unittest.TestCase):
    def test_a_planet_is_named_by_its_paths_last_three_parts_and_a_branch_tip_as_the_hub_reads_it(self):
        item = hub_support.scan_item("main", "/r/github.com/alpha/one", "unmerged", "a" * 40)
        local = {**hub_support.scan_item("dev", None, "unmerged", "b" * 40), "local_sha": None}
        remote = {**hub_support.scan_item("gone", None, "unmerged", "c" * 40), "local_sha": None, "head": None, "remotes": {"origin": "d" * 40}}
        detached = {**hub_support.scan_item("", "/w/detached", "unmerged", "e" * 40), "branch": None}
        tree = {"repos": [{"path": "/r/github.com/alpha/one", "default": "main", "items": [item, local, remote, detached]}, {"path": "/s/github.com/alpha/one", "default": "main", "items": []}]}
        self.assertEqual(planets.planets_of(tree), {PLANET: {"path": "/r/github.com/alpha/one", "default": "main", "heads": {"main": "a" * 40, "dev": "b" * 40, "gone": "d" * 40}}})


class TestUnderground(unittest.TestCase):
    def test_four_top_level_folders_are_four_districts(self):
        found = planets.districts(paths({"a": 1, "b": 2, "c/deep": 3, "d": 1}))
        self.assertEqual([one["name"] for one in found], ["a", "b", "c", "d"])

    def test_one_ten_hundred_and_thousand_files_give_four_distinct_rising_storeys(self):
        found = planets.districts(paths({"f/one": 1, "f/ten": 10, "f/hundred": 100, "f/thousand": 1000}))
        storeys = [building["storeys"] for building in sorted(found[0]["buildings"], key=lambda one: one["files"])]
        self.assertEqual(len(set(storeys)), 4)
        self.assertEqual(storeys, sorted(storeys))

    def test_a_district_of_fifty_five_folders_draws_forty_buildings_and_a_block_of_fifteen(self):
        found = planets.districts(paths({f"big/s{at:02d}": 1 for at in range(55)}))
        self.assertEqual((len(found[0]["buildings"]), found[0]["block"]["buildings"]), (planets.BUILDINGS, 15))

    def test_the_roots_own_files_form_a_district_named_after_the_repository(self):
        found = surface.folders_of(PLANET, {"folders": planets.districts(["README.md", "setup.py", "src/a.py"])})
        self.assertEqual([(one["name"], one["files"], [building["name"] for building in one["buildings"]]) for one in found], [("one", 2, ["one"]), ("src", 1, ["src"])])


if __name__ == "__main__":
    unittest.main()
