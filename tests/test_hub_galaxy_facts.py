from __future__ import annotations

import io
import json
import time
import unittest
from contextlib import redirect_stderr
from unittest import mock
from urllib.parse import quote

import hub_support
import planets
from kvb_orchestrator.galaxy import checkouts, world
from kvb_orchestrator.handler import BODY_LIMIT
from test_hub_galaxy_feed import LOOPBACK, ONE, TWO, GalaxyHubCase
from test_hub_galaxy_model import bare, moon_facts, planet_facts

FACTS = planets.FACTS_ROUTE
WANTED = planets.WANTED_ROUTE


class TestGalaxyFacts(GalaxyHubCase):
    def setUp(self):
        super().setUp()
        root = self.outside / "scan"
        repos = [bare(root / ONE, ["main", "feature/x"]), bare(root / TWO, ["main"])]
        self.tree_file.write_text(json.dumps({"generated_at": hub_support.iso(time.time()), "delete_ready": False, "delete_reason": "", "repos": repos}), encoding="utf-8")
        self.key = self.pair_host(self.pin())

    def wanted(self) -> list[str]:
        status, _, body = self.call("GET", WANTED, None, self.client())
        self.assertEqual(status, 200, body)
        return json.loads(body)["planets"]

    def post(self, payload: object) -> int:
        return self.host_call(self.key, "POST", FACTS, payload)[0]

    def test_a_signed_post_is_what_the_feed_and_the_surface_show_and_the_newest_post_wins(self):
        self.assertEqual(self.post({"planet": ONE, "facts": planet_facts(7, [], {"main": moon_facts(0, 0), "feature/x": moon_facts(2, 3)})}), 200)
        self.assertEqual(self.post({"planet": ONE, "facts": planet_facts(9, [], {"main": moon_facts(0, 0), "feature/x": moon_facts(1, 4)})}), 200)
        feed = self.read(world.VIEW_ROUTE)
        self.assertEqual({one["id"]: one["size"] for one in feed["planets"]}, {ONE: 9, TWO: None})
        self.assertEqual({one["id"]: one["distance"] for one in feed["moons"]}, {f"{ONE}@main": 0, f"{ONE}@feature/x": 5, f"{TWO}@main": None})
        self.assertEqual([self.read(f"{world.SURFACE_ROUTE}?planet={quote(name)}")["checkout"] for name in (ONE, TWO)], [True, False])
        self.assertEqual(self.post({"planet": ONE, "facts": None}), 200)
        self.assertFalse(self.read(f"{world.SURFACE_ROUTE}?planet={quote(ONE)}")["checkout"])

    def test_the_client_asks_for_every_planet_without_facts_then_only_for_the_ones_the_page_reads(self):
        self.assertEqual(self.wanted(), [ONE, TWO])
        for name in (ONE, TWO):
            self.assertEqual(self.post({"planet": name, "facts": planet_facts(1, [], {})}), 200)
        self.assertEqual(self.wanted(), [])
        with mock.patch.object(checkouts, "FRESH_SECONDS", 0):
            self.read(f"{world.SURFACE_ROUTE}?planet={quote(TWO)}")
            self.assertEqual(self.wanted(), [TWO])

    def test_a_malformed_unknown_oversized_unsigned_or_browser_post_changes_nothing(self):
        good = {"planet": ONE, "facts": planet_facts(7, [], {})}
        cases = [
            ({**good, "extra": 1}, 400),
            ({"planet": ONE, "facts": {**planet_facts(7, [], {}), "size": "7"}}, 400),
            ({"planet": ONE, "facts": {**planet_facts(7, [], {}), "size": True}}, 400),
            ({"planet": ONE, "facts": {**planet_facts(7, [], {}), "secret": 1}}, 400),
            ({"planet": ONE, "facts": {**planet_facts(7, [], {}), "moons": {"main": {"ahead": 1}}}}, 400),
            ({"planet": "github.com/alpha/nine", "facts": None}, 404),
        ]
        self.assertEqual([self.post(payload) for payload, _ in cases], [status for _, status in cases])
        body = json.dumps(good).encode()
        unsigned = self.call("POST", FACTS, body, {**self.client(), "Content-Type": "application/json"})[0]
        browser = self.call("POST", FACTS, body, {**self.guard(self.host), "Content-Type": "application/json"})[0]
        page = self.call("GET", WANTED, None, self.guard(self.host))[0]
        oversized = self.call("POST", FACTS, b"", {**self.client(), "Content-Type": "application/json", "Content-Length": str(checkouts.FACTS_LIMIT + 1)})[0]
        self.assertEqual((unsigned, browser, page, oversized), (403, 403, 403, 413))
        self.assertIsNone(self.read(world.VIEW_ROUTE)["planets"][0]["size"])

    def test_facts_past_the_hub_wide_body_limit_pass_up_to_the_facts_limit(self):
        readme = {"path": "README.md", "text": "x" * (2 * BODY_LIMIT), "length": 2 * BODY_LIMIT, "truncated": False}
        self.assertEqual(self.post({"planet": ONE, "facts": {**planet_facts(7, [], {}), "readme": readme}}), 200)
        self.assertEqual(self.read(f"{world.SURFACE_ROUTE}?planet={quote(ONE)}")["readme"]["length"], 2 * BODY_LIMIT)

    def test_the_client_without_a_host_key_posts_nothing_and_exits_0(self):
        tool = self.outside / "secret-tool"
        tool.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        tool.chmod(0o755)
        argv = ["planets", "--port", str(self.port), "--tree", str(self.tree_file), "--secret-tool", str(tool)]
        shown = io.StringIO()
        with mock.patch("sys.argv", argv), redirect_stderr(shown):
            self.assertEqual(planets.main(), 0)
        self.assertIn(planets.NO_HOST_KEY, shown.getvalue())
        self.assertEqual(self.wanted(), [ONE, TWO])

    def test_one_client_run_posts_a_planet_without_a_checkout_as_none(self):
        self.assertEqual(planets.cycle(f"http://{LOOPBACK}:{self.port}", self.key, self.tree_file), [ONE, TWO])
        self.assertEqual(self.wanted(), [])
        self.assertEqual(self.httpd.hub.galaxy_checkouts.shown(), {})


if __name__ == "__main__":
    unittest.main()
