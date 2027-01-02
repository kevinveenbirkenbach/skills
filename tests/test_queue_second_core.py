from __future__ import annotations

import json
import subprocess
import sys
import unittest

import test_queue_thermal_cores as thermal_cores
from kvb_org_queue import support as fixtures

SHIPPED = json.loads(thermal_cores.SHIPPED.read_text(encoding="utf-8"))
LIGHT = SHIPPED["thermal"]["light"]
HOLD = SHIPPED["thermal"]["hold"]
ONE_HOT = [55.0, 58.0, 61.0, 76.0, 97.0]
TWO_HOT = [55.0, 58.0, 61.0, 97.0, 97.0]
WAITS = "core second 97 °C is past the light step 96 °C: only light kinds start"


def light(**sides: dict) -> dict:
    return {"load_limits": {"thermal": {"light": sides}}}


class ShippedThermal(thermal_cores.OwnThermal):
    def setUp(self):
        super().setUp()
        self.use(SHIPPED)

    def steps(self, cfg: dict, cores: list[list[float]]) -> list[str]:
        """Returns:
            The step of every reading of cores, each polled as often as its median spans, so the smoothing has settled.
        """
        polls = SHIPPED["thermal"]["polls"]
        seen, _ = self.polled(cfg, [reading for reading in cores for _ in range(polls)])
        return [step for _, step in seen][polls - 1::polls]


class TestSecondReading(ShippedThermal, unittest.TestCase):
    def test_second_is_the_hottest_core_but_one_over_every_sensor_and_the_only_core_of_a_single_one(self):
        for cores, second in (([[61.0, 97.0, 76.0]], 76.0), ([[50.0, 97.0], [96.0, 40.0]], 96.0), ([[97.0, 97.0, 50.0]], 97.0), ([[72.0]], 72.0)):
            with self.subTest(cores=cores):
                root = self.base / f"sys-{second}-{len(cores)}-{len(cores[0])}"
                for index, temps in enumerate(cores):
                    thermal_cores.coretemp(root, index, 60.0, temps)
                self.assertEqual(self.queue.thermal.readings(root)["second"], second)

    def test_one_spike_of_the_second_core_starts_no_step(self):
        seen, _ = self.polled({}, [ONE_HOT, TWO_HOT, ONE_HOT])
        self.assertEqual([(hot.values["second"], step) for hot, step in seen], [(76.0, "full"), (86.5, "full"), (76.0, "full")])


class TestLightStep(ShippedThermal, unittest.TestCase):
    def test_one_core_at_97_lets_heavy_kinds_start_and_two_start_the_light_step_until_the_second_is_at_its_lower(self):
        lower = float(LIGHT["lower"]["second"])
        cooling = [[55.0, 58.0, 61.0, second, 98.0] for second in (lower + 1, lower)]
        self.assertEqual(self.steps({}, [ONE_HOT, TWO_HOT, *cooling]), ["full", "small", "small", "full"])

    def test_a_heavy_kind_waits_on_two_hot_cores_by_the_name_and_value_of_the_second_and_a_light_one_starts(self):
        seen, _ = self.polled({}, [TWO_HOT])
        [(hot, step)] = seen
        self.assertEqual([self.queue.thermal_reason(hot, step, kind) for kind in (False, True)], [WAITS, None])
        self.assertIn("core second 97 °C, core max 97 °C over", self.queue.heat_line(hot, step))

    def test_one_core_at_the_upper_of_the_hold_step_still_starts_nothing(self):
        upper = float(HOLD["upper"]["max"])
        cores = [55.0, 58.0, 61.0, 76.0, upper]
        self.assertEqual(self.steps({}, [cores]), ["none"])
        seen, _ = self.polled({}, [cores])
        [(hot, step)] = seen
        self.assertEqual(self.queue.thermal_reason(hot, step, True), f"core max {upper:.0f} °C reaches the hold step {upper:.0f} °C")


