from __future__ import annotations

import json
import shutil
import statistics
import unittest

import test_resources_sample as scratch
from test_queue_thermal_cores import coretemp

THERMAL = scratch.SCRIPT.parents[2] / "skills" / "kvb-org-queue" / "scripts" / "thermal.py"
STEPS = {"hold": {"upper": {"median": 90}, "lower": {"median": 85}}, "light": {"upper": {"median": 88}, "lower": {"median": 83}}}


class TestThermalRows(unittest.TestCase):
    setUp = scratch.TestSamplerInScratchHome.setUp
    sample = scratch.TestSamplerInScratchHome.sample

    def test_a_sample_over_six_core_inputs_writes_every_metric_with_the_step_and_limits_in_force(self):
        shutil.copy(THERMAL, self.queue.with_name(THERMAL.name))
        package, cores = 72.0, [60.0, 61.0, 64.0, 66.0, 70.0, 71.5]
        coretemp(self.sys, 0, package, cores)
        store = {"entries": [], "thermal_step": "light", "thermal_limits": STEPS}
        (self.council / "queue.json").write_text(json.dumps(store), encoding="utf-8")
        self.sample()
        (found,) = [json.loads(line) for line in (self.resources / "samples.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual((found["temp_c"], found["temp_min_c"], found["temp_median_c"], found["temp_max_c"]), (package, min(cores), statistics.median(cores), max(cores)))
        self.assertEqual((found["thermal_step"], found["thermal_limits"]), (store["thermal_step"], store["thermal_limits"]))

    def test_negative_control_without_the_installed_thermal_module_the_core_values_stay_empty(self):
        coretemp(self.sys, 0, 72.0, [60.0, 61.0, 64.0, 66.0, 70.0, 71.5])
        self.sample()
        (found,) = [json.loads(line) for line in (self.resources / "samples.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertFalse([key for key in ("temp_min_c", "temp_median_c", "temp_max_c") if found[key] is not None])
