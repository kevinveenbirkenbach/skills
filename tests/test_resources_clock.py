from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import hub_support
import resources as sampler
from resources import cpuclock
from test_resources_thermal import Panel

CLIENT = hub_support.HUB / "client" / "resources.py"
T = 1_800_000_000
TOP = 4000
FOUR = {0: 1000, 1: 2000, 2: 3000, 3: 4000}
BEFORE = {core: (100, 100) for core in FOUR}
AFTER = {0: (200, 100), 1: (150, 150), 2: (100, 200), 3: (200, 100)}
BUSY = {0: 1.0, 1: 0.5, 2: 0.0, 3: 1.0}


def stat(cores: dict[int, tuple[int, int]]) -> str:
    """Args:
        cores: {N: (busy, idle)} ticks of each cpuN line.

    Returns:
        A /proc/stat text with the summary cpu line, one cpuN line per core
        and a non-cpu line.
    """
    busy, idle = sum(pair[0] for pair in cores.values()), sum(pair[1] for pair in cores.values())
    lines = [f"cpu  {busy} 0 0 {idle} 0 0 0 0 0 0", *(f"cpu{core} {pair[0]} 0 0 {pair[1]} 0 0 0 0 0 0" for core, pair in sorted(cores.items())), "intr 1 2 3"]
    return "\n".join(lines) + "\n"


def cpus(root: Path) -> Path:
    return root / "devices" / "system" / "cpu"


def core_tree(root: Path, clocks: dict[int, tuple[int, int]], offline: set[int]) -> Path:
    """Args:
        root: where the fixture /sys goes.
        clocks: {N: (current, maximum)} in MHz of each cpuN with cpufreq,
            written in kHz as the kernel does.
        offline: the cores whose online file reads 0; cpu0 gets no online
            file, as on real hardware.

    Returns:
        root, which also holds the cpufreq and cpuidle folders beside the
        cores, as /sys does.
    """
    for name in ("cpufreq", "cpuidle"):
        (cpus(root) / name).mkdir(parents=True, exist_ok=True)
    for core, (current, top) in clocks.items():
        folder = cpus(root) / f"cpu{core}"
        (folder / "cpufreq").mkdir(parents=True)
        (folder / "cpufreq" / "scaling_cur_freq").write_text(f"{current * 1000}\n", encoding="utf-8")
        (folder / "cpufreq" / "cpuinfo_max_freq").write_text(f"{top * 1000}\n", encoding="utf-8")
        if core:
            (folder / "online").write_text("0\n" if core in offline else "1\n", encoding="utf-8")
    return root


def bare_tree(root: Path, cores: range) -> Path:
    for core in cores:
        folder = cpus(root) / f"cpu{core}"
        folder.mkdir(parents=True)
        (folder / "online").write_text("1\n", encoding="utf-8")
    return root


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.proc, self.state = self.base / "proc", self.base / "state"
        self.proc.mkdir()
        self.state.mkdir()

    def tree(self, name: str, clocks: dict[int, tuple[int, int]], offline: set[int]) -> Path:
        return core_tree(self.base / name, clocks, offline)

    def read(self, root: Path) -> cpuclock.Clocks:
        return cpuclock.online_clocks(root, sampler.read_text)

    def since(self, root: Path, cores: dict[int, tuple[int, int]], t: int) -> tuple[float | None, float | None, float | None]:
        (self.proc / "stat").write_text(stat(cores), encoding="utf-8")
        found = cpuclock.clock_since(self.proc, root, self.state, t, sampler.BUCKET, (sampler.read_text, sampler.read_json, sampler.replace))
        return tuple(found[field] for field in cpuclock.FIELDS)


