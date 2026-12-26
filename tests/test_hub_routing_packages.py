from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from test_hub_routing_page import PAGE

PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const h = (tag, attrs, ...children) => ({tag, attrs, children, addEventListener() {}});
const context = vm.createContext({Object, Math, Array, Number, String, JSON, h, icon: (name) => ({icon: name})});
vm.runInContext(fs.readFileSync(process.argv[1], "utf8") + "\nthis.packageChange = packageChange; this.packageRouting = packageRouting;", context);
const setting = {general: {point: {quality: 50, speed: 20, tokens: 30}, mode: "serial", lanes: 4, classes: {}}, agents: {}, packages: {"work/a": {lanes: 2, tier: "fast"}, "work/b": {mode: "parallel"}}};
const shown = (task) => {
  const node = context.packageRouting(task);
  return node ? [node.tag, node.attrs["data-package-routing"]] : null;
};
console.log(JSON.stringify({
  set: context.packageChange(setting, "work/c", {mode: "parallel", tier: "", pin: "codex:gpt-5"}).packages["work/c"],
  kept: context.packageChange(setting, "work/a", {mode: "", tier: "deep", pin: ""}).packages["work/a"],
  dropped: Object.hasOwn(context.packageChange(setting, "work/b", {mode: "", tier: "", pin: ""}).packages, "work/b"),
  untouched: setting.packages,
  fields: [shown("work/a"), shown(""), shown("operator/push-1"), shown("-bad"), shown(null)],
}));
"""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestPackageRouting(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(PAGE)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.data = json.loads(done.stdout)

    def test_a_task_carries_mode_tier_and_pin_as_its_package_entry_and_keeps_its_lanes(self):
        self.assertEqual(self.data["set"], {"mode": "parallel", "pin": "codex:gpt-5"})
        self.assertEqual(self.data["kept"], {"lanes": 2, "tier": "deep"})
        self.assertEqual(self.data["untouched"], {"work/a": {"lanes": 2, "tier": "fast"}, "work/b": {"mode": "parallel"}})

    def test_a_package_that_sets_nothing_is_dropped(self):
        self.assertFalse(self.data["dropped"])

    def test_a_task_shows_the_field_and_a_level_the_spawn_path_cannot_carry_shows_none(self):
        self.assertEqual(self.data["fields"], [["details", "work/a"], None, None, None, None])


if __name__ == "__main__":
    unittest.main()
