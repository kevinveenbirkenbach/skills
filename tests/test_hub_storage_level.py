from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
import unittest

from hub_case import HubCase
from hub_support import HUB
from kvb_orchestrator.mastercleanup import PLAN
from kvb_orchestrator.storagelevel import CALM, latest_readings, readings, storage_level

TEMPLATES = HUB / "templates"
STYLE = TEMPLATES / "style-master.css"
BANDS = {
    "cpu": {"lower": 70, "upper": 90, "stop": 95, "mayday": 99},
    "ram": {"lower": 70, "upper": 85, "stop": 92, "mayday": 97},
    "swap": {"lower": 20, "upper": 60, "stop": 85, "mayday": 90},
    "disk": {"lower": 70, "upper": 85, "stop": 95, "mayday": 98},
    "psi": {"lower": 1, "upper": 10, "stop": 30, "mayday": 60},
}
LOW_ITEMS = [{"id": letter * 16, "area": "cache", "name": letter, "risk": "low", "owner": "kvb-cleanup", "breaks": "x", "size_bytes": 1, "signed": False, "fingerprint": letter * 64} for letter in "ab"]
DANGER = {"level": "danger", "red": 0.4, "source": "swap", "value": 87.0, "band": "stop", "limit": 85.0}
CLICK = " · click opens the master cleanup"


def sample(t: float, disk: float, ram: float, swap: float) -> dict:
    return {"t": t, "disks": [{"mount": "/", "used": int(disk * 10), "total": 1000}, {"mount": "/boot", "used": 1, "total": 1000}], "ram": ram, "swap": swap, "cpu": 5.0}


class TestStorageLevel(unittest.TestCase):
    def level(self, disk: float | None, ram: float | None, swap: float | None, bands: dict | None = BANDS) -> dict:
        return storage_level({"disk": disk, "ram": ram, "swap": swap}, bands)

    def test_every_source_below_upper_is_neutral(self):
        found = self.level(60, 70, 50)
        self.assertEqual((found["level"], found["red"]), ("neutral", 0.0))
        self.assertEqual((found["source"], found["band"], found["limit"]), ("swap", "upper", 60.0))

    def test_ram_between_upper_and_stop_is_relevant_and_names_ram(self):
        self.assertEqual(self.level(60, 87, 50), {"level": "relevant", "red": 0.0, "source": "ram", "value": 87.0, "band": "upper", "limit": 85.0})

    def test_swap_between_stop_and_mayday_is_danger_with_its_red_share(self):
        self.assertEqual(self.level(60, 70, 87), DANGER)

    def test_at_and_above_mayday_is_full_red(self):
        for swap in (90, 99.5):
            with self.subTest(swap=swap):
                self.assertEqual((self.level(60, 70, swap)["red"], self.level(60, 70, swap)["band"]), (1.0, "mayday"))

    def test_the_worst_source_wins(self):
        self.assertEqual(self.level(60, 87, 87)["source"], "swap")
        self.assertEqual(self.level(96, 95, 50)["source"], "ram")

    def test_a_missing_source_or_band_counts_as_below_upper_and_no_limits_json_is_neutral(self):
        self.assertEqual(self.level(None, None, None), CALM)
        self.assertEqual(self.level(99, 87, None)["source"], "disk")
        self.assertEqual(self.level(None, 70, 99, {**BANDS, "swap": {**BANDS["swap"], "stop": None}})["level"], "neutral")
        self.assertEqual(self.level(99, 99, 99, None), CALM)
        self.assertEqual(self.level(99, 99, 99, {}), CALM)

    def test_a_sample_row_reads_the_fullest_disk_and_refuses_what_is_no_percent(self):
        self.assertEqual(readings(sample(1.0, 60, 70, 50)), {"disk": 60.0, "ram": 70.0, "swap": 50.0})
        self.assertEqual(readings({"disks": [{"used": 5, "total": 0}, "x"], "ram": True, "swap": 101}), {"disk": None, "ram": None, "swap": None})
        self.assertEqual(readings(None), {"disk": None, "ram": None, "swap": None})


PROBE = """
const fs = require("fs");
const vm = require("vm");
const [file, items, cases] = [process.argv[1], JSON.parse(process.argv[2]), JSON.parse(process.argv[3])];
const button = {dataset: {}, title: "", attrs: {}, props: {}, setAttribute(key, value) { this.attrs[key] = value; }, addEventListener() {}};
button.style = {setProperty: (key, value) => { button.props[key] = value; }};
const context = vm.createContext({document: {getElementById: (id) => (id === "master-open" ? button : null)}, window: {setTimeout: () => 0, clearTimeout: () => null, setInterval: () => null}});
vm.runInContext(`${fs.readFileSync(file, "utf8")}
globalThis.probe = {master, masterAdapt, drawMasterIcon};`, context);
const {probe} = context;
const looks = cases.map((storage) => {
  probe.master.view = probe.masterAdapt({items, storage});
  probe.master.ticks = new Set(items.map((item) => item.id));
  for (const key of Object.keys(button.dataset)) {
    delete button.dataset[key];
  }
  probe.drawMasterIcon();
  return {dataset: {...button.dataset}, red: button.props["--master-red"] || "", title: button.title};
});
console.log(JSON.stringify(looks));
"""