class TestClock(Fixture):
    def test_the_average_clock_is_the_mean_scaling_cur_freq_of_the_cores_in_mhz(self):
        self.assertEqual(cpuclock.mean_clock(self.read(self.tree("four", {core: (mhz, TOP) for core, mhz in FOUR.items()}, set()))), 2500.0)
        five = self.tree("five", {**{core: (mhz, TOP) for core, mhz in FOUR.items()}, 4: (4500, TOP)}, set())
        self.assertEqual(cpuclock.mean_clock(self.read(five)), 2900.0)
        self.assertIsNone(cpuclock.mean_clock({}))

    def test_the_full_scale_is_the_largest_cpuinfo_max_freq_of_the_online_cores_in_mhz(self):
        hybrid = self.read(self.tree("hybrid", {0: (1200, 5400), 1: (900, 3800), 2: (4321, 4321)}, set()))
        self.assertEqual(cpuclock.top_clock(hybrid), 5400.0)
        parked = self.read(self.tree("parked", {0: (1200, 3800), 1: (900, 5400)}, {1}))
        self.assertEqual(cpuclock.top_clock(parked), 3800.0)
        unread = self.read(self.tree("unread", {0: (1200, 3800)}, set()))
        (cpus(self.base / "unread") / "cpu0" / "cpufreq" / "cpuinfo_max_freq").write_text("\n", encoding="utf-8")
        self.assertIsNone(cpuclock.top_clock(self.read(self.base / "unread")))
        self.assertEqual(cpuclock.top_clock(unread), 3800.0)
        self.assertIsNone(cpuclock.top_clock({}))

    def test_an_offline_core_counts_in_neither_sum(self):
        clocks = {**{core: (mhz, TOP) for core, mhz in FOUR.items()}, 4: (6000, 6000)}
        busy = {**BUSY, 4: 1.0}
        offline = self.read(self.tree("offline", clocks, {4}))
        self.assertEqual(sorted(offline), [0, 1, 2, 3])
        self.assertEqual((cpuclock.mean_clock(offline), cpuclock.throughput(offline, busy)), (2500.0, 37.5))
        online = self.read(self.tree("online", clocks, set()))
        self.assertEqual((cpuclock.mean_clock(online), cpuclock.throughput(online, busy)), (3200.0, 54.5))

    def test_a_missing_cpufreq_gives_none_and_keeps_no_ticks(self):
        self.assertEqual(self.since(bare_tree(self.base / "bare", range(4)), BEFORE, T), (None, None, None))
        self.assertEqual(self.since(self.base / "no-sys", BEFORE, T), (None, None, None))
        self.assertFalse((self.state / cpuclock.STORE).exists())
        clock, top, _ = self.since(self.tree("freq", {core: (mhz, TOP) for core, mhz in FOUR.items()}, set()), BEFORE, T)
        self.assertEqual((clock, top), (2500.0, 4000.0))
        self.assertTrue((self.state / cpuclock.STORE).exists())


class TestThroughput(Fixture):
    def test_per_core_busy_shares_come_from_the_cpun_lines_since_the_kept_ticks(self):
        before, after = cpuclock.core_ticks(stat(BEFORE)), cpuclock.core_ticks(stat(AFTER))
        self.assertEqual(sorted(after), [0, 1, 2, 3])
        self.assertEqual(cpuclock.busy_shares(before, after), BUSY)
        self.assertEqual(cpuclock.busy_shares(after, after), {})
        self.assertEqual(cpuclock.busy_shares(after, before), {})
        self.assertEqual(cpuclock.busy_shares({0: before[0]}, after), {0: 1.0})

    def test_the_fixture_at_one_to_four_ghz_with_a_four_ghz_maximum_gives_37_5(self):
        clocks = self.read(self.tree("four", {core: (mhz, TOP) for core, mhz in FOUR.items()}, set()))
        self.assertEqual(cpuclock.throughput(clocks, BUSY), 37.5)
        self.assertEqual(cpuclock.throughput(clocks, {**BUSY, 2: 1.0, 3: 0.0}), 31.2)
        self.assertIsNone(cpuclock.throughput(clocks, {}))

    def test_a_hybrid_cpu_weighs_each_core_by_its_own_maximum(self):
        hybrid = self.read(self.tree("hybrid", {0: (5000, 5000), 1: (3000, 3000)}, set()))
        flat_out = {0: 1.0, 1: 1.0}
        self.assertEqual(cpuclock.throughput(hybrid, flat_out), 100.0)
        self.assertNotEqual(cpuclock.throughput(hybrid, flat_out), round(100 * (5000 + 3000) / (2 * 5000), 1))
        shared = self.read(self.tree("shared", {core: (mhz, TOP) for core, mhz in FOUR.items()}, set()))
        self.assertEqual(cpuclock.throughput(shared, BUSY), round(100 * sum(BUSY[core] * mhz for core, mhz in FOUR.items()) / (len(FOUR) * TOP), 1))

    def test_a_clock_read_above_its_maximum_stops_the_index_at_100_and_one_below_does_not(self):
        boosted = self.read(self.tree("boosted", {0: (5000, 4000), 1: (4400, 4000)}, set()))
        self.assertEqual(cpuclock.throughput(boosted, {0: 1.0, 1: 1.0}), 100.0)
        below = self.read(self.tree("below", {0: (3000, 4000), 1: (3400, 4000)}, set()))
        self.assertEqual(cpuclock.throughput(below, {0: 1.0, 1: 1.0}), 80.0)

    def test_a_core_without_a_maximum_counts_in_neither_sum(self):
        clocks = self.read(self.tree("four", {core: (mhz, TOP) for core, mhz in FOUR.items()}, set()))
        (cpus(self.base / "four") / "cpu3" / "cpufreq" / "cpuinfo_max_freq").write_text("\n", encoding="utf-8")
        unread = self.read(self.base / "four")
        self.assertEqual(unread[3], (FOUR[3] * 1000, None))
        self.assertEqual(cpuclock.throughput(unread, BUSY), round(100 * (1000 + 1000) / (3 * TOP), 1))
        self.assertNotEqual(cpuclock.throughput(unread, BUSY), cpuclock.throughput(clocks, BUSY))


