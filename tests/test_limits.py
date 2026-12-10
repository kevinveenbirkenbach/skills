"""Exercise the council limits file of requirement 083: its checks, the last valid copy, and queue and watch reading it."""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kvb_org_queue import support as fixtures

LIMITS_PY = fixtures.REPO_ROOT / "skills" / "kvb-org-organize" / "scripts" / "limits.py"
WATCH = fixtures.REPO_ROOT / "skills" / "kvb-org-organize" / "scripts" / "watch.py"
SHIPPED = fixtures.REPO_ROOT / "skills" / "kvb-org-organize" / "config.default.json"
LIMITS = {
    "cpu": {"lower": 60, "upper": 80, "stop": 95, "mayday": 99},
    "ram": {"lower": 65, "upper": 70, "stop": 80, "mayday": 95},
    "swap": {"lower": 20, "upper": 50, "stop": 75, "mayday": 90},
    "disk": {"lower": 50, "upper": 80, "stop": 90, "mayday": 95},
    "psi": {"lower": 2, "upper": 10, "stop": 30, "mayday": 60},
}
TOTALS = {"cpu": 16, "ram": 64.0, "swap": 8.0, "disk": 1000.0}
MIXED = {
    **LIMITS,
    "cpu": {"lower": {"value": 8, "unit": "cores"}, "upper": 80, "stop": {"value": 15.2, "unit": "cores"}, "mayday": 99},
    "ram": {"lower": {"value": 22.4, "unit": "GB"}, "upper": 70, "stop": {"value": 12.8, "unit": "GB"}, "mayday": 95},
    "disk": {"lower": 50, "upper": {"value": 200, "unit": "GB"}, "stop": {"value": 20, "unit": "GB"}, "mayday": {"value": 5, "unit": "GB"}},
}
ALL_GB = {"lower": {"value": 300, "unit": "GB"}, "upper": {"value": 150, "unit": "GB"}, "stop": {"value": 20, "unit": "GB"}, "mayday": {"value": 5, "unit": "GB"}}
CALM = {"available": 50.0, "swap_free": 80.0, "psi_some": 1.0, "psi_full": 0.0, "swap_out_mb_min": None, "container_swap_gb": 0.0}


def broken(metric: str, level: str, value: object) -> dict:
    data = copy.deepcopy(LIMITS)
    data[metric][level] = value
    return data


