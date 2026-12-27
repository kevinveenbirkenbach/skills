from __future__ import annotations

import json
import math
import shutil
import unittest

from hub_support import HUB
from kvb_orchestrator.galaxy import ships
from test_hub_galaxy_model import NOW, GalaxyCase, bare, write_sample
from test_hub_galaxy_view import node_probe

WORLD = HUB / "templates" / "harbour" / "galaxy" / "world"
ONE = "github.com/alpha/one"
FEATURE = f"{ONE}@feature/x"
MINUTE = 60
INVENTORY = "infinito administration deploy dedicated inventories/home.yml"
DRAWN = r"""
const [orreryPath, worldPath, feedText] = process.argv.slice(1);
global.HarbourGalaxyOrrery = require(orreryPath);
const W = require(worldPath);
const world = W.build(JSON.parse(feedText));
const out = {bodies: Object.fromEntries([...world.bodies.values()].map((body) => [body.id, body.pos]))};
out.ships = Object.fromEntries(world.ships.map((ship) => [ship.id, {sails: ship.sails, more: ship.more, flag: ship.flag, pos: ship.pos, lantern: ship.lantern, fading: ship.fading}]));
process.stdout.write(JSON.stringify(out));
"""


def pr(number: int, head: str, fields: dict) -> dict:
    return {"url": f"https://github.com/alpha/one/pull/{number}", "repo": "alpha/one", "number": number, "title": "t", "author": "a", "created": "2026-12-18T00:00:00Z",
            "updated": f"2026-12-18T0{number}:00:00Z", "state": "OPEN", "head": head, "base": "main", "checks": "PENDING", **fields}


def runs(first: list[str], counts: dict[str, int]) -> dict:
    return {"runs": {"first": first, "counts": counts}}


def gone(event: str, number: int, head: str, ts: float) -> dict:
    return {"id": f"https://github.com/alpha/one/pull/{number}@x", "ts": ts, "event": event, "kind": "pr", "repo": "alpha/one", "number": number, "title": "t",
            "url": f"https://github.com/alpha/one/pull/{number}", "actor": "a", "state": event.upper(), "head": head}


def drawn(feed: dict) -> dict:
    return node_probe(DRAWN, str(WORLD / "orrery.js"), str(WORLD / "world.js"), json.dumps(feed))


class ShipCase(GalaxyCase):
    def planet(self) -> list[dict]:
        return [bare(self.repo_path(ONE), ["main", "feature/x", "feature/y", "feature/z", "feature/w"])]

    def sample(self, prs: list[dict], events: list[dict]) -> None:
        write_sample(self.github, {"t": NOW, "viewer": "alpha", "prs": prs, "issues": [], "events": events})

    def queue(self, entries: list[dict]) -> None:
        (self.council / "queue.json").write_text(json.dumps({"entries": entries}), encoding="utf-8")

    def ships(self, history: list[dict]) -> dict[str, dict]:
        return {ship["id"]: ship for ship in self.read(self.planet(), history, NOW)["ships"]}

    def deploy(self, ident: str, cmd: str, fields: dict) -> dict:
        return {"id": ident, "kind": "deploy", "status": "active", "enqueued": NOW - 10 * MINUTE, "granted": NOW - 5 * MINUTE, "workdir": str(self.repo_path(ONE)), "cmd": cmd, **fields}

    def runs_before(self) -> list[dict]:
        home = str(self.repo_path(ONE))
        return [{"id": f"old-{index}-1", "kind": "deploy", "workdir": home, "start": NOW - (index + 2) * 3600, "end": NOW - (index + 2) * 3600 + minutes * MINUTE, "exit": 0}
                for index, minutes in enumerate((8, 10, 12))]


