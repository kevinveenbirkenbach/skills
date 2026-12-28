from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
import unittest.mock
from pathlib import Path

from _watch_support import CALM, LIMITS, LIVE_MEMORY, OLD_MEMORY, PAGE, _load

mock = unittest.mock
GB_PER_MINUTE_PAGES = 1_400_000_000 // PAGE
MEMINFO = "MemTotal: 1000 kB\nMemAvailable: 120 kB\nSwapTotal: 2000 kB\nSwapFree: 300 kB\n"
PSI = "some avg10=30.00 avg60=1.00 avg300=0.50 total=1\nfull avg10=12.50 avg60=0.80 avg300=0.10 total=1\n"


class TestStaleListeners(unittest.TestCase):
    def test_only_the_pid_files_without_a_heartbeat_go_whatever_pid_they_name(self):
        watch = _load()
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            gone = subprocess.Popen(["true"])
            gone.wait()
            now, stale = time.time(), watch.listeners.STALE_SECONDS
            for sid, text, age in (("beating", str(gone.pid), 0), ("young", "x", stale - 5), ("silent", str(os.getpid()), stale + 5), ("old", "1", 3600)):
                (folder / f"{sid}.pid").write_text(text, encoding="utf-8")
                os.utime(folder / f"{sid}.pid", (now - age, now - age))
            (folder / "old.log").write_text("kept", encoding="utf-8")
            (folder / "linked.pid").symlink_to(folder / "beating.pid")
            self.assertEqual(watch.stale_listeners(now, folder), ["linked", "old", "silent"])
            self.assertEqual(sorted(path.name for path in folder.iterdir()), ["beating.pid", "old.log", "young.pid"])
            self.assertEqual(watch.stale_listeners(now, folder / "missing"), [])


