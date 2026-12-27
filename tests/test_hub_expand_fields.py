from __future__ import annotations

import json
import subprocess
import unittest

from hub_support import HUB

MIC = HUB / "templates" / "page-mic.js"
PROBE = r"""
const fs = require("fs");
const vm = require("vm");
class El {
  constructor(tag, attrs) {
    Object.assign(this, {tagName: tag.toUpperCase(), attrs: {}, dataset: {}, children: [], handlers: {}, classes: new Set(), hidden: false, value: "", parentElement: null, selectionStart: 0, selectionEnd: 0, maxLength: -1, placeholder: "", rows: 0, form: null, title: ""});
    for (const [key, value] of Object.entries(attrs || {})) {
      if (value === null || value === undefined) {
        continue;
      }
      if (key === "class") {
        value.split(" ").forEach((name) => this.classes.add(name));
      } else if (key === "rows") {
        this.rows = value;
      } else if (key.startsWith("data-")) {
        this.dataset[key.slice(5)] = String(value);
      } else {
        this.attrs[key] = String(value);
      }
    }
  }
  get classList() { const set = this.classes; return {add: (name) => set.add(name), remove: (name) => set.delete(name), contains: (name) => set.has(name)}; }
  get isConnected() { return Boolean(this.parentElement); }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  getAttribute(key) { return this.attrs[key] ?? null; }
  append(...kids) { for (const kid of kids) { if (kid instanceof El) { kid.parentElement = this; } this.children.push(kid); } }
  replaceChildren(...kids) { this.children = []; this.append(...kids); }
  after(node) { const list = this.parentElement.children; list.splice(list.indexOf(this) + 1, 0, node); node.parentElement = this.parentElement; }
  remove() { const list = this.parentElement.children; list.splice(list.indexOf(this), 1); this.parentElement = null; }
  addEventListener(kind, run) { (this.handlers[kind] = this.handlers[kind] || []).push(run); }
  dispatchEvent(event) { (this.handlers[event.type] || []).forEach((run) => run(event)); return true; }
  click() { this.dispatchEvent({type: "click"}); }
  focus() {}
  setSelectionRange() {}
}
const h = (tag, attrs, ...kids) => { const node = new El(tag, attrs); node.append(...kids.flat().filter((kid) => kid !== null && kid !== undefined && kid !== false)); return node; };
const live = new El("div");
const sandbox = {
  h, icon: (name) => name, El, Grow: require(process.argv[2]), Voice: {FIELDS: "input"}, mic: {field: null}, micGap: () => "", attachWire: () => null, answerRecall: () => null,
  document: {getElementById: () => live, body: {append: () => null}},
  window: {setTimeout: () => 0, addEventListener: () => null},
  Event: class { constructor(type) { this.type = type; } },
  KeyboardEvent: class { constructor(type, init) { Object.assign(this, {type}, init); } },
};
vm.runInNewContext(fs.readFileSync(process.argv[1], "utf8"), sandbox);
const label = "Other answer to d-1";
const field = h("input", {"aria-label": label, "data-expand": ""});
const sent = [];
field.form = {requestSubmit: () => sent.push(field.value)};
const frame = sandbox.micFrame(field, []);
const plain = sandbox.micFrame(h("input", {"aria-label": "Filter"}), []);
const toggle = frame.children.find((kid) => kid instanceof El && kid.classes.has("mic-expand"));
const key = (ctrlKey) => ({type: "keydown", key: "Enter", ctrlKey, metaKey: false, stopPropagation() {}, preventDefault() {}});
const look = () => ({label: toggle.getAttribute("aria-label"), held: toggle.getAttribute("aria-disabled"), title: toggle.title});
const out = {plain: plain.children.some((kid) => kid instanceof El && kid.classes.has("mic-expand")), line: look()};
field.value = "hello";
toggle.click();
const area = frame.children[1];
out.open = {tag: area.tagName, value: area.value, rows: area.rows, hidden: field.hidden, expanded: frame.classes.has("expanded"), ...look()};
area.value = "a\nb";
area.dispatchEvent({type: "input"});
toggle.click();
out.held = {value: field.value, still: frame.children.includes(area), ...look()};
area.dispatchEvent(key(false));
area.dispatchEvent(key(true));
out.sent = sent.slice();
area.value = Array.from({length: 15}, (_, index) => `line ${index}`).join("\n");
area.dispatchEvent({type: "input"});
out.rows = area.rows;
const rebuilt = h("input", {"aria-label": label, "data-expand": ""});
const again = sandbox.micFrame(rebuilt, []);
out.rebuilt = {tag: again.children[1].tagName, lines: rebuilt.value.split("\n").length};
area.value = "one line";
area.dispatchEvent({type: "input"});
toggle.click();
out.closed = {value: field.value, hidden: field.hidden, gone: !frame.children.includes(area), expanded: frame.classes.has("expanded"), ...look()};
console.log(JSON.stringify(out));
"""


class TestExpandFields(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(MIC), str(HUB / "templates" / "grow.js")], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-4000:])
        cls.data = json.loads(done.stdout)

    def test_only_a_field_with_data_expand_gets_the_toggle(self):
        self.assertFalse(self.data["plain"])
        self.assertEqual(self.data["line"]["label"], "Expand")

    def test_expanding_keeps_the_text_in_a_four_row_textarea_that_grows_to_twelve(self):
        self.assertEqual(self.data["open"], {"tag": "TEXTAREA", "value": "hello", "rows": 4, "hidden": True, "expanded": True, "label": "Collapse", "held": "false", "title": "Collapse: back to one line"})
        self.assertEqual(self.data["rows"], 12)

    def test_a_line_break_holds_the_field_open_and_the_field_reads_the_textarea(self):
        self.assertEqual(self.data["held"], {"value": "a\nb", "still": True, "label": "Collapse", "held": "true", "title": "Collapse: only without line breaks, remove them first"})

    def test_enter_adds_a_line_and_ctrl_enter_submits_the_form_with_the_line_breaks(self):
        self.assertEqual(self.data["sent"], ["a\nb"])

    def test_a_rebuilt_field_comes_back_expanded_with_the_kept_text(self):
        self.assertEqual(self.data["rebuilt"], {"tag": "TEXTAREA", "lines": 15})

    def test_collapsing_hands_the_text_back_to_the_one_line_field(self):
        self.assertEqual(self.data["closed"], {"value": "one line", "hidden": False, "gone": True, "expanded": False, "label": "Expand", "held": "false", "title": "Expand: write several lines; Enter adds a line, Ctrl+Enter sends"})


if __name__ == "__main__":
    unittest.main()
