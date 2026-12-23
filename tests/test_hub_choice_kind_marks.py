from __future__ import annotations

import json
import subprocess
import unittest

from hub_support import HUB

DIALOG = HUB / "templates" / "page-dialog.js"
MATCH = HUB / "templates" / "page-match.js"
ACCEPT_PROBE = r"""
const vm = require("vm");
const button = () => ({dataset: {}, attrs: {}, setAttribute(key, value) { this.attrs[key] = value; }});
const toggles = new Map([["m", new Set(["A", "B"])], ["one", new Set(["A"])]]);
const sandbox = {cardToggles: (card) => toggles.get(card.id) || new Set()};
vm.runInNewContext(`${process.argv[1]}; this.countAccept = countAccept;`, sandbox);
const run = (card) => {
  const target = button();
  target.dataset.count = "9";
  sandbox.countAccept(target, card);
  return {count: target.dataset.count === undefined ? null : target.dataset.count, label: target.attrs["aria-label"] || null};
};
console.log(JSON.stringify({
  multi: run({id: "m", kind: "decision", multi: true}),
  one: run({id: "one", kind: "decision", multi: true}),
  single: run({id: "s", kind: "decision", multi: false}),
  commit: run({id: "c", kind: "commit"}),
}));
"""
PROBE = r"""
const vm = require("vm");
const textOf = (node) => (typeof node === "string" ? node : node.kids.map(textOf).join(""));
class El {
  constructor(tag, attrs, kids) {
    this.tag = tag;
    this.kids = kids;
    this.listeners = {};
    this.attrs = {};
    for (const [key, value] of Object.entries(attrs || {})) {
      if (key === "on") {
        Object.entries(value).forEach(([name, run]) => this.addEventListener(name, run));
      } else if (value !== null && value !== undefined && value !== false) {
        this.attrs[key] = value;
      }
    }
    this.disabled = Boolean(this.attrs.disabled);
    this.value = "";
    this.dataset = {};
  }
  get className() { return this.attrs.class || ""; }
  get textContent() { return textOf(this); }
  set textContent(value) { this.kids = [String(value)]; }
  has(name) { return this.className.split(" ").includes(name); }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  getAttribute(key) { return Object.hasOwn(this.attrs, key) ? this.attrs[key] : null; }
  addEventListener(name, run) { (this.listeners[name] = this.listeners[name] || []).push(run); }
  fire(name) { (this.listeners[name] || []).forEach((run) => run({preventDefault: () => {}})); }
  all() { return this.kids.filter((kid) => kid instanceof El).flatMap((kid) => [kid, ...kid.all()]); }
  find(name) { return this.all().filter((kid) => kid.has(name)); }
}
const h = (tag, attrs, ...kids) => new El(tag, attrs, kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false));
const sandbox = {
  h, PICKED: "\n", OTHER_LIMIT: 1000, revealed: String, revealedLines: String, named: (label, hint) => ({title: hint || label, "aria-label": label}),
  icon: (name, cls) => h("svg", {class: `bi ${cls || ""}`, "data-icon": name}), mentionWire: (field) => field.value,
  showText: (node, text) => { node.textContent = text; },
};
vm.runInNewContext(process.argv[1], sandbox);
const dialogOf = (multi) => sandbox.choiceDialog({id: "q", multi, options: [{label: "A", description: ""}, {label: "B", description: ""}], recommended: ""}, {pick: () => {}, toggled: new Set(), toggle: null, chosen: "", locked: false, hint: "signs", group: "", other: "Other"});
const look = (dialog) => {
  const buttons = dialog.all().filter((node) => node.tag === "button" && node.has("option"));
  const count = dialog.find("choice-count")[0];
  const send = dialog.find("choice-send")[0];
  return {
    glyphs: buttons.map((button) => button.all().map((node) => node.attrs["data-icon"]).filter(Boolean)),
    chip: dialog.find("choice-chip").map((node) => node.textContent),
    hint: dialog.find("choice-hint").map((node) => node.textContent),
    count: count ? count.textContent : null,
    send: send ? send.textContent : null,
    pressed: buttons.map((button) => button.getAttribute("aria-pressed")),
  };
};
const out = {};
const multi = dialogOf(true);
out.multiBefore = look(multi);
multi.all().filter((node) => node.tag === "button" && node.has("option"))[0].fire("click");
out.multiAfter = look(multi);
out.single = look(dialogOf(false));
const previewed = sandbox.choiceDialog({id: "p", multi: false, options: [{label: "A", description: ""}, {label: "B", description: "", preview: "b-shot"}], recommended: ""}, {pick: () => {}, toggled: new Set(), toggle: null, chosen: "", locked: false, hint: "signs", group: "", other: "Other"});
const pane = previewed.find("choice-preview")[0];
const optionsOf = (dialog) => dialog.all().filter((node) => node.tag === "button" && node.has("option"));
const state = () => ({empty: pane.dataset.empty ?? pane.attrs["data-empty"], text: pane.textContent});
out.preview = {start: state()};
optionsOf(previewed)[1].fire("mouseenter");
out.preview.shown = state();
optionsOf(previewed)[0].fire("mouseenter");
out.preview.hidden = state();
console.log(JSON.stringify(out));
"""


class TestChoiceKindMarks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, DIALOG.read_text(encoding="utf-8")], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-4000:])
        cls.data = json.loads(done.stdout)

    def test_a_multi_decision_shows_checkbox_squares_a_chip_a_hint_and_a_counter(self):
        before = self.data["multiBefore"]
        self.assertEqual(before["glyphs"], [["bi-square", "bi-check-square-fill"]] * 2)
        self.assertEqual((before["chip"], before["hint"]), (["Multiple choice"], ["Tick every option that applies"]))
        self.assertEqual((before["count"], before["send"]), ("0 of 2 selected", "Send"))

    def test_toggling_one_option_updates_the_counter_and_names_the_count_on_send(self):
        after = self.data["multiAfter"]
        self.assertEqual((after["count"], after["send"], after["pressed"]), ("1 of 2 selected", "Send 1 option", ["true", "false"]))

    def test_a_single_decision_shows_radio_circles_and_a_single_choice_chip(self):
        single = self.data["single"]
        self.assertEqual(single["glyphs"], [["bi-circle", "bi-record-circle-fill"]] * 2)
        self.assertEqual((single["chip"], single["hint"], single["count"], single["send"]), (["Single choice"], ["Pick one option"], None, None))

    def test_the_preview_pane_stays_collapsed_until_an_option_with_a_preview_is_hovered(self):
        preview = self.data["preview"]
        self.assertEqual(preview["start"], {"empty": "true", "text": ""})
        self.assertEqual(preview["shown"], {"empty": "false", "text": "b-shot"})
        self.assertEqual(preview["hidden"], {"empty": "true", "text": ""})

    def test_the_deck_accept_of_a_multi_decision_carries_the_toggled_count(self):
        text = MATCH.read_text(encoding="utf-8")
        start = text.index("  function countAccept(")
        source = text[start:text.index("\n  }\n", start) + 4]
        done = subprocess.run(["node", "-e", ACCEPT_PROBE, source], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-4000:])
        data = json.loads(done.stdout)
        self.assertEqual(data["multi"], {"count": "2", "label": "Accept 2 options"})
        self.assertEqual(data["one"], {"count": "1", "label": "Accept 1 option"})
        self.assertEqual((data["single"], data["commit"]), ({"count": None, "label": None}, {"count": None, "label": None}))


if __name__ == "__main__":
    unittest.main()
