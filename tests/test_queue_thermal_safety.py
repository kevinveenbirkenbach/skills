from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

from kvb_org_queue import support as fixtures
from test_queue_thermal_cores import (
    HARNESS,
    OWN,
    POLL,
    OwnThermal,
    changed,
    coretemp,
    gated,
    written,
)

COOL, SPIKE = [70.0, 80.0, 81.0], [85.0, 95.0, 96.0]
LEGACY = {"temp_cap_c": 90, "light_span_c": 10}
UPPER, LOWER = "load_limits.thermal.hold.upper.package", "load_limits.thermal.hold.lower.package"
LABELLED = {**OWN, "legacy": {**OWN["legacy"], "temp_cap_c": 90}, "presets": {"cool": {**OWN["presets"]["cool"], "legacy": {"temp_cap_c": 80}}}}
COOL_LIMITS = {"band_low": 50, "band_high": 75, "cpu_overbook_percent": 100}


def unreadable(folder: Path, names: tuple[str, ...]) -> None:
    for name in names:
        (folder / name).unlink()
        (folder / name).mkdir()


class TestPollWindow(OwnThermal, unittest.TestCase):
    def passes(self, frames: list[tuple[float, list[float]]]) -> tuple[list[str], dict]:
        view: dict = {}
        steps = []
        for at, cores in frames:
            coretemp(self.root, 0, 60.0, cores)
            hot = self.queue.pass_heat(gated(3), view, self.root, at)
            steps.append(self.queue.heat_step(view, hot))
        return steps, view

    def test_three_holds_polling_inside_one_interval_of_a_spike_add_one_reading_and_start_no_step(self):
        cool = [(index * self.queue.POLL_SECONDS, COOL) for index in range(3)]
        spike = [(3 * self.queue.POLL_SECONDS + offset, SPIKE) for offset in (0.0, 0.5, 1.0)]
        steps, view = self.passes([*cool, *spike, (4 * self.queue.POLL_SECONDS, COOL)])
        self.assertEqual(steps, ["full"] * 7)
        self.assertEqual([reading["at"] for reading in view[self.queue.READINGS]], [2 * self.queue.POLL_SECONDS, 3 * self.queue.POLL_SECONDS, 4 * self.queue.POLL_SECONDS])

    def test_negative_control_the_same_spike_over_three_intervals_starts_the_hold_step(self):
        frames = [(index * self.queue.POLL_SECONDS, SPIKE if index >= 3 else COOL) for index in range(6)]
        self.assertEqual(self.passes(frames)[0], ["full", "full", "full", "full", "none", "none"])


class TestCoreFallback(OwnThermal, unittest.TestCase):
    def held(self, cfg: dict, package: float, cores: list[float], broken: tuple[str, ...]) -> tuple[str, str | None]:
        """Returns:
            (heat_step(), thermal_reason()) of one pass over a fresh /sys stand-in, which self.root names afterwards.
        """
        self.root = self.base / f"sys-{len(list(self.base.iterdir()))}"
        unreadable(coretemp(self.root, 0, package, cores), broken)
        view: dict = {}
        hot = self.queue.pass_heat(cfg, view, self.root, 0.0)
        step = self.queue.heat_step(view, hot)
        return step, self.queue.thermal_reason(hot, step, False)

    def test_missing_or_unreadable_core_inputs_leave_the_package_to_decide_under_the_old_cap(self):
        held = f"package 105 °C reaches the hold step {OWN['legacy']['temp_cap_c']} °C{self.queue.FALLBACK}"
        cases = {"no core input": ([], ()), "every core unreadable": ([100.0, 100.0, 100.0], ("temp2_input", "temp3_input", "temp4_input")),
                 "the hot core unreadable": ([70.0, 70.0, 100.0], ("temp4_input",)), "the hot core label unreadable": ([50.0, 50.0, 100.0], ("temp4_label",))}
        for name, (cores, broken) in cases.items():
            with self.subTest(name):
                self.assertEqual(self.held({}, 105.0, cores, broken), ("none", held))
        self.assertTrue(self.queue.gate_state({}, {}, self.root, 0.0)["fallback"])

    def test_a_package_step_of_the_config_decides_the_fallback(self):
        cfg = {"load_limits": {"thermal": {"hold": {"upper": {"package": 100}, "lower": {"package": 95}}}}}
        self.assertEqual(self.held(cfg, 101.0, [70.0, 100.0], ("temp3_input",)), ("none", f"package 101 °C reaches the hold step 100 °C{self.queue.FALLBACK}"))

    def test_on_the_light_step_the_fallback_ends_the_reason_a_heavy_kind_waits_with(self):
        cap, span = OWN["legacy"]["temp_cap_c"], OWN["legacy"]["light_span_c"]
        package = cap - span + 1
        step, reason = self.held({}, float(package), [], ())
        self.assertEqual((step, reason), ("small", f"package {package} °C is past the light step {cap - span} °C: only light kinds start{self.queue.FALLBACK}"))

    def test_negative_control_readable_cool_cores_keep_the_core_steps_and_the_package_out(self):
        self.assertEqual(self.held({}, 105.0, [50.0, 50.0, 50.0], ()), ("full", None))
        self.assertFalse(self.queue.gate_state({}, {}, self.root, 0.0)["fallback"])


