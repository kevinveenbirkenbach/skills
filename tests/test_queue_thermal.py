from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kvb_org_queue import support as fixtures

THERMAL = fixtures.REPO_ROOT / "skills" / "kvb-org-queue" / "scripts" / "thermal.py"
LIMITS = fixtures.REPO_ROOT / "skills" / "kvb-org-organize" / "scripts" / "limits.py"
BALANCED = {"cpu": (70, 80, 95, 99), "ram": (75, 82, 94, 97), "swap": (20, 60, 90, 97), "disk": (70, 85, 95, 98), "psi": (1, 10, 30, 60)}
HOT = "package 86 °C reaches the cap 85 °C"
HOT_OFF = "no coretemp sensor: thermal gate off"
SHARES = {"j1": {"ram": 1, "cpu": 10}, "j2": {"ram": 1, "cpu": 10}}


def hwmon(root: Path, index: int, name: str, milli: str | None) -> None:
    folder = root / "class" / "hwmon" / f"hwmon{index}"
    folder.mkdir(parents=True)
    (folder / "name").write_text(f"{name}\n", encoding="utf-8")
    if milli is not None:
        (folder / "temp1_input").write_text(f"{milli}\n", encoding="utf-8")


class TestSensor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.thermal = fixtures._load(THERMAL)

    def read(self, *sensors: tuple[int, str, str | None]) -> float | None:
        with tempfile.TemporaryDirectory() as tmp:
            for index, name, milli in sensors:
                hwmon(Path(tmp), index, name, milli)
            return self.thermal.package_temp(Path(tmp))

    def test_the_sensor_is_found_by_its_name_wherever_the_boot_put_its_index(self):
        moved = [self.read((0, "acpitz", "40000"), (index, "coretemp", "86500")) for index in (3, 9)]
        self.assertEqual(moved, [86.5, 86.5])
        self.assertIsNone(self.read((3, "acpitz", "99000")))

    def test_two_coretemp_sensors_give_the_higher_and_an_unreadable_one_is_skipped(self):
        self.assertEqual(self.read((2, "coretemp", "70000"), (5, "coretemp", "91000")), 91.0)
        self.assertEqual(self.read((2, "coretemp", "garbage"), (5, "coretemp", "72000")), 72.0)
        self.assertIsNone(self.read((2, "coretemp", None)))
        self.assertIsNone(self.thermal.package_temp(Path("/nonexistent-sys-root")))


class TestThermalGate(fixtures.Passes, unittest.TestCase):
    def test_a_hot_package_holds_a_job_beside_a_running_one_and_a_cool_one_starts_it(self):
        running = [fixtures.job(1, status="active"), fixtures.job(2)]
        self.assertEqual(self.decide(running, footprints=SHARES, hot=(86.0, 85))["j2"], HOT)
        self.assertIsNone(self.decide(running, footprints=SHARES, hot=(84.0, 85))["j2"])
        self.assertIsNone(self.decide(running, footprints=SHARES, hot=None)["j2"])

    def test_a_light_kind_a_job_alone_and_a_start_now_still_start_when_hot(self):
        light = [fixtures.job(1, status="active"), fixtures.job(2, kind="lint")]
        self.assertIsNone(self.decide(light, footprints=SHARES, light={"lint"}, hot=(95.0, 85))["j2"])
        self.assertEqual(self.decide(light, footprints=SHARES, hot=(95.0, 85))["j2"], "package 95 °C reaches the cap 85 °C")
        self.assertIsNone(self.decide([fixtures.job(2)], footprints=SHARES, hot=(95.0, 85))["j2"])
        started = [fixtures.job(1, status="active"), fixtures.job(2, override={"ts": fixtures.NOW - 30})]
        self.assertIsNone(self.decide(started, footprints=SHARES, hot=(95.0, 85))["j2"])

    def test_a_missing_sensor_turns_the_gate_off_with_one_line_over_three_passes_and_the_thermal_state_names_it(self):
        cfg = {"load_limits": {"temp_cap_c": 80}}
        self.assertEqual(self.queue.thermal_state(cfg, Path("/nonexistent-sys-root")), {"temp_c": None, "temp_cap_c": 80, "note": HOT_OFF})
        with tempfile.TemporaryDirectory() as tmp:
            hwmon(Path(tmp), 4, "coretemp", "88000")
            seen = {}
            for name, root in (("none", Path("/nonexistent-sys-root")), ("sensed", Path(tmp))):
                queue, err = fixtures._load(fixtures.QUEUE), io.StringIO()
                with contextlib.redirect_stderr(err):
                    seen[name] = ([queue.package_heat(cfg, root) for _ in range(3)], err.getvalue())
            self.assertEqual(seen, {"none": ([None] * 3, f"queue: {HOT_OFF}\n"), "sensed": ([(88.0, 80)] * 3, "")})
            self.assertEqual(self.queue.package_heat({"load_limits": {}}, Path(tmp)), (88.0, 85))
            self.assertEqual(self.queue.thermal_state(cfg, Path(tmp)), {"temp_c": 88.0, "temp_cap_c": 80, "note": None})