def page_looks(cases: list[dict | None]) -> list[dict]:
    done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES / "page-master.js"), json.dumps(LOW_ITEMS), json.dumps(cases)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestButtonLook(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cases = [dict(CALM), storage_level({"disk": 60, "ram": 87, "swap": 50}, BANDS), DANGER, None, {"level": "boom", "red": "x", "source": "cpu"}]
        cls.neutral, cls.relevant, cls.danger, cls.missing, cls.garbage = page_looks(cases)

    def test_negative_control_a_plan_of_only_low_items_leaves_the_button_neutral_without_ring_or_fill(self):
        self.assertEqual(self.neutral["dataset"], {"level": "neutral"})
        self.assertEqual(self.neutral["red"], "0%")

    def test_relevant_and_danger_carry_their_level_and_the_red_share(self):
        self.assertEqual((self.relevant["dataset"], self.relevant["red"]), ({"level": "relevant"}, "0%"))
        self.assertEqual((self.danger["dataset"], self.danger["red"]), ({"level": "danger"}, "40%"))

    def test_the_tooltip_names_the_deciding_source_its_value_and_its_band(self):
        self.assertEqual(self.relevant["title"], f"RAM 87 % (upper 85 %){CLICK}")
        self.assertEqual(self.danger["title"], f"Swap 87 % (stop 85 %){CLICK}")
        self.assertEqual(self.neutral["title"], f"Storage: no reading against limits.json{CLICK}")

    def test_a_missing_or_malformed_level_is_neutral(self):
        for found in (self.missing, self.garbage):
            with self.subTest(found=found):
                self.assertEqual((found["dataset"], found["red"]), ({"level": "neutral"}, "0%"))


def css_rules(text: str, context: tuple[str, ...] = ()) -> list[tuple[tuple[str, ...], str, dict[str, str]]]:
    """Returns:
        (context, selector, declarations) of every rule in text; nested
        blocks (@media, @keyframes, :where(.calm)) carry their prelude in
        context.
    """
    found, index = [], 0
    while (opening := text.find("{", index)) != -1:
        prelude, depth, end = text[index:opening].strip(), 1, opening + 1
        while depth:
            depth += {"{": 1, "}": -1}.get(text[end], 0)
            end += 1
        body = text[opening + 1:end - 1]
        if "{" in body:
            found += css_rules(body, (*context, prelude))
        else:
            found.append((context, prelude, {name.strip(): value.strip() for name, _, value in (part.partition(":") for part in body.split(";")) if name.strip()}))
        index = end
    return found


class TestButtonStyle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = css_rules(re.sub(r"/\*.*?\*/", "", STYLE.read_text(encoding="utf-8"), flags=re.DOTALL))

    def button(self, context: tuple[str, ...] = ()) -> dict[str, dict[str, str]]:
        return {selector: declared for where, selector, declared in self.rules if where == context and "master-open" in selector}

    def test_neutral_gets_no_style_of_its_own_so_it_looks_like_the_settings_button(self):
        for selector in self.button():
            with self.subTest(selector=selector):
                self.assertRegex(selector, r'^\.master-open\[data-level="(relevant|danger)"\]$')

    def test_relevant_is_coloured_and_still(self):
        declared = self.button()['.master-open[data-level="relevant"]']
        self.assertIn("color", declared)
        self.assertFalse({name for name in declared if name.startswith("animation")})

    def test_danger_pulses_about_2_5_s_by_opacity_alone(self):
        animation = self.button()['.master-open[data-level="danger"]']["animation"].split()
        self.assertIn("2.5s", animation)
        frames = [declared for where, _, declared in self.rules if where and where[-1] == f"@keyframes {animation[0]}"]
        self.assertTrue(frames)
        self.assertEqual({name for declared in frames for name in declared}, {"opacity"})
        self.assertEqual({float(declared["opacity"]) for declared in frames}, {0.55, 1.0})

    def test_calm_and_reduced_motion_stop_the_pulse(self):
        for context in ((":where(.calm)",), ("@media (prefers-reduced-motion: reduce)",)):
            with self.subTest(context=context):
                self.assertEqual(self.button(context), {'.master-open[data-level="danger"]': {"animation": "none"}})


class TestHubStorageLevel(HubCase):
    def write_samples(self, rows: list[dict]) -> None:
        folder = self.kept / "resources"
        folder.mkdir(exist_ok=True)
        (folder / "samples.jsonl").write_text(self.jsonl(rows), encoding="utf-8")

    def storage(self) -> dict:
        status, _, body = self.get("/api/master")
        self.assertEqual(status, 200, body)
        return json.loads(body)["storage"]

    def test_the_master_view_carries_the_level_from_limits_json_and_the_newest_host_reading(self):
        now = time.time()
        self.write_council({"limits.json": BANDS})
        self.write_samples([sample(now - 60, 99, 99, 99), sample(now, 60, 70, 87)])
        self.assertEqual(self.storage(), DANGER)
        (self.httpd.hub.master_spool.root / PLAN).write_text(json.dumps({"generated_at": 1.0, "urgency": 1, "items": LOW_ITEMS, "warnings": []}), encoding="utf-8")
        self.assertEqual(self.storage(), DANGER)
        self.write_samples([sample(now, 60, 87, 50)])
        self.assertEqual(self.storage()["level"], "relevant")

    def test_without_limits_json_or_a_fresh_reading_the_level_is_neutral(self):
        now = time.time()
        self.write_samples([sample(now, 99, 99, 99)])
        self.assertEqual(self.storage(), CALM)
        self.write_council({"limits.json": BANDS})
        self.write_samples([sample(now - 3600, 99, 99, 99)])
        self.assertEqual(self.storage(), CALM)
        self.assertEqual(latest_readings(self.kept / "resources" / "missing.jsonl", now), readings(None))


if __name__ == "__main__":
    unittest.main()
