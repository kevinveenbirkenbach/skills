from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "orchestrator" / "templates"
RING = TEMPLATES / "scorering.js"
PAGE = r"""
const fs = require("fs");
const source = ["scorering.js", "page-dom.js", "page-ring.js"].map((name) => fs.readFileSync(`${process.argv[1]}/${name}`, "utf8")).join("\n");
const refused = [];
class FakeNode {
  constructor(tag) {
    const props = {};
    Object.assign(this, {tag, attrs: {}, nodes: [], listeners: {}, classList: {add() {}, remove() {}}, dataset: {},
      style: {setProperty: (key, value) => { props[key] = String(value); }, getPropertyValue: (key) => props[key] || ""}});
  }
  setAttribute(key, value) {
    if (key === "style") {
      refused.push(this.tag);
      return;
    }
    this.attrs[key] = String(value);
  }
  getAttribute(key) { return key in this.attrs ? this.attrs[key] : null; }
  append(...kids) { this.nodes.push(...kids); }
  addEventListener(name, run) { (this.listeners[name] ||= []).push(run); }
}
const stub = new Proxy(function () {}, {get: (target, key) => (key === Symbol.toPrimitive ? () => "" : key === Symbol.iterator ? [][Symbol.iterator].bind([]) : stub), apply: () => stub, construct: () => stub});
const provided = {document: {createElement: (tag) => new FakeNode(tag), createElementNS: (ns, tag) => new FakeNode(tag)}, Node: FakeNode, window: {setTimeout: () => 0, clearTimeout: () => {}}};
const scope = new Proxy({}, {has: (target, key) => typeof key === "string" && (key in provided || !(key in globalThis)), get: (target, key) => (key === Symbol.unscopables ? undefined : key in provided ? provided[key] : stub)});
const {scoreRing, ScoreRing} = new Function("scope", `with (scope) {\n${source}\nreturn {scoreRing, ScoreRing};\n}`)(scope);
const ring = scoreRing(88, [{metric: "fix", emoji: "🎯", label: "Fix", value: 90, good: 90, reason: "tests"}, {metric: "legal", emoji: "⚖️", label: "Legal", value: 100, good: 100, reason: ""}], "Merge now");
const points = ring.nodes.find((node) => node.attrs.class === "score-orbit").nodes;
console.log(JSON.stringify({
  refused,
  ring: ["--ring-tone", "--ring-fill"].map((key) => ring.style.getPropertyValue(key)),
  expected: ScoreRing.tone(88),
  points: points.map((node) => ["--i", "--n", "--point-tone"].map((key) => node.style.getPropertyValue(key))),
}));
"""
PROBE = """
const ring = require(process.argv[1]);
const chips = [{id: "fix", emoji: "🎯", label: "Fix", value: "92 %"}, {id: "break", emoji: "💥", label: "Break", value: "4 %"}, {id: "efficiency", emoji: "💸", label: "Tokens", value: "–"},
  {id: "score", emoji: "🏆", label: "Score", value: "87"}];
console.log(JSON.stringify({
  tones: [0, 50, 100, -5, 140, null].map(ring.tone),
  good: [ring.goodness("fix", 80), ring.goodness("break", 4), ring.goodness("tokens", 50), ring.goodness("tokens", 200)],
  subs: ring.subsOf({legal: {value: 100, reason: ""}, fix: {value: 90, reason: "tests", source: "agent"}, beauty: {value: 1}}).map((sub) => [sub.metric, sub.good, sub.reason]),
  chips: ring.fromChips(chips),
}));
"""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestScoreRing(unittest.TestCase):
    def test_colour_grade_goodness_and_points(self):
        done = subprocess.run(["node", "-e", PROBE, str(RING)], capture_output=True, text=True, check=True)
        found = json.loads(done.stdout)
        self.assertEqual(found["tones"], ["hsl(0 75% 45%)", "hsl(60 75% 45%)", "hsl(120 75% 45%)", "hsl(0 75% 45%)", "hsl(120 75% 45%)", "hsl(0 0% 60%)"])
        self.assertEqual(found["good"], [80, 96, 100, 50])
        self.assertEqual(found["subs"], [["fix", 90, "tests"], ["legal", 100, ""]])
        self.assertEqual(found["chips"]["overall"], 87)
        self.assertEqual([sub["metric"] for sub in found["chips"]["subs"]], ["fix", "break"])

    def test_the_ring_and_its_points_take_their_tone_through_the_cssom_which_the_nonce_csp_allows(self):
        done = subprocess.run(["node", "-e", PAGE, str(TEMPLATES)], capture_output=True, text=True, check=True)
        found = json.loads(done.stdout)
        self.assertEqual(found["refused"], [])
        self.assertEqual(found["ring"], [found["expected"], "88"])
        self.assertEqual([point[:2] for point in found["points"]], [["0", "2"], ["1", "2"]])
        self.assertTrue(all(point[2].startswith("hsl(") for point in found["points"]), found["points"])


if __name__ == "__main__":
    unittest.main()
