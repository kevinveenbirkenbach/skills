from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB

GRAPH3D = HUB / "templates" / "page-graph3d.js"
PROBE = r"""
const fs = require("fs");
const vm = require("vm");
class El {
  constructor(tag, attrs, kids) { Object.assign(this, {tag, attrs, kids}); }
  get cls() { return String(this.attrs.class || "").split(/\s+/).filter(Boolean); }
  all() { return this.kids.filter((kid) => kid instanceof El).flatMap((kid) => [kid, ...kid.all()]); }
  texts() { return this.kids.flatMap((kid) => (kid instanceof El ? kid.texts() : [String(kid)])); }
}
const h = (tag, attrs, ...kids) => new El(tag, attrs || {}, kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false));
const named = (label, hint) => ({title: hint || label, "aria-label": label});
const icon = (name) => h("svg", {class: `bi ${name}`, "data-icon": name});
const context = vm.createContext({
  h, named, icon, iconBtn: (name, label, cls, run, hint) => h("button", {type: "button", class: `${cls} icon-only`, ...named(label, hint), on: {click: run}}, icon(name)),
  nodeSearch: () => h("input", {type: "search", class: "field", "aria-label": "Find a node"}), space: {views: {graph: {axis: "none"}}}, calm: {matches: false},
  setView: () => null, ui: {screen: "artifacts"}, window: {requestAnimationFrame: () => 0, cancelAnimationFrame: () => null}, document: {},
});
vm.runInContext(`${fs.readFileSync(process.argv[1], "utf8")}
globalThis.probe = {layoutTools};`, context);
const read = (bar) => ({
  kids: bar.kids.map((kid) => kid.cls.find((name) => ["segmented", "space-hint"].includes(name)) || kid.tag),
  hints: bar.all().filter((node) => node.cls.includes("space-hint")).map((node) => ({
    tag: node.tag, role: node.attrs.role, tabindex: node.attrs.tabindex, label: node.attrs["aria-label"], title: node.attrs.title,
    icons: node.all().filter((kid) => kid.tag === "svg").map((kid) => kid.attrs["data-icon"]), text: node.texts().join(""),
  })),
  texts: bar.texts().filter((value) => value.trim()),
  buttons: bar.all().filter((node) => node.tag === "button").map((node) => ({label: node.attrs["aria-label"], text: node.texts().join("").trim(), icons: node.all().filter((kid) => kid.tag === "svg").length})),
});
console.log(JSON.stringify({
  bars: Object.fromEntries(["artifacts", "agents", "tasks"].map((tab) => [tab, read(context.probe.layoutTools(tab))])),
}));
"""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestSpaceTools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(GRAPH3D)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.found = json.loads(done.stdout)

    def test_every_lane_bar_holds_one_focusable_info_icon_whose_tooltip_carries_the_hint(self):
        for tab, bar in self.found["bars"].items():
            with self.subTest(tab=tab):
                [hint] = bar["hints"]
                self.assertEqual((hint["role"], hint["tabindex"], hint["icons"], hint["text"]), ("img", "0", ["bi-info-circle"], ""), hint)
                self.assertTrue(hint["label"] and hint["title"] and hint["title"] != hint["label"], hint)
                self.assertEqual([gesture for gesture in ("Drag", "right drag", "wheel", "click") if gesture not in hint["title"]], [], hint)

    def test_no_text_node_of_the_bar_says_the_hint_or_any_other_sentence(self):
        for tab, bar in self.found["bars"].items():
            with self.subTest(tab=tab):
                self.assertEqual(bar["texts"], [], bar)

    def test_the_view_modes_are_one_icon_group_and_every_button_names_itself_in_its_tooltip(self):
        for tab, bar in self.found["bars"].items():
            with self.subTest(tab=tab):
                self.assertEqual(bar["kids"][:3], ["segmented", "button", "space-hint"], bar)
                self.assertTrue(all(button["label"] and button["text"] == "" and button["icons"] == 1 for button in bar["buttons"]), bar)


if __name__ == "__main__":
    unittest.main()
