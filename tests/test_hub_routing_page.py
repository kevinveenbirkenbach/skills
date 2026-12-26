from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

PAGE = Path(__file__).resolve().parents[1] / "orchestrator" / "templates" / "page-routing.js"
PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const context = vm.createContext({Object, Math, Array, Number, String, JSON});
vm.runInContext(fs.readFileSync(process.argv[2], "utf8") + fs.readFileSync(process.argv[1], "utf8") + "\nthis.RoutingMath = RoutingMath; this.pinProblem = pinProblem;", context);
const math = context.RoutingMath;
const drags = [];
for (let x = -40; x <= 280; x += 7) {
  for (let y = -40; y <= 260; y += 11) {
    drags.push(math.weightsAt(x, y));
  }
}
const corners = Object.fromEntries(math.WEIGHTS.map((key) => [key, math.weightsAt(...math.CORNERS[key])]));
const back = [{quality: 50, speed: 20, tokens: 30}, {quality: 0, speed: 0, tokens: 100}, {quality: 33, speed: 33, tokens: 34}].map((point) => math.weightsAt(...math.place(point)));
console.log(JSON.stringify({
  sums: [...new Set(drags.map((point) => point.quality + point.speed + point.tokens))],
  whole: drags.every((point) => math.WEIGHTS.every((key) => Number.isInteger(point[key]) && point[key] >= 0 && point[key] <= 100)),
  corners, back,
  thirds: math.rounded({quality: 1, speed: 1, tokens: 1}),
  pins: ["", "codex:gpt-5", "vim:x", "nocolon"].map((pin) => context.pinProblem(["claude-code", "codex"], pin)),
}));
"""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestRoutingTriangle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(PAGE), str(PAGE.with_name("routingmath.js"))], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.data = json.loads(done.stdout)

    def test_the_weights_after_any_drag_are_whole_percent_and_sum_to_100(self):
        self.assertEqual((self.data["sums"], self.data["whole"]), ([100], True))

    def test_each_corner_is_all_of_its_weight_and_a_placed_point_reads_back_unchanged(self):
        self.assertEqual(self.data["corners"], {
            "quality": {"quality": 100, "speed": 0, "tokens": 0}, "speed": {"quality": 0, "speed": 100, "tokens": 0}, "tokens": {"quality": 0, "speed": 0, "tokens": 100}})
        self.assertEqual(self.data["back"], [{"quality": 50, "speed": 20, "tokens": 30}, {"quality": 0, "speed": 0, "tokens": 100}, {"quality": 33, "speed": 33, "tokens": 34}])
        self.assertEqual(sum(self.data["thirds"].values()), 100)

    def test_a_pin_without_an_adapter_names_why_and_none_or_a_known_one_passes(self):
        self.assertEqual(self.data["pins"][:2], ["", ""])
        self.assertIn("vim has no adapter", self.data["pins"][2])
        self.assertIn("nocolon has no adapter", self.data["pins"][3])


if __name__ == "__main__":
    unittest.main()