class TestMigration(OwnThermal, unittest.TestCase):
    def decisions(self, cfg: dict) -> dict:
        steps = self.queue.gate_of(cfg).steps
        return {(temp, prior): self.queue.step_of({"package": float(temp), "median": 40.0, "max": 40.0}, steps, prior)
                for temp in range(60, 101) for prior in ("full", "small", "none")}

    def test_the_first_thermal_change_of_an_old_key_host_keeps_every_decision_but_the_edited_value(self):
        done = changed(self.queue, LEGACY, UPPER, "92")
        self.assertNotIn("temp_cap_c", done)
        self.assertEqual(self.queue.gate_of({"load_limits": done}).polls, 1)
        before, after = self.decisions({"load_limits": LEGACY}), self.decisions({"load_limits": done})
        moved = {case for case in before if before[case] != after[case]}
        self.assertEqual(moved, {(90, "full"), (91, "full"), (90, "small"), (91, "small")})

    def test_every_cap_and_span_the_legacy_bounds_allow_stays_settable_once_migrated(self):
        caps, spans = OWN["bounds"]["temp_cap_c"], OWN["bounds"]["light_span_c"]
        for cap, span in ((caps[0], spans[1]), (caps[0], spans[0]), (caps[1], spans[1]), (caps[1], spans[0])):
            legacy = {"temp_cap_c": cap, "light_span_c": span}
            with self.subTest(cap=cap, span=span):
                done = changed(self.queue, legacy, "load_limits.thermal.polls", "1")
                self.assertIsInstance(done, dict, done)
                self.assertEqual(self.queue.gate_of({"load_limits": done}).steps, self.queue.gate_of({"load_limits": legacy}).steps)
        self.assertLess(caps[0] - spans[1] - OWN["legacy"]["hysteresis_c"], OWN["bounds"]["temp_c"][0])

    def test_negative_control_a_core_value_under_temp_c_and_a_package_value_under_the_legacy_floor_stay_refused(self):
        low = OWN["bounds"]["temp_c"][0]
        self.assertIn(f"is a whole °C from {low} to", changed(self.queue, {}, "load_limits.thermal.light.lower.median", str(low - 1)))
        floor = OWN["bounds"]["temp_cap_c"][0] - OWN["bounds"]["light_span_c"][1] - OWN["legacy"]["hysteresis_c"]
        refused = changed(self.queue, {}, UPPER, str(low), LOWER, str(floor - 1))
        self.assertIn(f"{LOWER} is a whole °C from {floor} to", refused)

    def test_a_package_flapping_over_the_raised_upper_stays_held_until_the_old_lower(self):
        cfg = {"load_limits": changed(self.queue, LEGACY, UPPER, "92")}
        view: dict = {}
        steps = []
        lower = LEGACY["temp_cap_c"] - OWN["legacy"]["hysteresis_c"]
        for index, package in enumerate((92.0, 91.0, 92.0, 91.0, lower + 1.0, float(lower))):
            coretemp(self.root, 0, package, [40.0, 40.0])
            steps.append(self.queue.heat_step(view, self.queue.pass_heat(cfg, view, self.root, index * self.queue.POLL_SECONDS)))
        self.assertEqual(steps, ["none", "none", "none", "none", "none", "small"])


