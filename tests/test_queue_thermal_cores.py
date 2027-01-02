from __future__ import annotations

import contextlib
import copy
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kvb_org_queue import support as fixtures

QUEUE_DIR = fixtures.QUEUE.parents[1]
THERMAL = QUEUE_DIR / "scripts" / "thermal.py"
SHIPPED = QUEUE_DIR / "thermal.json"
SHIFT = 7
POLL = 0.3
PRIORS = ("full", "small", "none")
SHARES = {"j1": {"ram": 1, "cpu": 10}, "j2": {"ram": 1, "cpu": 10}}
HELD = "core median 91 °C reaches the hold step 90 °C"
LIGHT = "core median 85 °C stays on the light step until it cools to 84 °C (light step 89 °C): only light kinds start"
OWN = {
    "thermal": {"polls": 2, "hold": {"upper": {"median": 70, "max": 80}, "lower": {"median": 64, "max": 74}},
                "light": {"upper": {"median": 60, "max": 78}, "lower": {"median": 55, "max": 72}}},
    "held_nice": 1,
    "legacy": {"temp_cap_c": 88, "light_span_c": 8, "hysteresis_c": 4},
    "bounds": {"temp_c": [45, 104], "polls": [1, 6], "held_nice": [0, 1], "temp_cap_c": [62, 98], "light_span_c": [0, 25]},
    "presets": {"cool": {"thermal": {"polls": 2, "hold": {"upper": {"median": 66, "max": 76}, "lower": {"median": 60, "max": 70}},
                                     "light": {"upper": {"median": 56, "max": 74}, "lower": {"median": 51, "max": 68}}}}},
}
LEGACY_BASE = {(90, 10): "fssnnssffsnssff", (90, 5): "fffnnsfffsnsfff", (90, 0): "fffnnfffffnffff", (80, 10): "snnnnnssfnnnssf"}
LEGACY_REASONS = {(80, 10, 0): "package 79 °C is past the light step 70 °C: only light kinds start",
                  (90, 10, 4): "package 86 °C stays held until it cools to 85 °C (cap 90 °C)",
                  (90, 5, 11): "package 81 °C stays on the light step until it cools to 80 °C (light step 85 °C): only light kinds start"}
HARNESS = (
    "import importlib.util, sys\n"
    "from pathlib import Path\n"
    "spec = importlib.util.spec_from_file_location('queue_thermal_harness', sys.argv[1])\n"
    "queue = importlib.util.module_from_spec(spec)\n"
    "spec.loader.exec_module(queue)\n"
    "bound = {'POLL_SECONDS': float(sys.argv[2]), 'THERMAL_FILE': Path(sys.argv[3])}\n"
    "for loaded in (queue, *queue.parts.values()):\n"
    "    for name in bound.keys() & vars(loaded).keys():\n"
    "        setattr(loaded, name, bound[name])\n"
    "queue.watch.load = lambda cfg: (1.0, 20.0)\n"
    "queue.watch.core_busy = lambda before, after: {}\n"
    "sys.argv = [sys.argv[1], *sys.argv[4:]]\n"
    "sys.exit(queue.main())\n"
)


def put(path: Path, text: str) -> None:
    spare = path.with_name(f".{path.name}")
    spare.write_text(text, encoding="utf-8")
    spare.replace(path)


def coretemp(root: Path, index: int, package: float, cores: list[float]) -> Path:
    """Args:
        root: the /sys stand-in.
        index: the hwmonN folder number.
        package: the `Package id 0` reading in °C, temp1.
        cores: one `Core N` reading in °C each, temp2 on.

    Returns:
        The hwmon folder named coretemp, each file swapped in whole so a running queue never reads half of one.
    """
    folder = root / "class" / "hwmon" / f"hwmon{index}"
    folder.mkdir(parents=True, exist_ok=True)
    put(folder / "name", "coretemp\n")
    for slot, (label, value) in enumerate([("Package id 0", package), *((f"Core {n}", core) for n, core in enumerate(cores))], 1):
        put(folder / f"temp{slot}_label", f"{label}\n")
        put(folder / f"temp{slot}_input", f"{round(value * 1000)}\n")
    return folder


def written(folder: Path, document: dict) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "thermal.json").write_text(json.dumps(document), encoding="utf-8")
    return folder / "thermal.json"


