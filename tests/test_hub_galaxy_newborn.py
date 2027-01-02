from __future__ import annotations

import json
import subprocess
import unittest

from hub_support import HUB, REPO_ROOT, iso
from kvb_orchestrator import harbour_steer
from kvb_orchestrator.register import REGISTER
from test_hub_galaxy_model import NOW, GalaxyCase, bare

ONE = "github.com/alpha/one"
TWO = "github.com/alpha/two"
NEW = "github.com/alpha/new-dock"
LONE = "github.com/solo/first"
NAMES = [NEW, LONE, "github.com/alpha/", "github.com/alpha", "github.com:8443/alpha/new", "GitHub.com/alpha/new", "github.com/alpha/New", "github.com/al--pha/new", "github.com/-alpha/new",
         "github.com/alpha/new;reboot", "github.com/alpha/../new", "localhost/alpha/new", f"github.com/alpha/{'n' * 100}", f"github.com/alpha/{'n' * 101}", ""]


class NewbornCase(GalaxyCase):
    def created(self, name: str, status: str, **extra: object) -> str:
        """Returns:
            The operator row whose command creates name, as the register
            holds it with status.
        """
        task = harbour_steer.OPERATOR + harbour_steer.row_slug(name)
        row = {"title": harbour_steer.command_of(name), "status": status, "workdir": "/", "updated": iso(NOW), **extra}
        (self.council / REGISTER).write_text(json.dumps({task: row}), encoding="utf-8")
        return task

    def probed(self) -> dict:
        probe = REPO_ROOT / "tests" / "fixtures" / "galaxy_levers_probe.js"
        feed = json.dumps(self.read(self.standing(), [], NOW))
        done = subprocess.run(["node", str(probe), str(HUB / "templates" / "harbour"), json.dumps(NAMES), feed], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def standing(self) -> list[dict]:
        return [bare(self.repo_path(name), ["main"]) for name in (ONE, TWO)]

    def orbit_of(self, feed: dict, kind: str) -> dict:
        return {one["id"]: one["orbit"] for one in feed[kind]}


class TestUnderConstruction(NewbornCase):
    def test_a_repository_whose_creation_runs_is_a_planet_under_construction_in_a_slot_of_its_own_and_keeps_it(self):
        before = self.orbit_of(self.read(self.standing(), [], NOW), "planets")
        self.created(NEW, "queued")
        built = self.read(self.standing(), [], NOW)
        rows = {planet["id"]: planet for planet in built["planets"]}
        self.assertEqual({name: row["building"] for name, row in rows.items()}, {ONE: False, TWO: False, NEW: True})
        slots = self.orbit_of(built, "planets")
        self.assertEqual({name: slots[name] for name in before}, before)
        self.assertNotIn(slots[NEW], list(before.values()))
        self.assertEqual(built["plots"], [])
        self.created(NEW, "done")
        stands = self.read([*self.standing(), bare(self.repo_path(NEW), ["main"])], [], NOW)
        self.assertEqual(self.orbit_of(stands, "planets"), slots)
        self.assertEqual([planet["building"] for planet in stands["planets"]], [False, False, False])

    def test_the_first_repository_of_an_account_brings_its_sun(self):
        self.created(LONE, "queued")
        feed = self.read(self.standing(), [], NOW)
        self.assertEqual({sun["id"] for sun in feed["suns"]}, {"github.com/alpha", "github.com/solo"})
        self.assertIsNotNone(self.orbit_of(feed, "planets")[LONE])


class TestFailed(NewbornCase):
    def test_a_creation_that_failed_leaves_its_slot_as_a_plot_with_its_row_and_no_planet(self):
        self.created(NEW, "queued")
        slot = self.orbit_of(self.read(self.standing(), [], NOW), "planets")[NEW]
        task = self.created(NEW, "stopped", failed={"why": "exit 1", "where": "logs/pier.log"})
        feed = self.read(self.standing(), [], NOW)
        self.assertEqual({planet["id"] for planet in feed["planets"]}, {ONE, TWO})
        self.assertEqual(feed["plots"], [{"id": NEW, "sun": "github.com/alpha", "task": task, "why": "exit 1; output: logs/pier.log", "orbit": slot}])

    def test_the_plot_of_an_account_without_any_repository_stands_at_its_sun(self):
        self.created(LONE, "stopped", failed={"why": "exit 1", "where": "logs/pier.log"})
        found = self.probed()
        self.assertEqual(found["skipped"], [])
        self.assertEqual(found["plots"], [LONE])

    def test_a_dismissed_row_and_one_whose_repository_stands_leave_no_plot(self):
        self.created(NEW, "stopped")
        self.assertEqual(self.read(self.standing(), [], NOW)["plots"], [])
        self.created(ONE, "stopped", failed={"why": "exit 1", "where": "logs/pier.log"})
        self.assertEqual(self.read(self.standing(), [], NOW)["plots"], [])


class TestPage(NewbornCase):
    def test_the_page_names_the_construction_and_offers_no_agent_there(self):
        self.created(NEW, "queued")
        found = self.probed()
        self.assertIn(["planet", "Planet new-dock · under construction"], found["shown"])
        self.assertEqual(found["skipped"], [])
        self.assertEqual(found["offered"][NEW], [])
        self.assertEqual(found["offered"][ONE], [{"key": "agent", "task": None, "repo": ONE}])
        self.assertEqual(found["offered"]["github.com/alpha"], [{"key": "planet", "start": "github.com/alpha/"}])
        self.assertEqual(found["offered"]["citadel"], [])
        self.assertEqual(found["site"], [{"key": "agent", "task": "req-1", "repo": None}])

    def test_the_page_shows_the_failed_plot_with_its_reason_and_its_row(self):
        task = self.created(NEW, "stopped", failed={"why": "exit 1", "where": "logs/pier.log"})
        found = self.probed()
        self.assertIn(["plot", "Plot new-dock · creation failed: exit 1; output: logs/pier.log"], found["shown"])
        self.assertEqual(found["offered"][NEW], [{"key": "row", "task": task}])

    def test_the_form_takes_exactly_the_names_the_hub_takes_and_none_that_stands(self):
        found = self.probed()["names"]
        self.assertEqual(found, [bool(harbour_steer.REPO.fullmatch(name)) for name in NAMES])
        self.assertEqual((found[0], found[2]), (True, False))


if __name__ == "__main__":
    unittest.main()