class TestPairs(OwnThermal, unittest.TestCase):
    def test_an_upper_without_its_lower_is_refused_and_both_in_one_config_set_land(self):
        self.assertIn(f"{UPPER} has no lower", changed(self.queue, {}, UPPER, "88"))
        self.assertIn(f"{LOWER} has no upper", changed(self.queue, {}, LOWER, "83"))
        done = changed(self.queue, {}, UPPER, "88", LOWER, "83")
        self.assertEqual(done["thermal"], {"hold": {"upper": {"package": 88}, "lower": {"package": 83}}})

    def test_a_light_upper_over_its_hold_upper_and_a_thermal_value_with_another_key_are_refused(self):
        hold = OWN["thermal"]["hold"]["upper"]["median"]
        self.assertIn(f"load_limits.thermal.light.upper.median {hold + 1} °C lies over the hold upper {hold} °C",
                      changed(self.queue, {}, "load_limits.thermal.light.upper.median", str(hold + 1)))
        self.assertIsInstance(changed(self.queue, {}, "load_limits.thermal.light.upper.median", str(hold)), dict)
        self.assertIn("only load_limits.thermal values change together", changed(self.queue, {}, UPPER, "88", "load_limits.band_low", "60"))


    def test_a_step_whose_every_metric_is_switched_off_is_refused(self):
        for step in ("hold", "light"):
            off = {side: dict.fromkeys(OWN["thermal"][step][side]) for side in ("upper", "lower")}
            with self.subTest(step=step):
                self.assertIn(f"load_limits.thermal.{step} has no metric left", self.queue.heat_problem({"load_limits": {"thermal": {step: off}}}))
        kept = {side: {**dict.fromkeys(OWN["thermal"]["hold"][side]), "package": value} for side, value in (("upper", 95), ("lower", 90))}
        self.assertIsNone(self.queue.heat_problem({"load_limits": {"thermal": {"hold": kept}}}))


class TestLabels(OwnThermal, unittest.TestCase):
    def label(self, limits: dict, name: str) -> str:
        return self.queue.strategies.label({"strategy": {"name": name}, "load_limits": limits}, self.queue.shipped())

    def test_an_old_key_host_keeps_the_label_it_had_before_410(self):
        self.use(LABELLED)
        cases = {("balanced", 90): "Balanced", ("balanced", 85): "Custom (from Balanced)", ("cool", 80): "Cool", ("cool", 85): "Custom (from Cool)"}
        for (name, cap), label in cases.items():
            limits = {**(COOL_LIMITS if name == "cool" else {}), "temp_cap_c": cap}
            with self.subTest(name=name, cap=cap):
                self.assertEqual(self.label(limits, name), label)


class TestInForce(fixtures.Commands, unittest.TestCase):
    def ran(self, *args: str) -> subprocess.CompletedProcess:
        command = [sys.executable, "-c", HARNESS, str(fixtures.QUEUE), str(POLL), str(written(self.base / "own", OWN)), *args]
        return subprocess.run(command, cwd=self.base, env=self.env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60, check=False)

    def learned(self) -> dict:
        done = self.ran("learned", "--json")
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_learned_shows_the_old_keys_only_while_they_decide(self):
        shown = self.learned()
        self.assertFalse({"temp_cap_c", "light_span_c"} & {*shown["load_limits"], *shown["thermal"]})
        self.assertEqual(shown["load_limits"]["held_nice"], OWN["held_nice"])
        self.cfg["load_limits"]["temp_cap_c"] = 85
        self.write_config()
        shown = self.learned()
        self.assertEqual((shown["load_limits"]["temp_cap_c"], shown["thermal"]["temp_cap_c"]), (85, 85))

    def test_config_set_takes_several_thermal_values_at_once_and_a_value_after_every_key(self):
        done = self.ran("config", "set", UPPER, "88", LOWER, "83")
        self.assertEqual(done.returncode, 0, done.stderr)
        thermal = json.loads(self.config.read_text(encoding="utf-8"))["load_limits"]["thermal"]
        self.assertEqual(thermal["hold"], {"upper": {"package": 88}, "lower": {"package": 83}})
        odd = self.ran("config", "set", UPPER, "89", LOWER)
        self.assertNotEqual(odd.returncode, 0)
        self.assertIn("a value after every key", odd.stderr)


if __name__ == "__main__":
    unittest.main()