class TestPullRequestShips(ShipCase):
    def test_three_checks_success_failure_and_running_sail_green_red_and_amber_in_their_order(self):
        self.sample([pr(1, "feature/x", runs(["SUCCESS", "FAILURE", "PENDING"], {"SUCCESS": 1, "FAILURE": 1, "PENDING": 1}))], [])
        ship = self.ships([])[f"pr:{ONE}#1"]
        self.assertEqual((ship["kind"], ship["from"], ship["to"]), ("pull-request", FEATURE, ONE))
        self.assertEqual(ship["sails"], ["green", "red", "amber"])

    def test_twenty_checks_send_twelve_sails_and_one_in_the_worst_state_of_the_other_eight(self):
        first = ["SUCCESS"] * 10 + ["PENDING", "SUCCESS"]
        self.sample([pr(1, "feature/x", runs(first, {"SUCCESS": 17, "PENDING": 2, "FAILURE": 1}))], [])
        sails = self.ships([])[f"pr:{ONE}#1"]["sails"]
        self.assertEqual(sails[:12], ["green"] * 10 + ["amber", "green"])
        self.assertEqual(sails[12:], ["red"])

    def test_negative_control_a_failure_among_the_first_twelve_leaves_a_green_more_sail(self):
        self.sample([pr(1, "feature/x", runs(["FAILURE"] + ["SUCCESS"] * 11, {"SUCCESS": 19, "FAILURE": 1}))], [])
        sails = self.ships([])[f"pr:{ONE}#1"]["sails"]
        self.assertEqual((sails[0], sails[12:]), ("red", ["green"]))

    def test_negative_control_twelve_checks_or_fewer_send_no_more_sail(self):
        self.sample([pr(1, "feature/x", runs(["SUCCESS"] * 12, {"SUCCESS": 12})), pr(2, "feature/y", runs(["PENDING"], {"PENDING": 1}))], [])
        found = self.ships([])
        self.assertEqual((len(found[f"pr:{ONE}#1"]["sails"]), found[f"pr:{ONE}#2"]["sails"]), (12, ["amber"]))

    def test_the_four_review_states_fly_four_distinct_flags(self):
        states = [{"review_decision": "APPROVED"}, {"review_decision": "CHANGES_REQUESTED"}, {"review_decision": "REVIEW_REQUIRED"}, {"review_decision": "APPROVED", "draft": True}]
        self.sample([pr(index + 1, head, fields) for index, (head, fields) in enumerate(zip(("feature/x", "feature/y", "feature/z", "feature/w"), states, strict=True))], [])
        found = self.ships([])
        self.assertEqual([found[f"pr:{ONE}#{number}"]["flag"] for number in range(1, 5)], ["approved", "changes-requested", "review-pending", "draft"])

    def test_two_of_four_checks_finished_stand_at_half_the_lane(self):
        self.sample([pr(1, "feature/x", runs(["SUCCESS", "FAILURE", "PENDING", "PENDING"], {"SUCCESS": 1, "FAILURE": 1, "PENDING": 2}))], [])
        self.assertEqual(self.ships([])[f"pr:{ONE}#1"]["progress"], 0.5)

    def test_a_merged_pr_docks_at_its_planet_and_a_closed_one_turns_back_to_its_moon(self):
        self.sample([], [gone("merged", 1, "feature/x", NOW - MINUTE), gone("closed", 2, "feature/y", NOW - MINUTE)])
        found = self.ships([])
        merged, closed = found[f"pr:{ONE}#1"], found[f"pr:{ONE}#2"]
        self.assertEqual((merged["merged"], merged["progress"], merged["to"]), (True, 1.0, ONE))
        self.assertEqual((closed["closed"], closed["progress"], closed["from"]), (True, 0.0, f"{ONE}@feature/y"))

    def test_negative_control_a_pr_gone_a_day_ago_an_open_pr_of_no_moon_and_one_of_another_host_sail_nowhere(self):
        self.sample([pr(3, "feature/none", {})], [gone("merged", 1, "feature/x", NOW - 25 * 3600), gone("merged", 2, "feature/none", NOW - MINUTE)])
        repos = [*self.planet(), bare(self.repo_path("git.example.org/alpha/one"), ["main", "feature/x"])]
        self.assertEqual(self.read(repos, [], NOW)["ships"], [])

    def test_an_open_pr_wins_over_its_own_older_gone_event(self):
        self.sample([pr(1, "feature/x", {"review_decision": "APPROVED"})], [gone("closed", 1, "feature/x", NOW - MINUTE)])
        ship = self.ships([])[f"pr:{ONE}#1"]
        self.assertEqual((ship["flag"], "closed" in ship), ("approved", False))

    def test_a_pr_without_the_samplers_checks_shows_no_sail_and_waits_at_its_moon(self):
        self.sample([pr(1, "feature/x", {}), pr(2, "feature/y", {"runs": {"first": ["SUCCESS", "BOGUS"], "counts": {"SUCCESS": 2}}})], [])
        found = self.ships([])
        self.assertEqual([(found[key]["sails"], found[key]["progress"]) for key in (f"pr:{ONE}#1", f"pr:{ONE}#2")], [([], 0.0), ([], 0.0)])


