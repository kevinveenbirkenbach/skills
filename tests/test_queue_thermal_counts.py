from __future__ import annotations

import json
import unittest

import test_queue_thermal_safety as safety
import thermaltrack
from kvb_org_queue import support as fixtures
from test_queue_thermal_cores import OwnThermal, coretemp, gated

COOL = [70.0, 75.0, 80.0]
BY_MEDIAN = [80.0, 91.0, 92.0]
BY_MAX = [70.0, 80.0, 99.5]
LIGHT = [70.0, 89.5, 90.0]


class TestThermalCounts(OwnThermal, unittest.TestCase):
    def passes(self, view: dict, cores: list[list[float]], start: float) -> None:
        for index, reading in enumerate(cores):
            now = start + index * self.queue.POLL_SECONDS
            coretemp(self.root, 0, 60.0, reading)
            self.queue.heat_step(view, self.queue.pass_heat(gated(1), view, self.root, now), now)

    def test_a_hold_between_two_rows_counts_its_start_its_seconds_and_the_metric_that_started_it(self):
        view: dict = {}
        self.passes(view, [COOL, BY_MEDIAN, COOL], 0.0)
        counts = view[self.queue.COUNTS]
        self.assertEqual(counts["starts"], {"hold": 1})
        self.assertEqual(counts["seconds"], {"hold": self.queue.POLL_SECONDS})
        self.assertEqual(counts["by"], {"hold": {"median": 1}})

    def test_each_metric_counts_the_starts_it_caused_per_step(self):
        view: dict = {}
        self.passes(view, [COOL, BY_MEDIAN, COOL, BY_MAX, COOL, BY_MEDIAN, COOL, LIGHT, COOL], 0.0)
        counts = view[self.queue.COUNTS]
        self.assertEqual(counts["starts"], {"hold": 3, "light": 1})
        self.assertEqual(counts["by"], {"hold": {"median": 2, "max": 1}, "light": {"median": 1}})

    def test_the_counters_survive_a_restart_through_the_stored_view(self):
        view: dict = {}
        self.passes(view, [COOL, BY_MEDIAN, COOL], 0.0)
        stored = json.loads(json.dumps(view))
        self.passes(stored, [BY_MAX, COOL], start=10 * self.queue.POLL_SECONDS)
        self.assertEqual(stored[self.queue.COUNTS]["starts"], {"hold": 2})
        self.assertEqual(stored[self.queue.COUNTS]["by"], {"hold": {"median": 1, "max": 1}})

    def test_a_poll_leaves_the_steps_in_force_for_the_sampler(self):
        view: dict = {}
        self.passes(view, [COOL], 0.0)
        self.assertEqual(view[self.queue.THERMAL_LIMITS], self.queue.gate_of(gated(1)).steps)

    def test_negative_control_a_pass_without_now_counts_nothing(self):
        view: dict = {}
        for reading in (COOL, BY_MEDIAN):
            coretemp(self.root, 0, 60.0, reading)
            self.queue.heat_step(view, self.queue.pass_heat(gated(1), view, self.root, 0.0))
        self.assertNotIn(self.queue.COUNTS, view)


class TestConfigSetLimits(fixtures.Commands, unittest.TestCase):
    ran = safety.TestInForce.ran

    def test_a_threshold_set_through_config_set_reaches_the_store_the_sampler_reads(self):
        done = self.ran("config", "set", safety.UPPER, "88", safety.LOWER, "83")
        self.assertEqual(done.returncode, 0, done.stderr)
        stored = json.loads((self.root / "queue.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["thermal_limits"]["hold"]["upper"]["package"], 88)
        self.assertEqual(stored["thermal_limits"]["hold"]["lower"]["package"], 83)
        row = thermaltrack.track(self.root / "sys", self.root, fixtures.QUEUE, self.root / "no-fan.json")
        self.assertEqual(row["thermal_limits"], stored["thermal_limits"])
