from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB
from test_hub_tab_flyout import DOM_STUB

TEMPLATES = HUB / "templates"
FEWEST = ["cpu", "ram"]
FIELDS = ["tasks", "commits", "krs", "tokens", "cpu", "ram", "vram", "swap", "disk"]
PROBE = DOM_STUB + r"""
const fs = require("fs");
const vm = require("vm");
const [dir, raw] = process.argv.slice(1);
const given = JSON.parse(raw);
const saved = [];
const context = vm.createContext({
  console, JSON, Math, Object, Array, String, Number, Boolean, Promise, Map, Set,
  h, s: h, icon, named, document: doc, window: {matchMedia: () => ({matches: false})},
  settings: {rates: given.rates},
  saveSettings: async (next) => { saved.push(next.rates); return given.holds; },
  accountChipToggle: () => h("button", {type: "button", class: "account-chip-toggle"}),
});
vm.runInContext(fs.readFileSync(`${dir}/page-rates.js`, "utf8"), context);
const panel = context.stripControls();
const steer = vm.runInContext("rateView", context).steer;
const shown = () => ({unit: steer.unit.value, fields: steer.fields.map(({id, box}) => [id, Boolean(box.checked), Boolean(box.disabled)])});
(async () => {
  const before = shown();
  steer.fields.find(({id}) => id === given.toggle).box.fire("change", {});
  steer.unit.value = given.period;
  steer.unit.fire("change", {});
  await new Promise((resolve) => setImmediate(resolve));
  console.log(JSON.stringify({panel: [panel.tag, panel.attrs["aria-label"], Object.hasOwn(panel.attrs, "data-panel")], head: Boolean(panel.querySelector(".account-chip-toggle")), before, saved, after: shown()}));
})();
"""


def strip(holds: bool) -> dict:
    """Args:
        holds: whether the settings save holds.

    Returns:
        The Controls › Strip leaf drawn over the FEWEST fields per hour, then a switch of disk and a pick of the day unit.
    """
    given = {"rates": {"period": "hour", "metrics": FEWEST}, "holds": holds, "toggle": "disk", "period": "day"}
    done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES), json.dumps(given)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestStripLeaf(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.held = strip(True)
        cls.refused = strip(False)

    def test_the_leaf_holds_the_account_chip_switch_the_unit_and_a_switch_per_field_locked_at_the_fewest(self):
        self.assertEqual((self.held["panel"], self.held["head"]), (["section", "Strip", False], True))
        self.assertEqual(self.held["before"], {"unit": "hour", "fields": [[field, field in FEWEST, field in FEWEST] for field in FIELDS]})

    def test_a_switch_and_a_unit_each_save_the_settings_once(self):
        self.assertEqual(self.held["saved"], [{"period": "hour", "metrics": [*FEWEST, "disk"]}, {"period": "day", "metrics": FEWEST}])
        self.assertEqual(self.held["after"]["unit"], "day")

    def test_negative_control_a_refused_save_returns_the_controls_to_the_settings_in_force(self):
        self.assertEqual(len(self.refused["saved"]), 2)
        self.assertEqual(self.refused["after"], self.refused["before"])
