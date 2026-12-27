from __future__ import annotations

import json
import statistics
import tempfile
import unittest
from pathlib import Path

import resources as sampler
import thermaltrack
from test_queue_thermal_cores import coretemp

REPO = Path(__file__).resolve().parents[1]
QUEUE = REPO / "skills" / "kvb-org-queue" / "scripts" / "queue.py"
STEPS = {"hold": {"upper": {"median": 90}, "lower": {"median": 85}}, "light": {"upper": {"median": 89}, "lower": {"median": 84}}}
COUNTS = {"at": 100.0, "starts": {"hold": 2}, "seconds": {"hold": 60.0}, "by": {"hold": {"median": 2}}}


class TrackCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.sys, self.council = self.base / "sys", self.base / "council"
        self.fan_state = self.base / "fan.json"
        self.council.mkdir()

    def stored(self, fields: dict) -> None:
        (self.council / "queue.json").write_text(json.dumps({"entries": [], **fields}), encoding="utf-8")

    def track(self) -> dict:
        return thermaltrack.track(self.sys, self.council, QUEUE, self.fan_state)


class TestTrackRow(TrackCase):
    def test_six_core_inputs_give_min_median_max_beside_the_queue_step_limits_and_counters(self):
        inputs = [60.0, 61.0, 64.0, 66.0, 70.0, 71.5]
        coretemp(self.sys, 0, 72.0, inputs)
        fields = {"thermal_step": "none", "thermal_limits": STEPS, "thermal_counts": COUNTS}
        self.stored(fields)
        found = self.track()
        self.assertEqual((found["temp_min_c"], found["temp_median_c"], found["temp_max_c"]), (min(inputs), statistics.median(inputs), max(inputs)))
        self.assertLessEqual(fields.items(), found.items())
        self.assertNotIn("fan_stage", found)

    def test_a_fan_state_file_adds_its_stage_and_limits_and_nothing_else(self):
        state = {"stage": 2, "limits": {"on": 85}, "mode": "auto"}
        self.fan_state.write_text(json.dumps(state), encoding="utf-8")
        found = self.track()
        self.assertEqual((found["fan_stage"], found["fan_limits"]), (state["stage"], state["limits"]))
        self.assertNotIn("mode", found)

    def test_without_a_sensor_or_store_every_track_value_is_none(self):
        found = self.track()
        self.assertFalse([key for key, value in found.items() if value is not None])


class TestFolding(unittest.TestCase):
    def test_a_folded_row_keeps_the_last_counters_and_limits_and_averages_the_core_values(self):
        rows = [{"t": 0, "temp_median_c": 60.0, "thermal_counts": {"starts": {"hold": 1}}, "thermal_limits": STEPS},
                {"t": 60, "temp_median_c": 70.0, "thermal_counts": {"starts": {"hold": 3}}, "thermal_limits": STEPS}]
        folded = sampler.mean_row(0, 900, rows)
        self.assertEqual(folded["temp_median_c"], statistics.mean(row["temp_median_c"] for row in rows))
        self.assertEqual((folded["thermal_counts"], folded["thermal_limits"]), (rows[-1]["thermal_counts"], rows[-1]["thermal_limits"]))
