from __future__ import annotations

import shutil
import unittest

from test_hub_machine_controls import LIMITS_VIEW, MACHINE, page

GATE = MACHINE["thermal"]


@unittest.skipUnless(shutil.which("node"), "no node")
class TestThermalInPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = page(MACHINE, LIMITS_VIEW, False)

    def test_the_temperature_gauge_alone_shows_the_core_median_and_max(self):
        shown = f"median {MACHINE['temp_median_c']:.0f} · second {MACHINE['temp_second_c']:.0f} · max {MACHINE['temp_max_c']:.0f} °C"
        self.assertEqual(self.data["resources"]["cores"], [shown, None, None, None, None])

    def test_the_queue_panel_shows_an_input_per_step_side_and_metric_and_one_for_polls_each_within_the_bounds_of_the_feed(self):
        sides = [(f"{step}.{side}", GATE["steps"][step][side]) for step in ("hold", "light") for side in ("upper", "lower")]
        shown = [[f"{name}.{metric}", str(values[metric]) if metric in values else "", *map(str, GATE["bounds"]["temp_c"]), False]
                 for name, values in sides for metric in ("package", "min", "median", "second", "max")]
        self.assertEqual(self.data["leaf"]["steps"], [*shown, ["polls", str(GATE["polls"]), *map(str, GATE["bounds"]["polls"]), False]])

    def test_the_inputs_follow_bounds_of_the_feed_that_thermal_json_does_not_ship(self):
        bounds = {"temp_c": [30, 120], "polls": [2, 7]}
        steps = page({**MACHINE, "thermal": {**GATE, "bounds": bounds}}, LIMITS_VIEW, False)["leaf"]["steps"]
        self.assertEqual({tuple(row[2:4]) for row in steps[:-1]}, {("30", "120")})
        self.assertEqual(steps[-1][2:4], ["2", "7"])

    def test_the_temperature_gauge_names_the_package_fallback_instead_of_core_values(self):
        shown = page({**MACHINE, "thermal": {**GATE, "fallback": True}}, LIMITS_VIEW, False)["resources"]["cores"][0]
        self.assertNotIn(f"{MACHINE['temp_median_c']:.0f}", shown)
        self.assertIn("package", shown)


if __name__ == "__main__":
    unittest.main()