def gated(polls: int) -> dict:
    """Returns:
        A config whose load_limits.thermal sets polls and every step value of requirement 410's examples: hold upper
        median 90 and max 99, lower 85 and 94; light upper 89 and 98, lower 84 and 93.
    """
    steps = {"hold": {"upper": {"median": 90, "max": 99}, "lower": {"median": 85, "max": 94}},
             "light": {"upper": {"median": 89, "max": 98}, "lower": {"median": 84, "max": 93}}}
    return {"load_limits": {"thermal": {"polls": polls, **steps}}}


def shifted(document: dict) -> dict:
    """Returns:
        document with every step value, the cap and the temperature bounds SHIFT °C up; polls, its bound, the light
        span, its bound and the hysteresis one up; held_nice flipped.
    """
    moved = copy.deepcopy(document)
    for steps in (moved["thermal"], *(preset["thermal"] for preset in moved["presets"].values())):
        steps["polls"] += 1
        for side in (side for step in ("hold", "light") for side in steps[step].values()):
            side.update({metric: value + SHIFT for metric, value in side.items()})
    bounds, legacy = moved["bounds"], moved["legacy"]
    bounds.update(temp_c=[value + SHIFT for value in bounds["temp_c"]], temp_cap_c=[value + SHIFT for value in bounds["temp_cap_c"]])
    bounds.update(polls=[bounds["polls"][0], bounds["polls"][1] + 1], light_span_c=[bounds["light_span_c"][0], bounds["light_span_c"][1] + 1])
    legacy.update(temp_cap_c=legacy["temp_cap_c"] + SHIFT, light_span_c=legacy["light_span_c"] + 1, hysteresis_c=legacy["hysteresis_c"] + 1)
    moved["held_nice"] = 1 - moved["held_nice"]
    return moved


def thresholds(document: dict) -> list[tuple[str, int]]:
    steps = document["thermal"]
    return [(metric, value) for step in ("hold", "light") for side in ("upper", "lower") for metric, value in steps[step][side].items()]


def changed(queue: object, limits: dict, key: str, text: str, *more: str) -> dict | str:
    """Returns:
        load_limits of queue.config_change() of key to text and every further key and text in more, all in one change,
        over a config with limits, else the reason it exited with.
    """
    cfg = {"budget_percent": {"ram": 50, "cpu": 50}, "load_limits": {"band_low": 70, "band_high": 90, **limits}, "slot_need_gb": {"test": 1}}
    err = io.StringIO()
    with contextlib.redirect_stderr(err), mock.patch.object(queue.watch, "missing", return_value=None):
        try:
            return queue.config_change(cfg, [(key, text), *zip(more[::2], more[1::2], strict=True)])["load_limits"]
        except SystemExit:
            return err.getvalue()


class TestReader(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.thermal = fixtures._load(THERMAL)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_one_coretemp_hwmon_with_six_cores_gives_package_min_median_and_max(self):
        coretemp(self.root, 4, 71.0, [50.0, 52.0, 54.0, 60.0, 66.0, 88.0])
        self.assertEqual(self.thermal.readings(self.root), {"package": 71.0, "min": 50.0, "median": 57.0, "second": 66.0, "max": 88.0})

    def test_two_coretemp_hwmons_combine_all_their_cores_and_the_package_is_the_hotter(self):
        coretemp(self.root, 1, 70.0, [50.0, 60.0])
        coretemp(self.root, 6, 72.0, [40.0, 90.0, 80.0])
        self.assertEqual(self.thermal.readings(self.root), {"package": 72.0, "min": 40.0, "median": 60.0, "second": 80.0, "max": 90.0})

    def test_negative_control_other_labels_and_hwmons_count_for_nothing_and_no_package_turns_the_gate_off(self):
        folder = coretemp(self.root, 2, 65.0, [45.0])
        put(folder / "temp9_label", "Tctl\n")
        put(folder / "temp9_input", "99000\n")
        other = self.root / "class" / "hwmon" / "hwmon0"
        other.mkdir()
        put(other / "name", "acpitz\n")
        put(other / "temp2_label", "Core 7\n")
        put(other / "temp2_input", "99000\n")
        self.assertEqual(self.thermal.readings(self.root), {"package": 65.0, "min": 45.0, "median": 45.0, "second": 45.0, "max": 45.0})
        self.assertIsNone(self.thermal.readings(self.root / "no-sys"))


class OwnThermal(fixtures.Passes):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "sys"
        self.use(OWN)
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))

    def use(self, document: dict) -> None:
        self.enterContext(fixtures.everywhere(self.queue, "THERMAL_FILE", written(self.base / f"own-{id(document)}", document)))

    def polled(self, cfg: dict, cores: list[list[float]]) -> tuple[list[tuple[object, str | None]], dict]:
        """Returns:
            ([(pass_heat() of each reading, heat_step() of it)], the store data), one pass per list of core readings
            over the same store data, one poll interval apart, the package at 60 °C.
        """
        view: dict = {}
        seen = []
        for index, reading in enumerate(cores):
            coretemp(self.root, 0, 60.0, reading)
            hot = self.queue.pass_heat(cfg, view, self.root, index * self.queue.POLL_SECONDS)
            seen.append((hot, self.queue.heat_step(view, hot)))
        return seen, view


