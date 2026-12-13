from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path

from hub_support import HUB

TEMPLATES = HUB / "templates"
RULE = r"""
const G = require(`${process.argv[1]}/grow.js`);
console.log(JSON.stringify({
  rows: [0, 1, 8, 20].map((count) => G.rows(count, G.LINE)),
  lines: [G.lines(0, 21, ""), G.lines(21, 21, "a"), G.lines(63, 21, "abc"), G.lines(0, Number.NaN, "a\nb\nc"), G.lines(10, 21, "a")],
  open: G.rows(15, [4, 12]),
}));
"""
PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const dir = process.argv[1];
const [LINE, PAD, COLS] = [21, 6, 50];
const frames = [];
class El {
  constructor(tag, attrs) {
    Object.assign(this, {tagName: tag.toUpperCase(), attrs: {}, dataset: {}, children: [], handlers: {}, classes: new Set(), hidden: false, value: "", parentElement: null, selectionStart: 0, selectionEnd: 0, maxLength: -1, placeholder: "", rows: 0, form: null, title: "", id: "", style: {height: ""}, scrollTop: 0});
    for (const [key, value] of Object.entries(attrs || {})) {
      if (value === null || value === undefined || value === false) {
        continue;
      }
      if (key === "on") {
        Object.entries(value).forEach(([name, run]) => this.addEventListener(name, run));
      } else if (key === "class") {
        value.split(" ").forEach((name) => this.classes.add(name));
      } else if (key === "rows") {
        this.rows = Number(value);
      } else if (key.startsWith("data-")) {
        this.dataset[key.slice(5)] = String(value);
      } else {
        this.attrs[key] = String(value);
      }
    }
  }
  get scrollHeight() {
    const lines = this.value.split("\n").reduce((sum, line) => sum + Math.max(1, Math.ceil(line.length / COLS)), 0);
    const content = lines * LINE + 2 * PAD;
    return this.style.height === "0" ? content : Math.max(content, this.rows * LINE + 2 * PAD);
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
  focus() { sandbox.document.activeElement = this; this.dispatchEvent({type: "focus"}); }
  setSelectionRange(start, end) { Object.assign(this, {selectionStart: start, selectionEnd: end}); }
  all() { return this.children.filter((kid) => kid instanceof El).flatMap((kid) => [kid, ...kid.all()]); }
  contains(node) { return node === this || this.all().includes(node); }
  querySelectorAll(selector) {
    const kinds = selector.split(",").map((part) => part.trim());
    return this.all().filter((node) => kinds.some((kind) => (kind === "input" && node.tagName === "INPUT") || (kind === "textarea[data-grow]" && node.tagName === "TEXTAREA" && "grow" in node.dataset)));
  }
}
const h = (tag, attrs, ...kids) => { const node = new El(tag, attrs); node.append(...kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false)); return node; };
const live = new El("div");
const sandbox = {
  h, El, icon: (name) => name, named: (label, hint) => ({title: hint || label, "aria-label": label}), revealed: (text) => text, revealedLines: (text) => text,
  PICKED: "\n", OTHER_LIMIT: 1000, mentionWire: (field) => field.value, mentionPicksOf: () => [], mentionKeep: () => null,
  Grow: require(`${dir}/grow.js`), Voice: {FIELDS: "input, textarea"}, mic: {field: null}, micGap: () => "", attachWire: () => null, answerRecall: () => null,
  document: {activeElement: null, getElementById: () => live, body: {append: () => null}},
  window: {setTimeout: () => 0, addEventListener: () => null, requestAnimationFrame: (run) => frames.push(run), getComputedStyle: () => ({paddingTop: `${PAD}px`, paddingBottom: `${PAD}px`, lineHeight: `${LINE}px`})},
  Event: class { constructor(type) { this.type = type; } },
  KeyboardEvent: class { constructor(type, init) { Object.assign(this, {type}, init); } },
  frames, out: {},
};
const probe = `
const flush = () => { while (frames.length) { frames.shift()(); } };
const picks = [];
const ask = (id) => ({id, options: [{label: "Keep", description: ""}, {label: "Drop", description: ""}], recommended: "", multi: false});
const how = {pick: (label, typed) => picks.push([label, typed]), toggled: new Set(), toggle: null, chosen: "", locked: false, hint: "signed", group: "", other: "Other: type your own answer"};
const build = (id) => {
  const dialog = choiceDialog(ask(id), how);
  const form = dialog.children.find((kid) => kid instanceof El && kid.classes.has("other"));
  const field = form.children[0];
  field.form = {requestSubmit: () => form.dispatchEvent({type: "submit", preventDefault() {}})};
  const frame = micFrame(field, []);
  flush();
  return {dialog, field, frame};
};
const type = (field, text) => { field.value = text; field.dispatchEvent({type: "input"}); };
const enter = (field, ctrlKey) => {
  const seen = {stopped: false, prevented: false};
  field.dispatchEvent({type: "keydown", key: "Enter", ctrlKey, metaKey: false, stopPropagation() { seen.stopped = true; }, preventDefault() { seen.prevented = true; }});
  return seen;
};
const twenty = Array.from({length: 20}, (_, index) => "line " + index).join("\\n");
const run = (name, body) => {
  try {
    out[name] = body();
  } catch (error) {
    out[name] = {error: String((error && error.message) || error)};
  }
};
run("field", () => {
  const {field, frame} = build("d-field");
  const empty = field.rows;
  type(field, "x".repeat(300));
  const long = field.rows;
  type(field, twenty);
  return {tag: field.tagName, line: frame.classes.has("mic-line"), empty, long, capped: field.rows};
});
run("keys", () => {
  const {field} = build("d-keys");
  type(field, "first");
  const plain = enter(field, false);
  const sent = enter(field, true);
  return {plain, sent, picks: picks.splice(0)};
});
run("toggle", () => {
  const {field, frame} = build("d-toggle");
  const toggle = frame.children.find((kid) => kid instanceof El && kid.classes.has("mic-expand"));
  type(field, "a\\nb");
  toggle.click();
  const open = {rows: field.rows, grow: field.dataset.grow, label: toggle.getAttribute("aria-label"), held: toggle.getAttribute("aria-disabled"), fields: frame.children.filter((kid) => kid instanceof El && kid.tagName === "TEXTAREA").length, focused: document.activeElement === field};
  const again = build("d-toggle").field;
  const rebuilt = {grow: again.dataset.grow, rows: again.rows, value: again.value};
  toggle.click();
  return {open, rebuilt, closed: {rows: field.rows, grow: field.dataset.grow, label: toggle.getAttribute("aria-label")}};
});
run("redraw", () => {
  const root = h("div", {});
  const first = build("d-redraw");
  root.replaceChildren(first.dialog);
  first.field.focus();
  type(first.field, "rebase first\\nthen merge");
  first.field.setSelectionRange(6, 6);
  keepTyping(root, () => root.replaceChildren(build("d-redraw").dialog));
  const again = root.all().find((node) => node.getAttribute("aria-label") === "Other answer to d-redraw");
  return {fresh: again !== first.field, tag: again.tagName, focused: document.activeElement === again, caret: [again.selectionStart, again.selectionEnd], value: again.value};
});
run("plain", () => {
  const field = h("input", {"aria-label": "Filter"});
  field.value = twenty;
  const frame = micFrame(field, []);
  flush();
  field.dispatchEvent({type: "input"});
  return {rows: field.rows, keys: (field.handlers.keydown || []).length, toggle: frame.children.some((kid) => kid instanceof El && kid.classes.has("mic-expand"))};
});
`;
vm.createContext(sandbox);
vm.runInContext([fs.readFileSync(`${dir}/page-dialog.js`, "utf8"), fs.readFileSync(`${dir}/page-mic.js`, "utf8"), probe].join("\n"), sandbox);
console.log(JSON.stringify(sandbox.out));
"""


def probed(script: str, templates: Path) -> dict:
    """Args:
        script: the node script to run, RULE or PROBE.
        templates: the directory holding grow.js, page-dialog.js and page-mic.js.

    Returns:
        What the script printed.
    """
    done = subprocess.run(["node", "-e", script, str(templates)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestGrowRule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed(RULE, TEMPLATES)

    def test_an_answer_takes_one_row_per_line_from_one_up_to_eight(self):
        self.assertEqual(self.data["rows"], [1, 1, 8, 8])

    def test_the_lines_count_wrapped_lines_and_none_without_text(self):
        self.assertEqual(self.data["lines"], [0, 1, 3, 3, 1])

    def test_an_opened_field_keeps_its_own_bounds(self):
        self.assertEqual(self.data["open"], 12)


class TestGrowFields(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed(PROBE, TEMPLATES)

    def test_the_other_field_starts_one_line_high_shows_a_long_answer_wrapped_in_full_and_stops_at_eight(self):
        self.assertEqual(self.data["field"], {"tag": "TEXTAREA", "line": True, "empty": 1, "long": 6, "capped": 8})

    def test_enter_adds_a_line_and_ctrl_enter_sends_the_answer_like_the_send_button(self):
        self.assertEqual(self.data["keys"], {"plain": {"stopped": True, "prevented": False}, "sent": {"stopped": True, "prevented": True}, "picks": [["first", True]]})

    def test_the_expand_toggle_opens_the_same_field_to_four_rows_and_back_with_its_line_breaks(self):
        toggle = self.data["toggle"]
        self.assertEqual(toggle["open"], {"rows": 4, "grow": "area", "label": "Collapse", "held": "false", "fields": 1, "focused": True})
        self.assertEqual(toggle["rebuilt"], {"grow": "area", "rows": 4, "value": "a\nb"})
        self.assertEqual(toggle["closed"], {"rows": 2, "grow": "", "label": "Expand"})

    def test_a_redraw_keeps_the_typed_answer_its_focus_and_caret(self):
        self.assertEqual(self.data["redraw"], {"fresh": True, "tag": "TEXTAREA", "focused": True, "caret": [6, 6], "value": "rebase first\nthen merge"})

    def test_negative_control_a_one_line_input_without_data_grow_keeps_one_line_for_twenty_lines(self):
        self.assertEqual(self.data["plain"], {"rows": 0, "keys": 0, "toggle": False})


if __name__ == "__main__":
    unittest.main()