class TestOwnMax(ShippedThermal, unittest.TestCase):
    def test_a_config_with_its_own_max_in_the_light_step_keeps_the_steps_it_had(self):
        before = {"upper": {"median": 82, "max": 96}, "lower": {"median": 77, "max": 91}}
        cases = {
            "both": ({"upper": {"max": 93}, "lower": {"max": 88}}, {"upper": {"median": 82, "max": 93}, "lower": {"median": 77, "max": 88}}),
            "upper alone": ({"upper": {"max": 98}}, {"upper": {"median": 82, "max": 98}, "lower": before["lower"]}),
            "a whole preset": (before, before),
            "switched off": ({"upper": {"max": None}, "lower": {"max": None}}, {"upper": {"median": 82}, "lower": {"median": 77}}),
        }
        for name, (own, steps) in cases.items():
            with self.subTest(name):
                self.assertEqual(self.queue.gate_of(light(**own)).steps, {"hold": HOLD, "light": steps})
        self.assertEqual(self.steps(light(upper={"max": 96}, lower={"max": 91}), [ONE_HOT]), ["small"])

    def test_negative_control_a_config_that_names_another_value_takes_the_second_core(self):
        gate = self.queue.gate_of(light(upper={"median": 80}))
        self.assertEqual(gate.steps["light"], {"upper": {"median": 80, "second": LIGHT["upper"]["second"]}, "lower": LIGHT["lower"]})


class TestConfigSetSecond(ShippedThermal, unittest.TestCase):
    def in_force(self, limits: dict, *pairs: str) -> dict:
        found = thermal_cores.changed(self.queue, limits, *(f"load_limits.thermal.{word}" if at % 2 == 0 else word for at, word in enumerate(pairs)))
        self.assertIsInstance(found, dict, found)
        return self.queue.gate_of({"load_limits": found}).steps["light"]

    def test_a_max_set_beside_the_shipped_second_leaves_the_second_in_force(self):
        steps = self.in_force({}, "light.upper.max", "98", "light.lower.max", "93")
        self.assertEqual(steps, {"upper": {**LIGHT["upper"], "max": 98}, "lower": {**LIGHT["lower"], "max": 93}})

    def test_a_second_set_beside_an_own_max_leaves_both_sides_of_the_max_in_force(self):
        steps = self.in_force({"thermal": {"light": {"upper": {"max": 95}}}}, "light.upper.second", "90", "light.lower.second", "85")
        self.assertEqual(steps, {"upper": {"median": 82, "second": 90, "max": 95}, "lower": {"median": 77, "second": 85, "max": 91}})

    def test_a_light_second_over_the_max_of_the_hold_step_is_refused(self):
        found = thermal_cores.changed(self.queue, {}, "load_limits.thermal.light.upper.second", str(HOLD["upper"]["max"] + 1))
        self.assertIn(f"load_limits.thermal.light.upper.second {HOLD['upper']['max'] + 1} °C lies over the hold upper {HOLD['upper']['max']} °C", found)


class TestHoldOfAHeavyKind(fixtures.Commands, unittest.TestCase):
    def harnessed(self, *args: str) -> list[str]:
        return [sys.executable, "-c", thermal_cores.HARNESS, str(fixtures.QUEUE), str(thermal_cores.POLL), str(thermal_cores.SHIPPED), *args]

    def warm(self, cores: list[float]) -> None:
        thermal_cores.coretemp(self.base / "hot-sys", 0, 60.0, cores)
        self.env["KVB_QUEUE_SYS"] = str(self.base / "hot-sys")

    def hold(self, name: str) -> tuple[subprocess.Popen, object, object]:
        ran, err = self.base / name, self.base / f"{name}.err"
        with open(err, "w", encoding="utf-8") as handle:
            hold = subprocess.Popen(self.harnessed("hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--", "touch", str(ran)),
                                    cwd=self.base, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=handle)
        self.addCleanup(hold.wait)
        self.addCleanup(hold.kill)
        return hold, ran, err

    def test_it_runs_beside_one_hot_core_and_waits_for_the_second_of_two(self):
        self.cfg["load_limits"]["thermal"] = {"polls": 1}
        self.write_config()
        self.warm(ONE_HOT)
        hold, ran, err = self.hold("one")
        self.assertEqual(hold.wait(timeout=30), 0, err.read_text(encoding="utf-8"))
        self.assertTrue(ran.exists())
        self.warm(TWO_HOT)
        hold, ran, err = self.hold("two")
        self.wait_for(lambda: WAITS in err.read_text(encoding="utf-8"))
        self.assertFalse(ran.exists())
        listed = subprocess.run(self.harnessed("list"), cwd=self.base, env=self.env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60, check=False)
        self.assertIn("core second 97 °C", listed.stdout, listed.stderr)
        self.warm(ONE_HOT)
        self.assertEqual(hold.wait(timeout=30), 0, err.read_text(encoding="utf-8"))
        self.assertTrue(ran.exists())


if __name__ == "__main__":
    unittest.main()