class TestSmoothing(OwnThermal, unittest.TestCase):
    def test_with_polls_3_each_metric_is_the_median_of_its_last_three_readings_and_one_spike_starts_no_step(self):
        seen, view = self.polled(gated(3), [[70.0, 80.0, 81.0], [85.0, 95.0, 96.0], [70.0, 80.0, 81.0], [85.0, 95.0, 96.0]])
        self.assertEqual([hot.values["median"] for hot, _ in seen], [80.0, 87.5, 80.0, 95.0])
        self.assertEqual([step for _, step in seen], ["full", "full", "full", "none"])
        self.assertEqual([reading["median"] for reading in view[self.queue.READINGS]], [95.0, 80.0, 95.0])

    def test_negative_control_with_polls_1_the_one_spike_starts_the_hold_step(self):
        seen, _ = self.polled(gated(1), [[70.0, 80.0, 81.0], [85.0, 95.0, 96.0], [70.0, 80.0, 81.0]])
        self.assertEqual([step for _, step in seen], ["full", "none", "full"])

    def test_the_readings_leave_the_store_with_the_sensor(self):
        _, view = self.polled(gated(3), [[70.0, 80.0, 81.0]])
        self.assertIsNone(self.queue.pass_heat(gated(3), view, self.base / "no-sys"))
        self.assertNotIn(self.queue.READINGS, view)


class TestSteps(OwnThermal, unittest.TestCase):
    def test_one_hot_core_starts_the_hold_step_through_max_and_a_hot_median_through_median(self):
        seen, _ = self.polled(gated(1), [[70.0, 71.0, 72.0, 73.0, 99.0]])
        [(hot, step)] = seen
        self.assertEqual((hot.values["median"], hot.values["max"], step), (72.0, 99.0, "none"))
        self.assertEqual(self.queue.thermal_reason(hot, step, False), "core max 99 °C reaches the hold step 99 °C")
        seen, _ = self.polled(gated(1), [[85.0, 89.0, 91.0, 92.0, 93.0]])
        [(hot, step)] = seen
        self.assertEqual((hot.values["median"], hot.values["max"], step), (91.0, 93.0, "none"))
        self.assertEqual(self.queue.thermal_reason(hot, step, True), HELD)

    def test_a_step_ends_only_once_every_lower_value_holds(self):
        cores = [[89.0, 91.0, 93.0], [80.0, 84.0, 95.0], [80.0, 86.0, 90.0], [80.0, 85.0, 94.0], [80.0, 84.0, 93.0]]
        seen, _ = self.polled(gated(1), cores)
        self.assertEqual([step for _, step in seen], ["none", "none", "none", "small", "full"])
        reasons = [self.queue.thermal_reason(hot, step, False) for hot, step in seen]
        self.assertEqual(reasons, [HELD, "core max 95 °C stays held until it cools to 94 °C (hold step 99 °C)",
                                   "core median 86 °C stays held until it cools to 85 °C (hold step 90 °C)", LIGHT, None])

    def test_a_waiting_heavy_job_names_the_metric_and_its_value_and_a_light_one_passes_the_light_step(self):
        seen, _ = self.polled(gated(1), [[89.0, 91.0, 93.0], [80.0, 85.0, 94.0]])
        big, lint = ([fixtures.job(1, status="active"), fixtures.job(2, **kind)] for kind in ({}, {"kind": "lint"}))
        verdicts = [[self.decide(jobs, footprints=SHARES, hot=hot, step=step, light={"lint"})["j2"] for jobs in (big, lint)] for hot, step in seen]
        self.assertEqual(verdicts, [[HELD, HELD], [LIGHT, None]])

    def test_a_config_without_any_thermal_key_takes_the_steps_and_polls_of_thermal_json(self):
        gate = self.queue.gate_of({"load_limits": {}})
        self.assertEqual((gate.steps, gate.polls, gate.legacy), ({step: OWN["thermal"][step] for step in ("hold", "light")}, OWN["thermal"]["polls"], False))
        laid = self.queue.gate_of({"load_limits": {"thermal": {"hold": {"upper": {"package": 77}}}}})
        self.assertEqual(laid.steps["hold"]["upper"], {**OWN["thermal"]["hold"]["upper"], "package": 77})


