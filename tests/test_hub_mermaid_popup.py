from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
POPUP = TEMPLATES / "mermaidpopup.js"
PROBE = r"""
const vm = require("vm");
const opened = [];
const element = (attrs) => ({
  dataset: {}, attrs: {...attrs}, listeners: {}, style: {}, kids: [],
  setAttribute(key, value) { this.attrs[key] = String(value); },
  getAttribute(key) { return Object.hasOwn(this.attrs, key) ? this.attrs[key] : null; },
  addEventListener(name, run) { (this.listeners[name] = this.listeners[name] || []).push(run); },
  fire(name, event = {}) {
    event.target = event.target || this;
    event.preventDefault = () => { event.prevented = true; };
    (this.listeners[name] || []).forEach((run) => run(event));
  },
});
const svgOf = (viewBox) => {
  const svg = element({viewBox});
  svg.cloneNode = () => { const copy = svgOf(viewBox); copy.cloned = true; return copy; };
  return svg;
};
const blockOf = (state, viewBox) => {
  const block = element({});
  block.dataset.state = state;
  const svg = svgOf(viewBox);
  block.querySelector = (selector) => (selector === "svg" ? svg : null);
  return block;
};
const sandbox = {
  h: (tag, attrs, ...kids) => ({tag, attrs: attrs || {}, kids: kids.flat(Infinity)}),
  openSheet: (title, body, wide) => opened.push({title, body, wide}),
  FullText: {tip: (node, text) => { node.tip = text; }},
};
vm.runInNewContext(`${process.argv[1]}; this.MermaidPopup = MermaidPopup;`, sandbox);
const out = {};
const drawn = blockOf("drawn", "0 0 400 200");
sandbox.MermaidPopup.arm(drawn);
sandbox.MermaidPopup.arm(drawn);
out.armed = {role: drawn.attrs.role, tab: drawn.attrs.tabindex, label: drawn.attrs["aria-label"], tip: drawn.tip, clicks: drawn.listeners.click.length, keys: drawn.listeners.keydown.length};
drawn.fire("click");
out.click = opened.length;
const first = opened[0];
const frame = first.body[0];
const copy = frame.kids[0];
out.sheet = {title: first.title, wide: first.wide, frame: frame.attrs.class, cloned: Boolean(copy.cloned), width: copy.style.width, maxWidth: copy.style.maxWidth, label: frame.attrs["aria-label"], tab: frame.attrs.tabindex};
const key = (name) => { const before = opened.length; const event = {key: name}; drawn.fire("keydown", event); return {opened: opened.length - before, prevented: Boolean(event.prevented)}; };
out.keys = {enter: key("Enter"), space: key(" "), other: key("a")};
const failed = blockOf("failed", "0 0 10 10");
sandbox.MermaidPopup.arm(failed);
const before = opened.length;
failed.fire("click");
out.failed = opened.length - before;
const bare = blockOf("drawn", null);
sandbox.MermaidPopup.arm(bare);
bare.fire("click");
out.bare = {width: opened[opened.length - 1].body[0].kids[0].style.width || ""};
console.log(JSON.stringify(out));
"""


class TestMermaidPopup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, POPUP.read_text(encoding="utf-8")], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-4000:])
        cls.data = json.loads(done.stdout)

    def test_a_drawn_diagram_becomes_a_labelled_button_armed_once(self):
        armed = self.data["armed"]
        self.assertEqual((armed["role"], armed["tab"]), ("button", "0"))
        self.assertIn("diagram", armed["label"].lower())
        self.assertTrue(armed["tip"])
        self.assertEqual((armed["clicks"], armed["keys"]), (1, 1))

    def test_a_click_opens_a_wide_sheet_holding_a_scrollable_copy_of_the_diagram(self):
        sheet = self.data["sheet"]
        self.assertEqual(self.data["click"], 1)
        self.assertEqual((sheet["title"], sheet["wide"]), ("Diagram", True))
        self.assertIn("md-zoom", sheet["frame"])
        self.assertTrue(sheet["cloned"])
        self.assertEqual(sheet["maxWidth"], "none")
        self.assertEqual(sheet["width"], "560px")
        self.assertEqual(sheet["tab"], "0")

    def test_enter_and_space_open_it_and_any_other_key_does_not(self):
        keys = self.data["keys"]
        self.assertEqual(keys["enter"], {"opened": 1, "prevented": True})
        self.assertEqual(keys["space"], {"opened": 1, "prevented": True})
        self.assertEqual(keys["other"], {"opened": 0, "prevented": False})

    def test_a_diagram_that_failed_or_has_no_size_never_breaks_the_popup(self):
        self.assertEqual(self.data["failed"], 0)
        self.assertEqual(self.data["bare"], {"width": ""})

    def test_the_page_loads_the_module_before_file_mode_and_arms_each_drawn_diagram(self):
        app = (TEMPLATES / "app.js.j2").read_text(encoding="utf-8")
        self.assertLess(app.index('{% include "mermaidpopup.js" %}'), app.index('{% include "page-filemode.js" %}'))
        text = (TEMPLATES / "page-filemode.js").read_text(encoding="utf-8")
        start = text.index("  function drawDiagram(")
        self.assertIn("MermaidPopup.arm(block)", text[start:text.index("\n  }\n", start)])

    def test_the_drawn_diagram_shows_a_zoom_cursor_and_the_popup_frame_scrolls(self):
        css = (TEMPLATES / "style-diff.css").read_text(encoding="utf-8")
        rules = dict((selector.strip(), body) for selector, body in re.findall(r"([^{}\n]+)\{([^{}]*)\}", css))
        self.assertIn("cursor: zoom-in", rules['.md-view .md-mermaid[data-state="drawn"]'])
        self.assertIn("overflow: auto", rules[".md-zoom"])
        self.assertIn("max-width: none", rules[".md-zoom svg"])


if __name__ == "__main__":
    unittest.main()
