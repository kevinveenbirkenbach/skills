from __future__ import annotations

import functools
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

import hub_support
import resources as sampler
from kvb_orchestrator import machine

QUEUE_SCRIPT = hub_support.HUB.parent / "skills" / "kvb-org-queue" / "scripts" / "queue.py"
MANIFEST = hub_support.HUB.parent / "operator-scripts" / "manifest.json"
PANEL = hub_support.HUB / "templates" / "machine.js"
NAV = hub_support.HUB / "templates" / "nav.js"
T = 1_800_000_000
CPU0 = Path("devices") / "system" / "cpu" / "cpu0"


def sys_tree(root: Path, throttled: str | None, epp: str | None) -> None:
    if throttled is not None:
        (root / CPU0 / "thermal_throttle").mkdir(parents=True, exist_ok=True)
        (root / sampler.THROTTLE).write_text(f"{throttled}\n", encoding="utf-8")
    if epp is not None:
        (root / CPU0 / "cpufreq").mkdir(parents=True, exist_ok=True)
        (root / sampler.EPP).write_text(f"{epp}\n", encoding="utf-8")
        (root / sampler.EPP_CHOICES).write_text("default performance balance_performance balance_power power\n", encoding="utf-8")


class TestThrottle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root, self.state = Path(self.tmp.name) / "sys", Path(self.tmp.name) / "state"
        self.state.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def at(self, t: int, ms: str) -> float | None:
        sys_tree(self.root, ms, None)
        return sampler.throttle_since(self.root, self.state, t)

    def test_the_share_is_the_counter_delta_over_the_wall_time_since_the_last_sample(self):
        self.assertIsNone(self.at(T, "1000"))
        self.assertEqual(self.at(T + 60, "37000"), 60.0)
        self.assertEqual(json.loads((self.state / sampler.THROTTLED).read_text(encoding="utf-8")), [T + 60, 37000])

    def test_a_gap_a_counter_reset_and_a_missing_counter_give_none(self):
        self.at(T, "50000")
        self.assertIsNone(self.at(T + sampler.BUCKET + 1, "60000"))
        self.assertIsNone(self.at(T + sampler.BUCKET + 61, "100"))
        self.assertEqual(self.at(T + sampler.BUCKET + 121, "6100"), 10.0)
        self.assertIsNone(sampler.throttle_since(Path(self.tmp.name) / "no-sys", self.state, T))

    def test_the_energy_preference_and_its_choices_or_none(self):
        sys_tree(self.root, None, "balance_performance")
        self.assertEqual(sampler.epp_of(self.root), ("balance_performance", ["default", "performance", "balance_performance", "balance_power", "power"]))
        self.assertEqual(sampler.epp_of(Path(self.tmp.name) / "no-sys"), (None, None))


class TestSampleRow(unittest.TestCase):
    def test_a_sample_over_a_fixture_sys_carries_the_new_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, state = Path(tmp) / "sys", Path(tmp) / "state"
            state.mkdir()
            folder = root / "class" / "hwmon" / "hwmon7"
            folder.mkdir(parents=True)
            (folder / "name").write_text("coretemp\n", encoding="utf-8")
            (folder / "temp1_input").write_text("86540\n", encoding="utf-8")
            sys_tree(root, "1000", "performance")
            heat = sampler.sensor(QUEUE_SCRIPT)
            self.assertIsNot(heat, sampler.unsensed)
            row = sampler.sample(Path(tmp), root, functools.partial(sampler.queue_state, Path(tmp), Path(tmp) / "q.py", lambda _argv: None), lambda _argv: None,
                                 lambda _argv: (None, ""), state, heat, Path(tmp) / "no-scripts")
            self.assertEqual((row["temp_c"], row["throttle_pct"], row["epp"], row["epp_choices"][:2]), (86.5, None, "performance", ["default", "performance"]))
            bare = sampler.sample(Path(tmp), Path(tmp) / "none", dict, lambda _argv: None, lambda _argv: (None, ""), state, sampler.sensor(Path(tmp) / "q.py"), Path(tmp) / "no-scripts")
            self.assertEqual((bare["temp_c"], bare["throttle_pct"], bare["epp"], bare["epp_choices"]), (None, None, None, None))

    def test_set_epp_counts_as_installed_only_once_the_installed_manifest_holds_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(sampler.epp_script(Path(tmp)), {"installed": False, "choices": []})
            shutil.copyfile(MANIFEST, Path(tmp) / "manifest.json")
            self.assertEqual(sampler.epp_script(Path(tmp)), {"installed": True, "choices": ["default", "performance", "balance_performance", "balance_power", "power"]})