class TestShiftedThermalJson(OwnThermal, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.original = json.loads(SHIPPED.read_text(encoding="utf-8"))
        self.moved = shifted(self.original)

    def steps(self, document: dict) -> dict:
        self.use(document)
        return self.queue.gate_of({}).steps

    def kept(self, document: dict) -> tuple[int, int]:
        self.use(document)
        _, view = self.polled({}, [[70.0, 70.0, 70.0]] * (document["thermal"]["polls"] + 2))
        return len(view[self.queue.READINGS]), self.queue.heat({})["held_nice"]

    def edges(self, edge: dict, file: dict) -> list[str]:
        """Returns:
            The package steps of the legacy keys at the cap, the light step and the hysteresis of edge, each set by
            the config or else read from file.
        """
        self.use(file)
        cap, span, gap = (edge["legacy"][key] for key in ("temp_cap_c", "light_span_c", "hysteresis_c"))
        by_cap = self.queue.gate_of({"load_limits": {"light_span_c": span}}).steps
        by_span = self.queue.gate_of({"load_limits": {"temp_cap_c": cap}}).steps
        full, none = self.queue.FULL, self.queue.NONE
        cases = [(cap, by_cap, full), (cap - 1, by_cap, full), (cap - span, by_span, full), (cap - span - 1, by_span, full),
                 (cap - gap, by_cap, none), (cap - gap + 1, by_cap, none)]
        return [self.queue.step_of({"package": temp}, steps, prior) for temp, steps, prior in cases]

    def test_every_decision_on_the_steps_shifts_with_their_values(self):
        before, after = self.steps(self.original), self.steps(self.moved)
        cases = [(metric, value + delta, prior) for metric, value in thresholds(self.original) for delta in (-1, 0, 1) for prior in PRIORS]
        decided = [self.queue.step_of({metric: value}, before, prior) for metric, value, prior in cases]
        self.assertEqual([self.queue.step_of({metric: value + SHIFT}, after, prior) for metric, value, prior in cases], decided)
        self.assertNotEqual([self.queue.step_of({metric: value}, after, prior) for metric, value, prior in cases], decided)

    def test_polls_and_held_nice_follow_the_file(self):
        documents = (self.original, self.moved)
        self.assertEqual([self.kept(document) for document in documents], [(document["thermal"]["polls"], document["held_nice"]) for document in documents])

    def test_the_legacy_cap_span_and_hysteresis_move_the_package_steps_with_them(self):
        own = [self.edges(document, document) for document in (self.original, self.moved)]
        self.assertEqual(own[0], own[1])
        self.assertNotEqual(self.edges(self.original, self.moved), own[0])

    def test_the_bounds_of_config_set_move_with_the_file(self):
        keys = {"temp_c": "load_limits.thermal.hold.upper.max", "polls": "load_limits.thermal.polls", "temp_cap_c": "load_limits.temp_cap_c",
                "light_span_c": "load_limits.light_span_c"}
        for name, key in keys.items():
            low, high = self.original["bounds"][name]
            with self.subTest(key=key):
                self.use(self.original)
                self.assertIn(f"from {low} to {high}", changed(self.queue, {}, key, str(high + 1)))
                self.use(self.moved)
                self.assertIsInstance(changed(self.queue, {}, key, str(high + 1)), dict)

    def test_the_strategy_presets_take_their_thermal_values_from_the_file_as_it_stands_now(self):
        names = ("balanced", *self.moved["presets"])
        for document in (self.original, self.moved):
            self.use(document)
            picked = {name: changed(self.queue, {}, "strategy", name) for name in names}
            wanted = {"balanced": document["thermal"], **{name: preset["thermal"] for name, preset in document["presets"].items()}}
            self.assertEqual({name: limits["thermal"] for name, limits in picked.items()}, wanted)
            self.assertEqual(picked["balanced"]["held_nice"], document["held_nice"])
            labels = [self.queue.strategies.label({"strategy": {"name": name}, "load_limits": limits}, self.queue.shipped()) for name, limits in picked.items()]
            self.assertEqual(labels, [name.capitalize() for name in names])


class TestLegacyKeys(OwnThermal, unittest.TestCase):
    CASES = ((79, "full"), (80, "full"), (84, "full"), (91, "small"), (86, "none"), (85, "none"), (77, "small"), (75, "small"),
             (60, "none"), (89, "full"), (90, "full"), (81, "small"), (76, "small"), (70, "full"), (65, "full"))

    def setUp(self):
        super().setUp()
        self.use({**OWN, "legacy": {**OWN["legacy"], "hysteresis_c": 5}})

    def test_without_load_limits_thermal_the_cap_and_span_decide_every_case_on_the_package_alone_as_before_410(self):
        seen = {}
        for (cap, span), base in LEGACY_BASE.items():
            cfg = {"load_limits": {"temp_cap_c": cap, "light_span_c": span}}
            gate = self.queue.gate_of(cfg)
            self.assertEqual((gate.polls, gate.legacy), (1, True))
            for index, (temp, prior) in enumerate(self.CASES):
                with self.subTest(cap=cap, span=span, temp=temp, prior=prior):
                    coretemp(self.root, 0, temp, [40.0, 99.0])
                    view = {self.queue.THERMAL: prior}
                    hot = self.queue.pass_heat(cfg, view, self.root, 0.0)
                    step = self.queue.heat_step(view, hot)
                    self.assertEqual(step[0], base[index])
                    self.assertEqual(step, self.queue.thermal_step(temp, cap, span, prior))
                    seen[cap, span, index] = self.queue.thermal_reason(hot, step, False)
                    self.assertEqual(seen[cap, span, index], self.queue.thermal_reason((temp, cap, span), step, False))
        self.assertEqual({key: seen[key] for key in LEGACY_REASONS}, LEGACY_REASONS)

    def test_negative_control_load_limits_thermal_beats_the_old_keys(self):
        gate = self.queue.gate_of({"load_limits": {"temp_cap_c": 60, "light_span_c": 0, "thermal": {"polls": 2}}})
        self.assertEqual((gate.polls, gate.legacy), (2, False))
        self.assertNotEqual(gate.steps["hold"]["upper"], {"package": 60})


class TestConfigSet(OwnThermal, unittest.TestCase):
    def test_a_value_of_a_step_or_polls_lands_in_load_limits_thermal_and_keeps_every_other_key(self):
        done = changed(self.queue, {"thermal": {"hold": {"upper": {"median": 69}}}}, "load_limits.thermal.hold.lower.median", "60")
        self.assertEqual(done["thermal"], {"hold": {"upper": {"median": 69}, "lower": {"median": 60}}})
        self.assertEqual(changed(self.queue, {}, "load_limits.thermal.polls", "4")["thermal"], {"polls": 4})
        self.assertEqual(changed(self.queue, {}, "load_limits.temp_cap_c", "85")["temp_cap_c"], 85)

    def test_each_refusal_names_its_reason(self):
        thermal = {"thermal": {"polls": 2}}
        cases = {
            "load_limits.thermal.hold.lower.median 70 °C lies not below its upper 70 °C": ({}, "load_limits.thermal.hold.lower.median", "70"),
            "load_limits.thermal.light.upper.avg: avg is no metric; one of package, min, median, second, max": ({}, "load_limits.thermal.light.upper.avg", "60"),
            "load_limits.thermal.hold.upper.max is a whole °C from 45 to 104": ({}, "load_limits.thermal.hold.upper.max", "105"),
            "load_limits.thermal.polls is a whole number of polls from 1 to 6": ({}, "load_limits.thermal.polls", "7"),
            "load_limits.thermal.bounds.temp_c is a bound: the bounds stand in thermal.json and no config sets one": ({}, "load_limits.thermal.bounds.temp_c", "110"),
            "load_limits.temp_cap_c gives way to load_limits.thermal, which this config sets": (thermal, "load_limits.temp_cap_c", "85"),
            "load_limits.light_span_c gives way to load_limits.thermal, which this config sets": (thermal, "load_limits.light_span_c", "5"),
            "load_limits.thermal.hold is a map; set one of its values": ({}, "load_limits.thermal.hold", "5"),
        }
        for reason, (limits, key, text) in cases.items():
            with self.subTest(key=key, text=text):
                self.assertIn(reason, changed(self.queue, limits, key, text))

    def test_the_config_check_refuses_a_bound_an_unknown_step_or_a_lower_without_its_upper(self):
        cases = (({"bounds": {"temp_c": [0, 200]}}, "load_limits.thermal.bounds is a bound"), ({"warm": {}}, "load_limits.thermal.warm is no thermal setting"),
                 ({"light": {"lower": {"package": 50}}}, "load_limits.thermal.light.lower.package has no upper"))
        for given, reason in cases:
            with self.subTest(given=given):
                self.assertIn(reason, self.queue.heat_problem({"load_limits": {"thermal": given}}))
        self.assertIsNone(self.queue.heat_problem({"load_limits": {"thermal": {"light": {"lower": {"package": 50}, "upper": {"package": 55}}}}}))


class TestHoldAndLearned(fixtures.Commands, unittest.TestCase):
    def harnessed(self, *args: str) -> list[str]:
        return [sys.executable, "-c", HARNESS, str(fixtures.QUEUE), str(POLL), str(written(self.base / "own", OWN)), *args]

    def ran(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(self.harnessed(*args), cwd=self.base, env=self.env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              timeout=60, check=False)

    def warm(self, cores: list[float]) -> None:
        coretemp(self.base / "hot-sys", 0, 60.0, cores)
        self.env["KVB_QUEUE_SYS"] = str(self.base / "hot-sys")

    def test_a_heavy_hold_waits_while_the_median_sits_over_the_hold_upper_and_starts_once_every_metric_is_under_its_lower(self):
        self.cfg["load_limits"]["thermal"] = gated(1)["load_limits"]["thermal"]
        self.write_config()
        self.warm([80.0, 95.0, 96.0])
        ran, err = self.base / "ran", self.base / "hold.err"
        with open(err, "w", encoding="utf-8") as handle:
            hold = subprocess.Popen(self.harnessed("hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--", "touch", str(ran)),
                                    cwd=self.base, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=handle)
        self.addCleanup(hold.wait)
        self.addCleanup(hold.kill)
        self.wait_for(lambda: "core median 95 °C reaches the hold step 90 °C" in err.read_text(encoding="utf-8"))
        self.warm([80.0, 87.0, 88.0])
        self.wait_for(lambda: "core median 87 °C stays held until it cools to 85 °C (hold step 90 °C)" in err.read_text(encoding="utf-8"))
        self.assertFalse(ran.exists())
        self.warm([70.0, 80.0, 81.0])
        self.assertEqual(hold.wait(timeout=30), 0, err.read_text(encoding="utf-8"))
        self.assertTrue(ran.exists())

    def test_learned_shows_package_min_median_max_and_the_step_and_list_names_them(self):
        self.warm([61.0, 74.0, 76.0, 92.0])
        learned = self.ran("learned", "--json")
        self.assertEqual(learned.returncode, 0, learned.stderr)
        gate = json.loads(learned.stdout)["thermal_gate"]
        self.assertEqual(gate["reading"], {"package": 60.0, "min": 61.0, "median": 75.0, "second": 76.0, "max": 92.0})
        self.assertEqual((gate["step"], gate["reason"]), ("none", "core median 75 °C reaches the hold step 70 °C"))
        self.assertEqual((gate["polls"], gate["legacy"], gate["bounds"]), (OWN["thermal"]["polls"], False, OWN["bounds"]))
        listed = self.ran("list")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertIn("; heat none: package 60 °C, core min 61 °C, core median 75 °C, core second 76 °C, core max 92 °C over 2 polls; outside", listed.stdout)

    def test_negative_control_a_cool_stub_gives_the_full_step_without_a_reason(self):
        gate = json.loads(self.ran("learned", "--json").stdout)["thermal_gate"]
        self.assertEqual((gate["step"], gate["reason"]), ("full", None))


if __name__ == "__main__":
    unittest.main()