class TestStage(unittest.TestCase):
    def setUp(self):
        self.watch = _load()
        self.cfg = {"thresholds_gb": LIMITS, "projection_minutes": 30}

    def test_thresholds(self):
        now = time.time()
        for free, stage in ((50, "ok"), (30, "warn"), (14, "stop"), (5, "critical")):
            self.assertEqual(self.watch.stage_for(free, [], self.cfg, now), stage)

    def test_cpu_and_ram_percentages(self):
        self.assertEqual(self.watch.cpu_busy_percent((100, 40), (200, 60)), 80.0)
        meminfo = "MemTotal:       1000 kB\nMemFree:  100 kB\nMemAvailable:    250 kB\n"
        self.assertEqual(self.watch.mem_used_percent(meminfo), 75.0)

    def test_memory_sample_reads_available_swap_and_psi_and_tolerates_their_absence(self):
        self.assertEqual(
            self.watch.memory_sample(MEMINFO, PSI, 2.5, 70.0),
            {"available": 12.0, "swap_free": 15.0, "psi_some": 30.0, "psi_full": 12.5, "swap_out_mb_min": 70.0,
             "container_swap_gb": 2.5},
        )
        bare = "MemTotal: 1000 kB\nMemAvailable: 500 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n"
        self.assertEqual(
            self.watch.memory_sample(bare, None, 0.0, None),
            {"available": 50.0, "swap_free": None, "psi_some": None, "psi_full": None, "swap_out_mb_min": None,
             "container_swap_gb": 0.0},
        )

    def test_memory_takes_the_swap_of_the_container_holding_the_most_nested_groups_included(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self.watch.ROOT, self.watch.SWAP_OUT = base, base / "swap-out.json"
            for name, swap in ((f"docker-{'a' * 64}.scope", 3_000_000_000), (f"docker-{'b' * 64}.scope", 18_000_000_000),
                               ("other.scope", 90_000_000_000)):
                (base / name).mkdir()
                (base / name / "memory.swap.current").write_text(str(swap), encoding="utf-8")
            self.watch.CGROUPS = base
            self.assertEqual(self.watch.memory()["container_swap_gb"], 18.0)
            self.watch.CGROUPS = base / "absent"
            self.assertEqual(self.watch.memory()["container_swap_gb"], 0.0)

    def test_memory_stage_takes_the_first_bound_crossed_stop_before_warn(self):
        cfg = {"memory_limits": {
            "warn": {"available": 15, "swap_free": 25, "psi_some": 10, "psi_full": 5, "swap_out_mb_min": 64,
                     "container_swap_gb": 4},
            "stop": {"available": 8, "swap_free": 10, "psi_full": 10, "swap_out_mb_min": 256, "container_swap_gb": 16},
        }}
        stage = self.watch.memory_stage
        healthy = {"available": 40.0, "swap_free": 80.0, "psi_some": 9.9, "psi_full": 0.0, "swap_out_mb_min": 63.9,
                   "container_swap_gb": 3.9}
        self.assertEqual(stage(healthy, cfg), "ok")
        for change, expected in (
            ({"available": 14.0}, "warn"), ({"swap_free": 24.0}, "warn"), ({"psi_full": 5.0}, "warn"),
            ({"container_swap_gb": 4.0}, "warn"), ({"psi_some": 10.0}, "warn"), ({"swap_out_mb_min": 64.0}, "warn"),
            ({"available": 7.0}, "stop"), ({"swap_free": 9.0}, "stop"), ({"psi_full": 10.0}, "stop"),
            ({"container_swap_gb": 16.0}, "stop"), ({"psi_some": 90.0}, "warn"), ({"swap_out_mb_min": 256.0}, "stop"),
            ({"swap_free": None, "psi_some": None, "psi_full": None, "swap_out_mb_min": None}, "ok"),
        ):
            with self.subTest(change=change):
                self.assertEqual(stage(healthy | change, cfg), expected)

    def test_swap_holders_follow_the_nested_group_holding_most_of_the_swap(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            outer = "a" * 64

            def group(path: Path, swap: int) -> None:
                path.mkdir(parents=True)
                (path / "memory.swap.current").write_text(str(swap), encoding="utf-8")

            group(base / f"docker-{outer}.scope", 18_000_000_000)
            group(base / f"docker-{outer}.scope" / "c977e579", 17_500_000_000)
            group(base / f"docker-{outer}.scope" / "c977e579" / f"docker-{'b' * 64}.scope", 17_200_000_000)
            group(base / f"docker-{outer}.scope" / "c977e579" / "small", 100)
            group(base / f"docker-{'c' * 64}.scope", 1_000_000_000)
            group(base / f"docker-{'d' * 64}.scope", 0)
            (base / "other.scope").mkdir()
            holders = self.watch.swap_holders(base, {outer: "iam"})
        self.assertEqual(holders, [f"iam > c977e579 > {'b' * 12} 18.0 GB", f"{'c' * 12} 1.0 GB"])

    def test_fast_fall_escalates_one_stage(self):
        now = time.time()
        self.assertEqual(self.watch.stage_for(32, [[now - 600, 48]], self.cfg, now), "stop")
        self.assertEqual(self.watch.stage_for(32, [[now - 600, 32.1]], self.cfg, now), "warn")


class TestPressure(unittest.TestCase):
    def setUp(self):
        self.watch = _load()
        self.cfg = {"memory_limits": LIVE_MEMORY}
        self.now = 1_800_000_000.0

    def test_the_hang_inputs_stop_and_a_light_swap_out_with_low_psi_stays_ok(self):
        rate = self.watch.swap_out_rate([self.now, 1000], [self.now + 60, 1000 + GB_PER_MINUTE_PAGES], PAGE)
        self.assertAlmostEqual(rate, 1400.0, delta=0.01)
        self.assertEqual(self.watch.memory_stage(CALM | {"swap_out_mb_min": rate}, self.cfg), "stop")
        self.assertEqual(self.watch.memory_stage(CALM | {"available": 21.0, "psi_full": 6.0}, self.cfg), "stop")
        self.assertEqual(self.watch.memory_stage(CALM | {"swap_out_mb_min": 40.0}, self.cfg), "ok")
        self.assertEqual(self.watch.memory_stage(CALM | {"swap_out_mb_min": 64.0}, self.cfg), "warn")
        self.assertEqual(self.watch.memory_stage(CALM | {"psi_some": 10.0}, self.cfg), "warn")

    def test_a_rate_needs_an_earlier_reading_inside_the_span_and_a_counter_reset_gives_none(self):
        rate, now = self.watch.swap_out_rate, self.now
        self.assertIsNone(rate(None, [now, 5], PAGE))
        self.assertIsNone(rate([now, 9000], [now + 60, 10], PAGE))
        self.assertIsNone(rate([now, 0], [now + 4, 10_000], PAGE))
        self.assertIsNone(rate([now - 901, 0], [now, 10], PAGE))
        self.assertEqual(rate([now, 7], [now + 60, 7], PAGE), 0.0)

    def test_the_readings_keep_a_baseline_at_least_the_minimum_span_old_and_drop_a_reset(self):
        readings, t = self.watch.swap_readings, self.now
        self.assertEqual(readings([], [t, 10]), (None, [[t, 10]]))
        self.assertEqual(readings([[t, 10]], [t + 2, 12]), (None, [[t, 10]]))
        self.assertEqual(readings([[t, 10]], [t + 6, 16]), ([t, 10], [[t, 10], [t + 6, 16]]))
        self.assertEqual(readings([[t, 10], [t + 6, 16]], [t + 8, 18]), ([t, 10], [[t, 10], [t + 6, 16]]))
        self.assertEqual(readings([[t, 10], [t + 6, 16]], [t + 12, 30]), ([t + 6, 16], [[t + 6, 16], [t + 12, 30]]))
        self.assertEqual(readings([[t, 10], [t + 6, 16]], [t + 20, 3]), (None, [[t + 20, 3]]))
        self.assertEqual(readings([[t + 99, 1]], [t, 3]), (None, [[t, 3]]))

    def test_the_sampler_reads_pswpout_and_both_psi_lines_and_none_without_them(self):
        self.assertEqual(self.watch.swap_pages("pgpgin 1\npswpin 2\npswpout 345\n"), 345)
        self.assertIsNone(self.watch.swap_pages("pgpgin 1\n"))
        self.assertEqual((self.watch.psi_avg10(PSI, "some"), self.watch.psi_avg10(PSI, "full")), (30.0, 12.5))
        self.assertIsNone(self.watch.psi_avg10(PSI.splitlines()[0], "full"))

    def test_swap_out_keeps_its_readings_below_the_council_root_and_rates_from_the_second(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            watch = self.watch
            watch.ROOT, watch.SWAP_OUT, watch.VMSTAT, watch.PAGE_BYTES = base, base / "swap-out.json", base / "vmstat", PAGE
            self.assertIsNone(watch.swap_out())
            self.assertFalse(watch.SWAP_OUT.exists())
            watch.VMSTAT.write_text("pswpout 1000\n", encoding="utf-8")
            with mock.patch.object(watch.time, "time", return_value=self.now):
                self.assertIsNone(watch.swap_out())
            watch.VMSTAT.write_text(f"pswpout {1000 + GB_PER_MINUTE_PAGES}\n", encoding="utf-8")
            with mock.patch.object(watch.time, "time", return_value=self.now + 60):
                self.assertAlmostEqual(watch.swap_out(), 1400.0, delta=0.01)
            kept = json.loads(watch.SWAP_OUT.read_text(encoding="utf-8"))["readings"]
            self.assertEqual(kept, [[self.now, 1000], [self.now + 60, 1000 + GB_PER_MINUTE_PAGES]])
            watch.SWAP_OUT.write_text('{"readings": [["x", 1], [1, 2, 3], true]}', encoding="utf-8")
            with mock.patch.object(watch.time, "time", return_value=self.now + 120):
                self.assertIsNone(watch.swap_out())

    def test_admit_reads_swap_out_before_its_load_window_so_the_first_check_after_idle_has_a_rate(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            watch = self.watch
            watch.ROOT, watch.SWAP_OUT, watch.VMSTAT, watch.PAGE_BYTES = base, base / "swap-out.json", base / "vmstat", PAGE
            watch.SWAP_OUT.write_text(json.dumps({"readings": [[self.now - 1000, 1000]]}), encoding="utf-8")
            watch.VMSTAT.write_text(f"pswpout {1000 + 7_000_000_000 // PAGE}\n", encoding="utf-8")
            clock = [self.now]

            def window(cfg: dict) -> tuple[float, float]:
                clock[0] += 5
                watch.VMSTAT.write_text(f"pswpout {1000 + 7_300_000_000 // PAGE}\n", encoding="utf-8")
                return 10.0, 50.0

            with mock.patch.object(watch.time, "time", side_effect=lambda: clock[0]), mock.patch.object(watch, "load", side_effect=window):
                cpu, mem, sample, _ = watch.admit_sample({})
        self.assertEqual((cpu, mem), (10.0, 50.0))
        self.assertAlmostEqual(sample["swap_out_mb_min"], 3600.0, delta=0.5)
        self.assertEqual(watch.memory_stage(sample | {"available": 50.0, "swap_free": 80.0}, self.cfg), "stop")

    def test_only_the_warn_stage_has_a_psi_some_bound_and_a_stop_one_is_ignored(self):
        self.assertIn("memory_limits.warn.psi_some", self.watch.MEMORY_KEYS)
        self.assertNotIn("memory_limits.stop.psi_some", self.watch.MEMORY_KEYS)
        stray = {"memory_limits": {**LIVE_MEMORY, "stop": {**LIVE_MEMORY["stop"], "psi_some": 50}}}
        self.assertEqual(self.watch.memory_stage(CALM | {"psi_some": 60.0}, stray), "warn")

    def test_the_pressure_bounds_are_required_config_and_the_text_names_them(self):
        self.assertIsNone(self.watch.missing(self.cfg, self.watch.MEMORY_KEYS))
        for stage, bound in (("warn", "psi_some"), ("warn", "swap_out_mb_min"), ("stop", "swap_out_mb_min")):
            with self.subTest(stage=stage, bound=bound):
                limits = {**LIVE_MEMORY, stage: {k: v for k, v in LIVE_MEMORY[stage].items() if k != bound}}
                problem = self.watch.missing({"memory_limits": limits}, self.watch.MEMORY_KEYS)
                self.assertIn(f"lacks memory_limits.{stage}.{bound};", problem)
        problem = self.watch.missing({"memory_limits": OLD_MEMORY}, self.watch.MEMORY_KEYS)
        self.assertIn("lacks memory_limits.warn.psi_some, memory_limits.warn.swap_out_mb_min, memory_limits.stop.swap_out_mb_min;", problem)
        text = self.watch.memory_text(CALM | {"swap_out_mb_min": 1400.0})
        self.assertIn("PSI avg10 some 1.0 full 0.0, swap-out 1400.0 MB/min", text)
        self.assertIn("swap-out unmeasured", self.watch.memory_text(CALM))


if __name__ == "__main__":
    unittest.main()