class TestDeployShips(ShipCase):
    def test_a_running_deploy_with_a_known_target_is_one_ship_from_its_planet_to_that_station(self):
        self.queue([self.deploy("q-1", f"{INVENTORY} --limit example", {})])
        found = self.ships(self.runs_before())
        self.assertEqual(list(found), ["deploy:q-1"])
        ship = found["deploy:q-1"]
        self.assertEqual((ship["kind"], ship["from"], ship["to"], "failed" in ship), ("deploy", ONE, "host:example", False))
        self.assertEqual(ship["progress"], 0.5)

    def test_a_failed_deploy_is_marked_failed_at_the_end_of_its_lane(self):
        failed = [{"id": "q-2-1", "kind": "deploy", "workdir": str(self.repo_path(ONE)), "start": NOW - 4 * MINUTE, "end": NOW - MINUTE, "exit": 2}]
        self.queue([self.deploy("q-2", f"{INVENTORY} -l example", {})])
        ship = self.ships([*self.runs_before(), *failed])["deploy:q-2"]
        self.assertEqual((ship["to"], ship["failed"], ship["progress"]), ("host:example", True, 1.0))

    def test_negative_control_a_deploy_that_ended_without_a_readable_exit_is_not_failed(self):
        unread = [{"id": "q-4-1", "kind": "deploy", "workdir": str(self.repo_path(ONE)), "start": NOW - 4 * MINUTE, "end": NOW - MINUTE, "exit": "lost"}]
        self.queue([self.deploy("q-4", f"{INVENTORY} -l example", {})])
        self.assertNotIn("deploy:q-4", self.ships([*self.runs_before(), *unread]))

    def test_without_an_earlier_run_the_share_is_unknown(self):
        self.queue([self.deploy("q-3", f"{INVENTORY} --limit=example", {})])
        self.assertIsNone(self.ships([])["deploy:q-3"]["progress"])

    def test_a_queue_job_of_another_kind_a_waiting_or_finished_deploy_and_an_unreadable_target_sail_nowhere(self):
        done = [{"id": "q-9-1", "kind": "deploy", "workdir": str(self.repo_path(ONE)), "start": NOW - 4 * MINUTE, "end": NOW - MINUTE, "exit": 0}]
        entries = [
            {**self.deploy(f"q-{kind}", "make test", {}), "kind": kind} for kind in ("test", "gate", "build", "review")
        ] + [self.deploy("q-8", f"{INVENTORY} --limit example", {"status": "waiting", "granted": None}), self.deploy("q-9", f"{INVENTORY} --limit example", {}),
             self.deploy("q-10", f"{INVENTORY} --limit 'web,db'", {}), self.deploy("q-11", INVENTORY, {}), self.deploy("q-12", f"{INVENTORY} --limit example", {"workdir": "/elsewhere"})]
        self.queue(entries)
        self.assertEqual(self.ships(done), {})