class TestHoldStderr(unittest.TestCase):
    setUp = fixtures.Commands.setUp
    write_config = fixtures.Commands.write_config
    run_queue = fixtures.Commands.run_queue

    def hold(self, *command: str):
        return self.run_queue("hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--", *command)

    def test_a_hold_without_a_sensor_logs_the_gate_off_once_before_its_command_and_learned_names_it(self):
        self.env["KVB_QUEUE_SYS"] = str(self.base / "no-sys")
        quiet = self.hold("true")
        self.assertEqual((quiet.returncode, quiet.stderr), (0, f"queue: {HOT_OFF}\n"))
        spoken = self.hold(sys.executable, "-c", "import sys; sys.stderr.write('own\\n')")
        self.assertEqual((spoken.returncode, spoken.stderr), (0, f"queue: {HOT_OFF}\nown\n"))
        learned = self.run_queue("learned", "--json")
        self.assertEqual(json.loads(learned.stdout)["thermal"], {"temp_c": None, "temp_cap_c": 85, "note": HOT_OFF})
        hwmon(self.base / "sys", 2, "coretemp", "61000")
        self.env["KVB_QUEUE_SYS"] = str(self.base / "sys")
        self.assertEqual(json.loads(self.run_queue("learned", "--json").stdout)["thermal"], {"temp_c": 61.0, "temp_cap_c": 85, "note": None})
        sensed = self.hold("true")
        self.assertEqual((sensed.returncode, sensed.stderr), (0, ""))


class TestThermalConfig(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.queue = fixtures._load(fixtures.QUEUE)
        cls.limits = fixtures._load(LIMITS)

    def changed(self, key: str, text: str) -> dict | str:
        cfg = {"budget_percent": {"ram": 50, "cpu": 50}, "load_limits": {"band_low": 70, "band_high": 90}, "slot_need_gb": {"test": 1}}
        err = io.StringIO()
        with contextlib.redirect_stderr(err), mock.patch.object(self.queue.watch, "missing", return_value=None):
            try:
                return self.queue.changed_config(cfg, key, text)["load_limits"]
            except SystemExit:
                return err.getvalue()

    def test_the_cap_takes_a_whole_degree_from_60_to_100(self):
        self.assertEqual(self.changed("load_limits.temp_cap_c", "80")["temp_cap_c"], 80)
        for text in ("59", "101", "80.5"):
            with self.subTest(text=text):
                self.assertIn("load_limits.temp_cap_c is a whole °C from 60 to 100", self.changed("load_limits.temp_cap_c", text))

    def test_held_nice_takes_0_or_1(self):
        self.assertEqual(self.changed("load_limits.held_nice", "0")["held_nice"], 0)
        self.assertEqual(self.changed("load_limits.held_nice", "1")["held_nice"], 1)
        self.assertIn("load_limits.held_nice is 1", self.changed("load_limits.held_nice", "2"))
        self.assertIn("must lie above 0", self.changed("load_limits.sample_seconds", "0"))

    def test_the_cap_never_lives_in_limits_json(self):
        valid = {metric: dict(zip(self.limits.LEVELS, row, strict=True)) for metric, row in BALANCED.items()}
        self.assertIsNone(self.limits.problem(valid))
        self.assertIsNotNone(self.limits.problem({**valid, "temp": {"lower": 80, "upper": 85, "stop": 90, "mayday": 95}}))

    def test_the_effective_heat_settings_fill_in_the_defaults(self):
        self.assertEqual(self.queue.heat({"load_limits": {}}), {"temp_cap_c": 85, "held_nice": 1})
        self.assertEqual(self.queue.heat({"load_limits": {"held_nice": 0}}), {"temp_cap_c": 85, "held_nice": 0})


if __name__ == "__main__":
    unittest.main()
