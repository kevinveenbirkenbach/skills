from __future__ import annotations

import unittest
from pathlib import Path

import hub_support
from kvb_orchestrator import thermalrange


def row(t: float, starts: int, seconds: float, by: dict) -> dict:
    return {"t": t, "thermal_counts": {"starts": {"hold": starts}, "seconds": {"hold": seconds}, "by": {"hold": by}}}


def fan_row(t: float, stage: int) -> dict:
    return {"t": t, "fan_stage": stage}


class TestCounterDifference(unittest.TestCase):
    def test_the_module_is_this_tree_s_hub(self):
        self.assertTrue(Path(thermalrange.__file__).is_relative_to(hub_support.HUB))

    def test_a_range_reads_its_starts_as_the_difference_of_its_first_and_last_row(self):
        rows = [row(0, 4, 100.0, {"median": 3, "max": 1}), row(60, 5, 130.0, {"median": 4, "max": 1}), row(120, 7, 160.0, {"median": 5, "max": 2})]
        hold = thermalrange.summary(rows)["steps"]["hold"]
        first, last = rows[0]["thermal_counts"], rows[-1]["thermal_counts"]
        self.assertEqual(hold["starts"], last["starts"]["hold"] - first["starts"]["hold"])
        self.assertEqual(hold["by"], {metric: last["by"]["hold"][metric] - first["by"]["hold"][metric] for metric in last["by"]["hold"]})
        self.assertEqual(hold["share"], (last["seconds"]["hold"] - first["seconds"]["hold"]) / (rows[-1]["t"] - rows[0]["t"]))

    def test_a_counter_reset_restarts_the_difference_instead_of_going_negative(self):
        rows = [row(0, 6, 300.0, {"median": 4, "max": 2}), row(60, 7, 330.0, {"median": 5, "max": 2}), row(120, 1, 20.0, {"median": 1, "max": 0}), row(180, 2, 50.0, {"median": 1, "max": 1})]
        hold = thermalrange.summary(rows)["steps"]["hold"]
        before = rows[1]["thermal_counts"]["starts"]["hold"] - rows[0]["thermal_counts"]["starts"]["hold"]
        after = rows[3]["thermal_counts"]["starts"]["hold"]
        self.assertEqual(hold["starts"], before + after)
        self.assertGreaterEqual(min(hold["by"].values()), 0)

    def test_a_metric_the_first_row_lacks_counts_from_zero(self):
        rows = [row(0, 0, 0.0, {}), row(60, 1, 30.0, {"median": 1})]
        hold = thermalrange.summary(rows)["steps"]["hold"]
        self.assertEqual(hold["by"]["median"], rows[1]["thermal_counts"]["by"]["hold"]["median"])

    def test_negative_control_a_plain_last_minus_first_goes_negative_on_that_reset(self):
        rows = [row(0, 6, 300.0, {}), row(120, 1, 20.0, {})]
        plain = rows[-1]["thermal_counts"]["starts"]["hold"] - rows[0]["thermal_counts"]["starts"]["hold"]
        self.assertLess(plain, 0)
        self.assertGreaterEqual(thermalrange.summary(rows)["steps"]["hold"]["starts"], 0)


class TestFanStages(unittest.TestCase):
    def test_fan_stages_count_the_changes_into_each_stage_and_the_time_each_held(self):
        rows = [fan_row(0, 1), fan_row(60, 2), fan_row(120, 2), fan_row(240, 1)]
        fan = thermalrange.summary(rows)["fan"]
        self.assertEqual((fan["2"]["starts"], fan["1"]["starts"]), (1, 1))
        self.assertEqual(fan["2"]["share"], (rows[3]["t"] - rows[1]["t"]) / rows[3]["t"])

    def test_rows_without_counters_or_fan_give_empty_tables(self):
        found = thermalrange.summary([{"t": 0}, {"t": 60}])
        self.assertFalse(found["steps"] or found["fan"])