class TestPanelMath(unittest.TestCase):
    def test_the_panel_throttle_is_the_sampled_seconds_weighted_mean_of_the_last_15_minutes(self):
        rows = [{"t": T - 600 + i, "throttle_pct": 0.0} for i in range(5)] + [{"t": T - 300 + i, "throttle_pct": 60.0} for i in range(10)]
        self.assertEqual(machine.throttle_mean(rows, T), 40.0)
        self.assertEqual(machine.throttle_mean([*rows, {"t": T - machine.WINDOW - 1, "throttle_pct": 100.0}], T), 40.0)
        self.assertEqual(machine.throttle_mean([{"t": T - 60, "throttle_pct": 0.0, "span": 900}, {"t": T, "throttle_pct": 90.0}], T), 5.6)
        self.assertIsNone(machine.throttle_mean([{"t": T, "throttle_pct": None}], T))

    def test_the_bands_come_from_the_limits_in_force(self):
        held = {metric: dict(zip(("lower", "upper", "stop", "mayday"), row, strict=True)) for metric, row in {"cpu": (70, 80, 95, 99), "ram": (75, 82, 94, 97)}.items()}
        self.assertEqual(machine.bands_of(held), {"cpu": {"lower": 70.0, "upper": 80.0}, "ram": {"lower": 75.0, "upper": 82.0}})
        self.assertIsNone(machine.bands_of(None))
        self.assertIsNone(machine.bands_of({"cpu": {"lower": "70", "upper": 80}}))

    def test_only_the_two_heat_keys_pass_as_panel_config(self):
        self.assertEqual(machine.heat_argv("load_limits.temp_cap_c", "80"), ["config", "set", "load_limits.temp_cap_c", "80"])
        with self.assertRaises(machine.ToolError):
            machine.heat_argv("load_limits.band_low", "10")
        with self.assertRaises(machine.ToolError):
            machine.heat_argv("load_limits.held_nice", 0)


class Runs:
    def __init__(self):
        self.calls: list[tuple[str, list[str]]] = []

    def run(self, script: str, args: list[str]) -> dict:
        self.calls.append((script, args))
        return {"code": 0, "stdout": "", "stderr": ""}


class Panel(machine.Machine):
    def __init__(self, kept: Path):
        self.kept, self.scripts = kept, Runs()

    def queue_view(self) -> dict:
        return {"learned": None}

    def limits_view(self) -> dict:
        return {"limits": None, "base": None}

    def proven(self, proof: object, items: list[dict]) -> None:
        return None


class TestEppCard(unittest.TestCase):
    def save(self, installed: bool) -> tuple[Panel, dict | str]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name) / "resources"
        folder.mkdir()
        script = {"installed": installed, "choices": ["default", "power"] if installed else []}
        (folder / "samples.jsonl").write_text(json.dumps({"t": int(time.time()), "epp": "default", "epp_script": script}) + "\n", encoding="utf-8")
        panel = Panel(Path(tmp.name))
        try:
            return panel, panel.save_machine(json.dumps({"limits": None, "base": None, "config": {}, "epp": "power", "proof": None}).encode())
        except machine.ToolError as error:
            return panel, str(error)

    def test_an_installed_set_epp_takes_the_change_as_its_script_card(self):
        panel, view = self.save(True)
        self.assertEqual(panel.scripts.calls, [(machine.OPERATOR_SCRIPT, ["add", "machine-epp", "--script", "set_epp", "--param", "epp=power", "--reason", machine.EPP_REASON, "--session", "Machine panel"])])
        self.assertEqual((view["epp_ready"], view["epp_choices"]), (True, ["default", "power"]))

    def test_no_card_while_set_epp_is_not_installed_yet(self):
        panel, refused = self.save(False)
        self.assertEqual(panel.scripts.calls, [])
        self.assertIn("not installed yet", refused)