class Council(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.file = self.root / "limits.json"
        self.last = self.root / "limits.last.json"

    def write(self, data: object) -> None:
        self.file.write_text(json.dumps(data), encoding="utf-8")


class TestLimitsFile(Council):
    @classmethod
    def setUpClass(cls):
        cls.limits = fixtures._load(LIMITS_PY)

    def test_every_metric_needs_its_four_levels_as_percents_in_strict_order(self):
        self.assertIsNone(self.limits.problem(LIMITS))
        order = "breaks lower < upper < stop < mayday"
        cases = {
            "ram upper at its lower": (broken("ram", "upper", 65), f"ram {order}"),
            "psi stop above mayday": (broken("psi", "stop", 61), f"psi {order}"),
            "disk above 100": (broken("disk", "mayday", 101), "disk holds a value that is no percent from 0 to 100"),
            "cpu below 0": (broken("cpu", "lower", -1), "cpu holds a value that is no percent from 0 to 100"),
            "swap as text": (broken("swap", "upper", "50"), "swap holds a value that is no percent from 0 to 100"),
            "swap as bool": (broken("swap", "lower", True), "swap holds a value that is no percent from 0 to 100"),
            "cpu nan": (broken("cpu", "upper", float("nan")), "cpu holds a value that is no percent from 0 to 100"),
        }
        for name, (data, why) in cases.items():
            with self.subTest(name):
                self.assertEqual(self.limits.problem(data), why)
        shape = "the limits are no object of exactly cpu, ram, swap, disk, psi"
        self.assertEqual(self.limits.problem({k: v for k, v in LIMITS.items() if k != "psi"}), shape)
        self.assertEqual(self.limits.problem({**LIMITS, "gpu": LIMITS["cpu"]}), shape)
        self.assertEqual(self.limits.problem([LIMITS]), shape)
        self.assertEqual(self.limits.problem({**LIMITS, "ram": {**LIMITS["ram"], "uper": 70}}), "ram holds not exactly lower, upper, stop, mayday")

    def test_without_the_file_the_config_applies_and_a_valid_one_is_kept_as_the_last_copy(self):
        self.assertEqual(self.limits.read(self.root, None, True), (None, None))
        self.assertFalse(self.last.exists())
        self.write(LIMITS)
        self.assertEqual(self.limits.read(self.root, None, True), (LIMITS, None))
        self.assertEqual(json.loads(self.last.read_text(encoding="utf-8")), LIMITS)
        self.file.unlink()
        self.assertEqual(self.limits.read(self.root, None, True), (None, None))
        self.assertTrue(self.last.exists())

    def test_a_refused_file_keeps_the_previous_valid_limits_in_force(self):
        self.write(LIMITS)
        self.limits.read(self.root, None, True)
        self.write(broken("ram", "lower", 75))
        held, why = self.limits.read(self.root, None, True)
        self.assertEqual(held, LIMITS)
        self.assertEqual(why, f"{self.file} is refused: ram breaks lower < upper < stop < mayday; "
                              f"the last valid copy {self.last} stays in force")
        self.assertEqual(json.loads(self.last.read_text(encoding="utf-8")), LIMITS)
        self.file.write_text("{half", encoding="utf-8")
        held, why = self.limits.read(self.root, None, True)
        self.assertEqual(held, LIMITS)
        self.assertTrue(why.startswith(f"{self.file} is unreadable ("), why)
        tighter = broken("ram", "upper", 68)
        self.write(tighter)
        self.assertEqual(self.limits.read(self.root, None, True), (tighter, None))
        self.assertEqual(json.loads(self.last.read_text(encoding="utf-8")), tighter)

    def test_a_refused_file_without_a_valid_copy_leaves_the_config_in_force(self):
        self.write(broken("cpu", "stop", 100.5))
        held, why = self.limits.read(self.root, None, True)
        self.assertIsNone(held)
        self.assertTrue(why.endswith("; no valid copy is kept, so the config applies"), why)
        self.last.write_text(json.dumps(broken("cpu", "stop", 50)), encoding="utf-8")
        self.assertIsNone(self.limits.read(self.root, None, True)[0])

    def test_applied_maps_the_levels_onto_the_config_keys_their_readers_use(self):
        cfg = json.loads(SHIPPED.read_text(encoding="utf-8"))
        self.assertIs(self.limits.applied(cfg, None, TOTALS), cfg)
        out = self.limits.applied(cfg, LIMITS, TOTALS)
        self.assertEqual(out[self.limits.KEY], LIMITS)
        self.assertEqual((out["load_limits"]["cpu_percent"], out["load_limits"]["mem_percent"]), (95, 80))
        self.assertEqual(out["load_limits"]["sample_seconds"], cfg["load_limits"]["sample_seconds"])
        self.assertEqual(out["memory_limits"]["warn"], {**cfg["memory_limits"]["warn"], "available": 30, "swap_free": 50, "psi_some": 10})
        self.assertEqual(out["memory_limits"]["stop"], {**cfg["memory_limits"]["stop"], "available": 20, "swap_free": 25, "psi_some": 30})
        self.assertEqual(out["thresholds_gb"], {"warn": 200.0, "stop": 100.0, "critical": 50.0})
        self.assertEqual(self.limits.applied(cfg, LIMITS, None)["thresholds_gb"], cfg["thresholds_gb"])
        self.assertEqual(self.limits.applied({"memory_limits": "x"}, LIMITS, None), {"memory_limits": "x", self.limits.KEY: LIMITS})


class TestUnits(Council):
    @classmethod
    def setUpClass(cls):
        cls.limits = fixtures._load(LIMITS_PY)

    def test_a_file_mixing_percent_and_absolute_levels_loads_and_converts_at_the_current_total(self):
        self.assertIsNone(self.limits.problem(MIXED, TOTALS))
        self.write(MIXED)
        self.assertEqual(self.limits.read(self.root, TOTALS, True), (MIXED, None))
        self.assertEqual(json.loads(self.last.read_text(encoding="utf-8")), MIXED)
        shares = self.limits.resolved(MIXED, TOTALS)
        self.assertEqual(shares["cpu"]["lower"], 50)
        self.assertAlmostEqual(shares["cpu"]["stop"], 95)
        self.assertAlmostEqual(shares["ram"]["lower"], 65)
        self.assertAlmostEqual(shares["ram"]["stop"], 80)
        self.assertEqual([shares["disk"][level] for level in self.limits.LEVELS], [50, 80, 98, 99.5])

    def test_a_flipped_or_broken_order_in_percent_of_the_total_is_refused(self):
        order = "breaks lower < upper < stop < mayday"
        rising_gb = {"lower": {"value": 5, "unit": "GB"}, "upper": {"value": 20, "unit": "GB"}, "stop": {"value": 150, "unit": "GB"}, "mayday": {"value": 300, "unit": "GB"}}
        cases = {
            "GB free written in rising order": ({**LIMITS, "disk": rising_gb}, f"disk {order}"),
            "ram stop in GB below its upper percent": (broken("ram", "stop", {"value": 30, "unit": "GB"}), f"ram {order}"),
            "cpu upper in cores above its stop": (broken("cpu", "upper", {"value": 15.5, "unit": "cores"}), f"cpu {order}"),
        }
        for name, (data, why) in cases.items():
            with self.subTest(name):
                self.assertEqual(self.limits.problem(data, TOTALS), why)
        self.assertIsNone(self.limits.problem({**LIMITS, "disk": ALL_GB}, TOTALS))
        self.assertEqual(self.limits.problem(broken("disk", "lower", {"value": 2000, "unit": "GB"}), TOTALS), "disk holds a level beyond its current total")
        self.assertEqual(self.limits.problem(broken("cpu", "mayday", {"value": 17, "unit": "cores"}), TOTALS), "cpu holds a level beyond its current total")
        self.assertEqual(self.limits.problem(broken("disk", "stop", {"value": -1, "unit": "GB"}), TOTALS), "disk holds a value in GB that is no number from 0 up")
        self.assertEqual(self.limits.problem(broken("disk", "stop", {"value": 20}), TOTALS), "disk holds a level that is no object of exactly value, unit")
        self.assertEqual(self.limits.problem(broken("cpu", "stop", {"value": 4, "unit": "GB"}), TOTALS), "cpu holds a level whose unit is not one of percent, cores")

    def test_bare_percent_numbers_load_with_the_same_levels_as_before(self):
        self.assertIsNone(self.limits.problem(LIMITS, TOTALS))
        self.assertIsNone(self.limits.problem(LIMITS, None))
        self.write(LIMITS)
        self.assertEqual(self.limits.read(self.root, TOTALS, True), (LIMITS, None))
        self.assertEqual(self.limits.resolved(LIMITS, TOTALS), LIMITS)
        self.assertEqual(self.limits.resolved(LIMITS, None), LIMITS)
        self.assertIsNone(self.limits.problem(broken("ram", "upper", {"value": 70, "unit": "percent"}), TOTALS))

    def test_a_psi_level_with_an_absolute_unit_is_refused(self):
        for unit in ("GB", "cores"):
            with self.subTest(unit=unit):
                self.assertEqual(self.limits.problem(broken("psi", "stop", {"value": 30, "unit": unit}), TOTALS),
                                 "psi holds a level whose unit is not one of percent")

    def test_without_its_total_no_absolute_level_passes(self):
        unknown = "disk holds a level in GB while its current total is unknown"
        self.assertEqual(self.limits.problem({**LIMITS, "disk": ALL_GB}, None), unknown)
        self.assertEqual(self.limits.problem({**LIMITS, "disk": ALL_GB}, {**TOTALS, "disk": None}), unknown)
        self.assertIsNone(self.limits.problem({**LIMITS, "disk": ALL_GB}, TOTALS))
        self.assertEqual(self.limits.problem(MIXED, None), "cpu holds a level in cores while its current total is unknown")
        self.assertEqual(self.limits.problem({**LIMITS, "disk": MIXED["disk"]}, None), unknown)
        self.assertEqual(self.limits.problem(broken("swap", "stop", {"value": 1, "unit": "GB"}), {**TOTALS, "swap": 0}),
                         "swap holds a level in GB while its current total is unknown")

    def test_applied_takes_the_percent_of_each_level_and_the_disk_stages_in_gb_free(self):
        cfg = json.loads(SHIPPED.read_text(encoding="utf-8"))
        out = self.limits.applied(cfg, MIXED, TOTALS)
        self.assertAlmostEqual(out["load_limits"]["cpu_percent"], 95)
        self.assertAlmostEqual(out["load_limits"]["mem_percent"], 80)
        self.assertAlmostEqual(out["memory_limits"]["stop"]["available"], 20)
        self.assertEqual(out["thresholds_gb"], {"warn": 200, "stop": 20, "critical": 5})
        self.assertEqual(self.limits.applied(cfg, {**LIMITS, "disk": ALL_GB}, TOTALS)["thresholds_gb"], {"warn": 150, "stop": 20, "critical": 5})


WATCH_TOTALS = {"cpu": 8, "ram": 32.0, "swap": 8.0, "disk": 1000.0}
HUB_TOTALS = {"cpu": 8, "ram": 32.0, "swap": 8.0, "disk": None}
HUGE = {**LIMITS, "disk": {"lower": {"value": 5000, "unit": "GB"}, "upper": {"value": 4000, "unit": "GB"}, "stop": {"value": 3000, "unit": "GB"}, "mayday": {"value": 2000, "unit": "GB"}}}
MIXED_DISK = {**LIMITS, "disk": {"lower": 70, "upper": {"value": 100, "unit": "GB"}, "stop": 95, "mayday": {"value": 10, "unit": "GB"}}}


class TestWatchAndHubAgree(Council):
    @classmethod
    def setUpClass(cls):
        cls.limits = fixtures._load(LIMITS_PY)

    def test_a_hub_read_never_writes_the_last_copy_or_the_totals_and_the_watch_keeps_both(self):
        self.write(LIMITS)
        self.assertEqual(self.limits.read(self.root, HUB_TOTALS, False), (LIMITS, None))
        self.assertEqual(self.limits.viewed(self.root, HUB_TOTALS), (LIMITS, None, []))
        self.assertEqual(sorted(path.name for path in self.root.iterdir()), ["limits.json"])
        self.assertEqual(self.limits.read(self.root, WATCH_TOTALS, True), (LIMITS, None))
        self.assertEqual(json.loads(self.last.read_text(encoding="utf-8")), LIMITS)
        self.assertIsNone(self.limits.facts(self.root))
        self.limits.publish(self.root, {**WATCH_TOTALS, "gpu": 1})
        self.assertEqual(self.limits.facts(self.root), WATCH_TOTALS)

    def test_gb_disk_levels_beyond_the_disk_the_watch_refuses_never_replace_its_last_copy(self):
        self.write(LIMITS)
        self.limits.read(self.root, WATCH_TOTALS, True)
        self.limits.publish(self.root, WATCH_TOTALS)
        self.write(HUGE)
        held, why = self.limits.read(self.root, WATCH_TOTALS, True)
        self.assertEqual((held, why.split(": ", 1)[1].split(";")[0]), (LIMITS, "disk holds a level beyond its current total"))
        held, why = self.limits.read(self.root, HUB_TOTALS, False)
        self.assertEqual((held, why.split(": ", 1)[1].split(";")[0]), (LIMITS, "disk holds a level in GB while its current total is unknown"))
        self.assertEqual(self.limits.viewed(self.root, HUB_TOTALS), (HUGE, None, ["disk"]))
        self.assertEqual(json.loads(self.last.read_text(encoding="utf-8")), LIMITS)
        self.assertEqual(self.limits.read(self.root, WATCH_TOTALS, True)[0], LIMITS)
        self.assertEqual(self.limits.viewed(self.root, self.limits.facts(self.root))[1:], (f"{self.file} is refused: disk holds a level beyond its current total; the last valid copy {self.last} stays in force", []))

    def test_the_hub_over_the_watch_totals_gives_the_watch_verdict_for_every_case(self):
        self.limits.publish(self.root, WATCH_TOTALS)
        hub = self.limits.facts(self.root)
        cases = (LIMITS, HUGE, MIXED_DISK, {**LIMITS, "disk": ALL_GB}, MIXED,
                 {**LIMITS, "swap": {"lower": {"value": 6, "unit": "GB"}, "upper": {"value": 4, "unit": "GB"}, "stop": {"value": 2, "unit": "GB"}, "mayday": {"value": 1, "unit": "GB"}}})
        for number, data in enumerate(cases):
            with self.subTest(case=number):
                self.assertEqual(self.limits.problem(data, hub), self.limits.problem(data, WATCH_TOTALS))
        self.assertIsNone(self.limits.problem(MIXED_DISK, hub))
        self.assertIsNotNone(self.limits.problem(HUGE, hub))

    def test_without_the_disk_total_the_hub_never_accepts_what_the_watch_refuses(self):
        for data in (HUGE, MIXED_DISK, {**LIMITS, "disk": ALL_GB}):
            with self.subTest(disk=data["disk"]):
                self.assertIsNotNone(self.limits.problem(data, HUB_TOTALS))
                self.assertEqual(self.limits.unverified(data, HUB_TOTALS), ["disk"])
        self.assertEqual(self.limits.unverified(LIMITS, HUB_TOTALS), [])
        self.assertEqual(self.limits.unverified({**HUGE, "psi": {**LIMITS["psi"], "stop": 61}}, HUB_TOTALS), [])
        self.assertEqual(self.limits.unverified(HUGE, WATCH_TOTALS), [])

    def test_the_applied_disk_stages_come_only_from_limits_the_watch_checked(self):
        cfg = {"thresholds_gb": {"warn": 1, "stop": 2, "critical": 3}}
        self.write(HUGE)
        held, _ = self.limits.read(self.root, HUB_TOTALS, False)
        self.assertEqual(self.limits.applied(cfg, held, HUB_TOTALS)["thresholds_gb"], cfg["thresholds_gb"])

    def test_facts_refuse_a_file_of_another_shape(self):
        facts = self.root / self.limits.FACTS
        for text in ("{half", "[]", json.dumps({"cpu": 8}), json.dumps({**WATCH_TOTALS, "disk": -1}), json.dumps({**WATCH_TOTALS, "disk": True})):
            with self.subTest(text=text):
                facts.write_text(text, encoding="utf-8")
                self.assertIsNone(self.limits.facts(self.root))
        facts.write_text(json.dumps({**WATCH_TOTALS, "disk": None}), encoding="utf-8")
        self.assertEqual(self.limits.facts(self.root), HUB_TOTALS)
        written = facts.stat().st_mtime
        self.assertEqual(self.limits.facts_age(self.root, written + 30), 30)
        facts.unlink()
        self.assertIsNone(self.limits.facts_age(self.root, written))
        facts.symlink_to(self.root / "limits.json")
        self.assertIsNone(self.limits.facts_age(self.root, written))

    def test_a_level_is_looser_once_its_percent_of_the_total_rises(self):
        gb = {"value": 20, "unit": "GB"}
        self.assertTrue(self.limits.looser("disk", {"value": 15, "unit": "GB"}, gb, TOTALS))
        self.assertFalse(self.limits.looser("disk", {"value": 25, "unit": "GB"}, gb, TOTALS))
        self.assertFalse(self.limits.looser("disk", 98, gb, TOTALS))
        self.assertTrue(self.limits.looser("disk", 99, gb, TOTALS))
        self.assertTrue(self.limits.looser("disk", {"value": 15, "unit": "GB"}, gb, None))
        self.assertTrue(self.limits.looser("disk", 98, gb, None))

    def test_totals_reads_the_cores_the_memory_and_the_disk_of_this_host(self):
        meminfo = self.root / "meminfo"
        meminfo.write_text("MemTotal:       62500000 kB\nSwapTotal:       0 kB\n", encoding="utf-8")
        with mock.patch.object(self.limits, "MEMINFO", meminfo), mock.patch.object(self.limits.os, "cpu_count", return_value=12):
            found = self.limits.totals(str(self.root))
            self.assertEqual(self.limits.totals(None)["disk"], None)
        self.assertEqual((found["cpu"], found["ram"], found["swap"]), (12, 64.0, 0.0))
        self.assertGreater(found["disk"], 0)


class TestReaders(Council):
    def setUp(self):
        super().setUp()
        self.watch = fixtures._load(WATCH)
        self.watch.ROOT = self.root
        self.cfg = {**json.loads(SHIPPED.read_text(encoding="utf-8")), "disk": str(self.root)}

    def test_watch_reads_its_memory_stages_and_disk_stages_from_the_file(self):
        self.assertEqual(self.watch.memory_stage(CALM | {"available": 25.0}, self.cfg), "ok")
        self.assertEqual(self.watch.memory_stage(CALM | {"psi_some": 35.0}, self.cfg), "warn")
        self.write(LIMITS)
        cfg, why = self.watch.with_limits(self.cfg)
        self.assertIsNone(why)
        self.assertEqual(self.watch.memory_stage(CALM | {"available": 25.0}, cfg), "warn")
        self.assertEqual(self.watch.memory_stage(CALM | {"available": 15.0}, cfg), "stop")
        self.assertEqual(self.watch.memory_stage(CALM | {"swap_free": 45.0}, cfg), "warn")
        self.assertEqual(self.watch.memory_stage(CALM | {"psi_some": 35.0}, cfg), "stop")
        total = self.watch.disk(self.cfg)[1]
        self.assertEqual(cfg["thresholds_gb"]["stop"], round(total * 10 / 100, 1))
        free = cfg["thresholds_gb"]["warn"] - 0.5
        self.assertEqual(self.watch.stage_for(free, [], cfg, fixtures.NOW), "warn")

    def test_the_watch_measuring_publishes_the_totals_the_hub_checks_with_and_only_it_does(self):
        limits = fixtures._load(LIMITS_PY)
        self.watch.with_limits(self.cfg)
        self.assertIsNone(limits.facts(self.root))
        with mock.patch.object(self.watch, "STATE", self.root / "watch.json"), mock.patch.object(self.watch, "memory", return_value=None), \
                mock.patch.object(self.watch, "act"), mock.patch.object(self.watch, "spawn_cleanup"):
            self.watch.measure_and_act({**self.cfg, "cache_interval_seconds": 1e9}, {}, fixtures.NOW, None)
        found = limits.facts(self.root)
        self.assertEqual(found, self.watch.limit_totals(self.cfg))
        self.assertGreater(found["disk"], 0)

    def test_watch_names_a_refused_file_and_keeps_the_last_valid_limits(self):
        self.write(LIMITS)
        self.watch.with_limits(self.cfg)
        self.write(broken("swap", "stop", 40))
        cfg, why = self.watch.with_limits(self.cfg)
        self.assertIn("swap breaks lower < upper < stop < mayday", why)
        self.assertEqual(cfg["memory_limits"]["stop"]["available"], 20)

    def test_the_settled_config_of_every_command_comes_under_the_file(self):
        config = self.root / "config.json"
        config.write_text(json.dumps(self.cfg), encoding="utf-8")
        self.watch.CONFIG = config
        self.assertNotIn("limits", self.watch.settled_config()[0])
        self.write(LIMITS)
        cfg, warning = self.watch.settled_config()
        self.assertIsNone(warning)
        self.assertEqual((cfg["limits"], cfg["load_limits"]["mem_percent"]), (LIMITS, 80))

    def test_the_queue_takes_its_band_and_live_guard_from_the_file_and_the_list_header_names_them(self):
        queue = fixtures._load(fixtures.QUEUE)
        config = self.root / "config.json"
        config.write_text(json.dumps(self.cfg), encoding="utf-8")
        aim = {"cpu": 78.0, "ram": 68.5}
        with mock.patch.object(queue.watch, "ROOT", self.root), mock.patch.object(queue.watch, "CONFIG", config):
            plain = queue.fresh({})
            self.assertEqual(queue.band(plain), {"low": {"ram": 70, "cpu": 70}, "high": {"ram": 90, "cpu": 90}})
            self.assertEqual(queue.targets(plain, aim), "target CPU 78.0 % RAM 68.5 % in band CPU 70-90 % RAM 70-90 %, limits config")
            self.write(LIMITS)
            cfg = queue.fresh({})
            self.assertEqual(queue.band(cfg), {"low": {"ram": 65, "cpu": 60}, "high": {"ram": 70, "cpu": 80}})
            self.assertEqual(queue.load_reason(cfg["load_limits"], 10.0, 75.0, 5.0),
                             "RAM 75 % used + 5 % still to come reach the limit 80 %")
            self.assertEqual(queue.psi_calm(cfg), 2)
            self.assertEqual(queue.targets(cfg, aim),
                             f"target CPU 78.0 % RAM 68.5 % in band CPU 60-80 % RAM 65-70 %, limits {self.file}")
            self.write(broken("cpu", "lower", 85))
            header = queue.targets(queue.fresh({}), aim)
            self.assertTrue(header.startswith(f"target CPU 78.0 % RAM 68.5 % in band CPU 60-80 % RAM 65-70 %, limits {self.last}; "
                                              f"{self.file} is refused: cpu breaks"), header)


if __name__ == "__main__":
    unittest.main()