class TestTargetReading(unittest.TestCase):
    def test_the_deploy_rows_own_host_argument_names_the_target(self):
        for cmd in (f"{INVENTORY} --limit example", f"{INVENTORY} -l example", f"{INVENTORY} --limit=example", f"{INVENTORY} -lexample", f"{INVENTORY} -l example --limit other"):
            with self.subTest(cmd=cmd):
                self.assertEqual(ships.target_of(cmd), "example")

    def test_negative_control_a_pattern_a_list_a_group_expression_no_limit_or_broken_quotes_name_none(self):
        for cmd in (f"{INVENTORY} --limit 'web,db'", f"{INVENTORY} --limit 'web:&db'", f"{INVENTORY} -l '*'", f"{INVENTORY} --limit", INVENTORY, f"{INVENTORY} --limit 'example", None):
            with self.subTest(cmd=cmd):
                self.assertIsNone(ships.target_of(cmd))


@unittest.skipUnless(shutil.which("node"), "no node")
class TestDrawnShips(ShipCase):
    def test_the_page_draws_twelve_sails_and_a_red_more_sail_for_twenty_checks(self):
        self.sample([pr(1, "feature/x", runs(["SUCCESS"] * 12, {"SUCCESS": 18, "PENDING": 1, "FAILURE": 1}))], [])
        ship = drawn(self.read(self.planet(), [], NOW))["ships"][f"pr:{ONE}#1"]
        self.assertEqual((ship["sails"], ship["more"]), (["green"] * 12, "red"))

    def test_the_page_puts_half_finished_checks_at_half_the_lane_and_a_merged_pr_on_its_planet(self):
        self.sample([pr(2, "feature/y", runs(["SUCCESS", "PENDING"], {"SUCCESS": 1, "PENDING": 1}))], [gone("merged", 1, "feature/x", NOW - MINUTE)])
        found = drawn(self.read(self.planet(), [], NOW))
        bodies, half, merged = found["bodies"], found["ships"][f"pr:{ONE}#2"], found["ships"][f"pr:{ONE}#1"]
        middle = [(a + b) / 2 for a, b in zip(bodies[f"{ONE}@feature/y"], bodies[ONE], strict=True)]
        self.assertTrue(all(math.isclose(a, b, abs_tol=1e-9) for a, b in zip(half["pos"], middle, strict=True)), (half, middle))
        self.assertTrue(all(math.isclose(a, b, abs_tol=1e-9) for a, b in zip(merged["pos"], bodies[ONE], strict=True)), (merged, bodies[ONE]))

    def test_the_page_draws_a_failed_deploy_with_a_red_lantern_outside_its_station(self):
        failed = [{"id": "q-2-1", "kind": "deploy", "workdir": str(self.repo_path(ONE)), "start": NOW - 4 * MINUTE, "end": NOW - MINUTE, "exit": 2}]
        self.queue([self.deploy("q-1", f"{INVENTORY} --limit example", {}), self.deploy("q-2", f"{INVENTORY} --limit example", {})])
        feed = self.read(self.planet(), [*self.runs_before(), *failed], NOW)
        station = {"id": "host:example", "sun": "github.com/alpha", "type": "server", "health": None, "orbit": {"slot": 0}}
        found = drawn({**feed, "stations": [station]})
        running, waiting, there = found["ships"]["deploy:q-1"], found["ships"]["deploy:q-2"], found["bodies"]["host:example"]
        self.assertEqual((running["lantern"], waiting["lantern"]), (None, "red"))
        self.assertGreater(math.dist(waiting["pos"], there), 0)
        self.assertLess(math.dist(waiting["pos"], there), math.dist(found["bodies"][ONE], there))


if __name__ == "__main__":
    unittest.main()