class TestKeptTicks(Fixture):
    def setUp(self):
        super().setUp()
        self.root = self.tree("four", {core: (mhz, TOP) for core, mhz in FOUR.items()}, set())

    def test_the_first_sample_has_no_throughput_and_the_next_reads_the_kept_ticks(self):
        self.assertEqual(self.since(self.root, BEFORE, T), (2500.0, 4000.0, None))
        kept = json.loads((self.state / cpuclock.STORE).read_text(encoding="utf-8"))
        self.assertEqual(cpuclock.kept(kept, T, sampler.BUCKET), {core: (pair[1], sum(pair)) for core, pair in BEFORE.items()})
        self.assertEqual(self.since(self.root, AFTER, T + 60), (2500.0, 4000.0, 37.5))

    def test_ticks_older_than_a_bucket_or_from_the_future_give_none(self):
        self.since(self.root, BEFORE, T)
        self.assertEqual(self.since(self.root, AFTER, T + sampler.BUCKET + 1), (2500.0, 4000.0, None))
        self.since(self.root, BEFORE, T + 600)
        self.assertEqual(self.since(self.root, AFTER, T), (2500.0, 4000.0, None))

    def test_a_kept_file_of_another_shape_reads_as_no_ticks(self):
        for broken in (None, [], {"t": T}, {"t": "x", "cores": {}}, {"t": True, "cores": {"0": [1, 2]}}, {"t": T, "cores": {"0": [1], "x": [1, 2], "1": [1, "2"]}}):
            with self.subTest(kept=broken):
                self.assertEqual(cpuclock.kept(broken, T, sampler.BUCKET), {})
        self.assertEqual(cpuclock.kept({"t": T, "cores": {"0": [1, 2]}}, T, sampler.BUCKET), {0: (1, 2)})


class TestFold(unittest.TestCase):
    def test_the_fifteen_minute_mean_keeps_clock_its_full_scale_and_throughput(self):
        rows = [{"t": T + 60, "clock_mhz": 2000.0, "clock_max_mhz": 4600.0, "throughput_pct": 30.0}, {"t": T + 120, "clock_mhz": 3000.0, "clock_max_mhz": 4600.0, "throughput_pct": 50.0}, {"t": T + 180}]
        mean, unread = sampler.mean_row(T, sampler.BUCKET, rows), sampler.mean_row(T, sampler.BUCKET, rows[2:])
        self.assertEqual((mean["clock_mhz"], mean["clock_max_mhz"], mean["throughput_pct"]), (2500.0, 4600.0, 40.0))
        self.assertEqual((unread["clock_mhz"], unread["clock_max_mhz"], unread["throughput_pct"]), (None, None, None))


class TestSamplerRun(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.home, self.council, self.proc, self.path = base / "home", base / "council", base / "proc", base / "bin"
        for folder in (self.home, self.council, self.proc, self.path):
            folder.mkdir()
        self.kept = base / "kept"
        self.resources = self.kept / "resources"
        self.queue = base / "skills" / "kvb-org-queue" / "scripts" / "queue.py"
        self.base = base

    def sample(self, sys_root: Path, cores: dict[int, tuple[int, int]]) -> None:
        (self.proc / "stat").write_text(stat(cores), encoding="utf-8")
        argv = [sys.executable, str(CLIENT), "sample", "--state", str(self.resources), "--council", str(self.council), "--proc", str(self.proc), "--sys", str(sys_root), "--queue", str(self.queue), "--fan-state", str(self.council / "no-fan.json")]
        done = subprocess.run(argv, env={**os.environ, "HOME": str(self.home), "PATH": str(self.path)}, capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)

    def rows(self) -> list[tuple[object, object, object]]:
        lines = (self.resources / sampler.SAMPLES).read_text(encoding="utf-8").splitlines()
        return [(row["clock_mhz"], row["clock_max_mhz"], row["throughput_pct"]) for row in map(json.loads, lines)]

    def test_two_runs_over_a_fixture_proc_and_sys_write_clock_full_scale_and_throughput_and_the_machine_view_returns_them(self):
        root = core_tree(self.base / "sys", {core: (mhz, TOP) for core, mhz in FOUR.items()}, set())
        self.sample(root, BEFORE)
        self.sample(root, AFTER)
        self.assertEqual(self.rows(), [(2500.0, 4000.0, None), (2500.0, 4000.0, 37.5)])
        kept = json.loads((self.resources / cpuclock.STORE).read_text(encoding="utf-8"))
        self.assertEqual(sorted(kept["cores"]), ["0", "1", "2", "3"])
        view = Panel(self.kept).machine_view()
        self.assertEqual((view["clock_mhz"], view["clock_max_mhz"], view["throughput_pct"]), (2500.0, 4000.0, 37.5))

    def test_without_cpufreq_the_rows_and_the_machine_view_carry_none(self):
        root = bare_tree(self.base / "sys", range(4))
        self.sample(root, BEFORE)
        self.sample(root, AFTER)
        self.assertEqual(self.rows(), [(None, None, None), (None, None, None)])
        self.assertFalse((self.resources / cpuclock.STORE).exists())
        view = Panel(self.kept).machine_view()
        self.assertEqual((view["clock_mhz"], view["clock_max_mhz"], view["throughput_pct"]), (None, None, None))


if __name__ == "__main__":
    unittest.main()