PROBE = """
const Panel = require(process.argv[1]);
const Nav = require(process.argv[2]);
const data = {temp_c: 94, throttle_pct: 58, cpu: 40, temp_cap_c: 85, held_nice: 1, epp: "balance_performance",
  bands: {cpu: {lower: 70, upper: 80}, ram: {lower: 75, upper: 82}},
  limits: {cpu: {lower: 70, upper: 80, stop: 95, mayday: 99}, ram: {lower: 75, upper: 82, stop: 94, mayday: 97}, psi: {lower: 1, upper: 10, stop: 30, mayday: 60}}};
const now = Panel.initial(data);
const cooler = Panel.reading(Panel.GAUGES[0], {...data, temp_c: 80});
const moved = {...now, cpu: Panel.moved(now.cpu, "lower", 85, Panel.top(data, "cpu"))};
const ceiling = [Panel.top(data, "cpu"), Panel.top(data, "ram"), Panel.top({...data, limits: {cpu: {stop: {value: 4, unit: "cores"}}}}, "cpu"), Panel.top({...data, limits: null}, "cpu"),
  Panel.moved(now.cpu, "upper", 100, Panel.top(data, "cpu")), Panel.moved(now.cpu, "lower", 100, Panel.top(data, "cpu")),
  Panel.top({...data, limits: {cpu: {stop: {value: 7, unit: "cores"}}}, stops: {cpu: 87.5, ram: null}}, "cpu")];
const ordered = Panel.changes(data, {...now, cpu: ceiling[4], ram: Panel.moved(now.ram, "upper", 100, Panel.top(data, "ram"))}).limits;
const change = Panel.changes(data, {...moved, cap: 80, nice: false, epp: "power"});
const polled = {...data, temp_c: 95};
console.log(JSON.stringify({
  ceiling, ordered,
  rebuild: [Panel.rebuild(null, data, null), Panel.rebuild(data, polled, {...now, cap: 80}), Panel.rebuild(data, polled, moved), Panel.rebuild(data, polled, now), Panel.rebuild(data, data, now)],
  hot: Panel.reading(Panel.GAUGES[0], data), cooler: [cooler.hot, cooler.cap], none: Panel.reading(Panel.GAUGES[1], {}),
  unchanged: Panel.changes(data, Panel.initial(data)), moved: moved.cpu, change,
  signed: Panel.signed(change, true), tighter: Panel.signed(change, false),
  tips: [...[...Panel.GAUGES, ...Panel.BANDS, Panel.CAP, Panel.NICE, Panel.EPP].map((spec) => spec.tip), Panel.EPP.missing],
  routes: [Nav.route("#resources", 0), Nav.route("#resources/machine", 0)], leaves: Nav.leaves("resources"), problems: Nav.subViewProblems(),
}));
"""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestPanelProbe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(PANEL), str(NAV)], capture_output=True, text=True, timeout=60, check=True)
        cls.data = json.loads(done.stdout)

    def test_the_temperature_gauge_marks_the_cap_and_turns_hot_at_it(self):
        self.assertEqual(self.data["hot"], {"value": 94, "share": 94 / 110, "text": "94 °C", "hot": True, "cap": 85 / 110})
        self.assertEqual(self.data["cooler"], [False, 85 / 110])
        self.assertEqual((self.data["none"]["text"], self.data["none"]["cap"]), ("–", None))

    def test_save_shows_only_after_a_change_and_carries_every_changed_value(self):
        self.assertIsNone(self.data["unchanged"])
        self.assertEqual(self.data["moved"], {"lower": 79, "upper": 80})
        change = self.data["change"]
        self.assertEqual((change["limits"]["cpu"], change["limits"]["psi"]), ({"lower": 79, "upper": 80, "stop": 95, "mayday": 99}, {"lower": 1, "upper": 10, "stop": 30, "mayday": 60}))
        self.assertEqual((change["config"], change["epp"]), ({"load_limits.temp_cap_c": "80", "load_limits.held_nice": "0"}, "power"))

    def test_an_upper_thumb_stops_one_below_the_stop_level_and_a_lower_one_one_below_the_upper_so_a_save_keeps_the_order(self):
        self.assertEqual(self.data["ceiling"], [94, 93, 100, 100, {"lower": 70, "upper": 94}, {"lower": 79, "upper": 80}, 87])
        for levels in (self.data["ordered"]["cpu"], self.data["ordered"]["ram"]):
            self.assertLess(levels["lower"], levels["upper"])
            self.assertLess(levels["upper"], levels["stop"])

    def test_a_poll_rebuilds_the_controls_only_while_nothing_is_staged(self):
        self.assertEqual(self.data["rebuild"], [True, False, False, True, False])

    def test_one_passkey_covers_a_looser_band_and_every_config_change(self):
        queue = [{"kind": "queue", "argv": ["config", "set", "load_limits.temp_cap_c", "80"]}, {"kind": "queue", "argv": ["config", "set", "load_limits.held_nice", "0"]}]
        self.assertEqual(self.data["signed"], [{"kind": "limits", "limits": self.data["change"]["limits"]}, *queue])
        self.assertEqual(self.data["tighter"], queue)

    def test_every_tooltip_names_its_source_and_the_epp_one_says_not_installed_yet(self):
        tips = self.data["tips"]
        self.assertTrue(all(len(tip) > 20 and "\n" not in tip for tip in tips))
        self.assertIn("temp1_input", tips[0])
        self.assertIn("package_throttle_total_time_ms", tips[1])
        self.assertIn("not installed yet", tips[-1])

    def test_resources_redirects_to_its_first_leaf_and_machine_is_a_leaf(self):
        self.assertEqual(self.data["routes"][0], {"screen": "resources", "view": "overview", "redirect": "#resources/overview"})
        self.assertEqual(self.data["routes"][1], {"screen": "resources", "view": "machine", "redirect": None})
        self.assertEqual(self.data["leaves"], ["overview", "machine"])
        self.assertEqual(self.data["problems"], [])


if __name__ == "__main__":
    unittest.main()
