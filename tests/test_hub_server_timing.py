from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

from hub_case import HubCase
from kvb_orchestrator import slowlog, timing
from test_hub_galaxy_model import NOW, GalaxyCase

GALAXY_PHASES = {"repos", "context", "planets", "orbits", "ships"}


def slept(seconds: float) -> timing.Phases:
    found = timing.Phases()
    found.started -= seconds
    return found


def entries(header: str) -> dict[str, float]:
    return {name: float(dur.removeprefix("dur=")) for name, dur in (part.strip().split(";") for part in header.split(","))}


class TestPhases(unittest.TestCase):
    def test_the_header_names_the_total_first_and_every_phase_in_milliseconds(self):
        found = timing.begin()
        with timing.phase("repos"):
            time.sleep(0.01)
        with timing.phase("planets"):
            pass
        parsed = entries(found.header())
        self.assertEqual(list(parsed), ["total", "repos", "planets"])
        self.assertGreaterEqual(parsed["repos"], 10.0)
        self.assertGreaterEqual(parsed["total"], parsed["repos"])

    def test_one_phase_run_twice_sums_under_one_name(self):
        found = timing.begin()
        for _ in range(2):
            with timing.phase("ships"):
                time.sleep(0.005)
        self.assertEqual(list(found.spans), ["ships"])
        self.assertGreaterEqual(found.rows()["ships"], 10.0)

    def test_a_phase_outside_a_request_runs_its_block_and_records_nowhere(self):
        timing.CURRENT.set(None)
        with timing.phase("orphan"):
            ran = True
        self.assertTrue(ran)
        self.assertEqual(dict(timing.begin().spans), {})


class TestSlowLog(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.kept = Path(tmp.name)

    def lines(self) -> list[dict]:
        return [json.loads(line) for line in (self.kept / slowlog.SLOW_FILE).read_text(encoding="utf-8").splitlines()]

    def test_a_request_under_the_threshold_leaves_no_line(self):
        self.assertFalse(slowlog.record(self.kept, "GET", "/api/galaxy", 200, slept(slowlog.SLOW_SECONDS / 4)))
        self.assertFalse((self.kept / slowlog.SLOW_FILE).exists())

    def test_a_slow_request_is_kept_with_route_method_status_duration_and_phases(self):
        found = slept(slowlog.SLOW_SECONDS + 1)
        found.add("planets", 2.5)
        self.assertTrue(slowlog.record(self.kept, "GET", "/api/galaxy/surface", 200, found))
        (row,) = self.lines()
        self.assertEqual((row["method"], row["route"], row["status"], row["phases"]), ("GET", "/api/galaxy/surface", 200, {"planets": 2500.0}))
        self.assertGreaterEqual(row["ms"], (slowlog.SLOW_SECONDS + 1) * 1000)
        self.assertAlmostEqual(row["ts"], time.time(), delta=5)

    def test_the_file_keeps_only_the_last_entries_up_to_the_cap(self):
        with unittest.mock.patch.object(slowlog, "SLOW_KEPT", 3):
            for number in range(5):
                slowlog.record(self.kept, "GET", f"/api/n{number}", 200, slept(slowlog.SLOW_SECONDS + 1))
        self.assertEqual([row["route"] for row in self.lines()], ["/api/n2", "/api/n3", "/api/n4"])

    def test_a_route_that_holds_its_request_open_on_purpose_is_never_kept(self):
        for path in ("/mcp", "/api/asks/0123456789abcdef", "/api/decisions/0123456789abcdef"):
            self.assertFalse(slowlog.record(self.kept, "GET", path, 200, slept(slowlog.SLOW_SECONDS + 1)))
        self.assertTrue(slowlog.record(self.kept, "GET", "/api/asks/list", 200, slept(slowlog.SLOW_SECONDS + 1)))

    def test_the_view_lists_the_newest_first_with_the_threshold_and_survives_a_torn_line(self):
        for number in range(2):
            slowlog.record(self.kept, "GET", f"/api/n{number}", 200, slept(slowlog.SLOW_SECONDS + 1))
        with (self.kept / slowlog.SLOW_FILE).open("a", encoding="utf-8") as handle:
            handle.write('{"route": "/torn", "ms"')
        shown = slowlog.view(self.kept)
        self.assertEqual([row["route"] for row in shown["requests"]], ["/api/n1", "/api/n0"])
        self.assertEqual((shown["threshold"], shown["kept"]), (slowlog.SLOW_SECONDS, slowlog.SLOW_KEPT))

    def test_the_view_of_a_hub_that_never_logged_one_is_empty(self):
        self.assertEqual(slowlog.view(self.kept)["requests"], [])


class TestOnTheHub(HubCase):
    def test_every_answer_carries_a_server_timing_header_with_its_total(self):
        status, headers, _ = self.get("/api/galaxy")
        self.assertEqual(status, 200)
        self.assertIn("total", entries(headers["server-timing"]))

    def test_the_galaxy_read_names_its_main_phases_in_the_header(self):
        _, headers, _ = self.get("/api/galaxy")
        self.assertTrue(GALAXY_PHASES <= set(entries(headers["server-timing"])), headers["server-timing"])

    def test_the_surface_and_citadel_reads_name_their_phases(self):
        _, surface, _ = self.get("/api/galaxy/surface?planet=github.com%2Fa%2Fb")
        _, citadel, _ = self.get("/api/galaxy/citadel")
        self.assertTrue({"sources"} <= set(entries(surface["server-timing"])))
        self.assertTrue({"sample", "engine", "archive", "inbox"} <= set(entries(citadel["server-timing"])))

    def test_a_not_found_answer_carries_the_header_too(self):
        status, headers, _ = self.get("/api/no-such-route")
        self.assertEqual(status, 404)
        self.assertIn("server-timing", headers)

    def test_a_slow_read_shows_up_at_api_slow_with_its_route_and_phases_but_not_its_query(self):
        self.kept.chmod(0o555)
        with unittest.mock.patch.object(slowlog, "SLOW_SECONDS", 0.0):
            self.get("/api/galaxy/surface?planet=secret-token")
        status, _, body = self.get(slowlog.SLOW_ROUTE)
        self.assertEqual(status, 200)
        shown = json.loads(body)
        (row,) = [one for one in shown["requests"] if one["route"] == "/api/galaxy/surface"]
        self.assertIn("sources", row["phases"])
        self.assertNotIn("secret-token", json.dumps(shown))

    def test_a_fast_read_is_not_logged(self):
        self.get("/api/galaxy")
        self.assertEqual(json.loads(self.get(slowlog.SLOW_ROUTE)[2])["requests"], [])

    def test_api_slow_refuses_a_foreign_host_like_every_other_read(self):
        status, _, _ = self.call("GET", slowlog.SLOW_ROUTE, None, {"Host": "evil.example"})
        self.assertEqual(status, 403)


class TestGalaxyPhasesOnTheFixture(GalaxyCase):
    def test_the_view_times_each_of_its_phases_on_the_fixture_tree(self):
        found = timing.begin()
        self.read(self.two_owners(), [], NOW)
        rows = found.rows()
        self.assertEqual(set(rows), GALAXY_PHASES)
        self.assertLessEqual(sum(rows.values()), found.elapsed() * 1000 + 1)
        dominant = max(rows, key=rows.get)
        sys.stderr.write(f"fixture galaxy phases (ms): {rows}; dominant: {dominant}\n")
