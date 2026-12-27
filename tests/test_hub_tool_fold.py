from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
NAMES = ("toolFolds", "toolFoldOf", "unfoldTools", "foldTools")
DROP = "    if (!folded) {\n      vanish(menu);\n    }\n"
ROW = ["match", "search", "actions", "count", "filter", "tokens"]
MENU = "menu tool-more"
PROBE = r"""
const vm = require("vm");
const PageBar = require(process.argv[2]);
class Mark {
  constructor() {
    this.parentElement = null;
  }
  detach() {
    if (this.parentElement) {
      this.parentElement.nodes.splice(this.parentElement.nodes.indexOf(this), 1);
      this.parentElement = null;
    }
  }
  remove() {
    this.detach();
  }
  after(node) {
    node.detach();
    const parent = this.parentElement;
    parent.nodes.splice(parent.nodes.indexOf(this) + 1, 0, node);
    node.parentElement = parent;
  }
  replaceWith(node) {
    node.detach();
    const parent = this.parentElement;
    parent.nodes.splice(parent.nodes.indexOf(this), 1, node);
    node.parentElement = parent;
    this.parentElement = null;
  }
}
const WIDTHS = {details: 30};
class El extends Mark {
  constructor(tag, attrs) {
    super();
    Object.assign(this, {tag, cls: attrs.class || "", hidden: Boolean(attrs.hidden), width: attrs.width ?? WIDTHS[tag] ?? 0, basis: attrs.basis || "auto", nodes: [], textContent: "", open: false});
  }
  get children() {
    return this.nodes.filter((node) => node instanceof El);
  }
  get isConnected() {
    let node = this;
    while (node.parentElement) {
      node = node.parentElement;
    }
    return node === page;
  }
  append(...nodes) {
    nodes.forEach((node) => {
      node.detach();
      this.nodes.push(node);
      node.parentElement = this;
    });
  }
  prepend(node) {
    node.detach();
    this.nodes.unshift(node);
    node.parentElement = this;
  }
  getClientRects() {
    return this.isConnected && !this.hidden ? [{}] : [];
  }
  querySelector(selector) {
    return selector === "details[open]" ? this.children.find((node) => node.tag === "details" && node.open) || null : null;
  }
}
const h = (tag, attrs, ...children) => {
  const el = new El(tag, attrs || {});
  el.append(...children.filter((child) => child instanceof Mark));
  return el;
};
const page = new El("div", {class: "page-tools"});
const bar = new El("div", {class: "box-head"});
page.append(bar);
bar.append(...["match", "search", "actions", "count", "filter"].map((name) => new El("span", {class: name, width: 40})), new El("span", {class: "tokens", width: 400, basis: "100%"}));
const left = [];
const sandbox = {
  document: {querySelector: (selector) => (selector === "#page-tools > .box-head" ? bar : null), createComment: () => new Mark()},
  getComputedStyle: (node) => ({flexBasis: node.basis}),
  h, icon: () => "icon", placeMenuBox: () => null, PageBar, stripNarrow: {matches: false},
  toolsSpill: (row, nodes) => nodes.filter((node) => node.parentElement === row && node.getClientRects().length).reduce((sum, node) => sum + node.width, 0) > row.width,
  vanish: (el) => {
    if (el.isConnected) {
      left.push(el.cls);
    }
    el.remove();
  },
};
vm.runInNewContext(process.argv[1], sandbox);
const find = (node, cls) => (node.cls === cls ? node : node.children.map((child) => find(child, cls)).find(Boolean) || null);
const fit = (width, narrow) => {
  bar.width = width;
  sandbox.stripNarrow.matches = narrow;
  sandbox.foldTools(sandbox.unfoldTools());
  const menu = find(bar, "menu tool-more");
  return {row: bar.children.map((node) => node.cls), shown: menu ? !menu.hidden : null, folded: menu ? find(menu, "menu-box tool-more-box").children.map((node) => node.cls) : [],
    count: menu ? find(menu, "tool-more-count").textContent : null, left: left.splice(0)};
};
console.log(JSON.stringify({roomy: fit(400, false), tight: fit(150, false), wide: fit(400, false), again: fit(150, false), narrow: fit(150, true)}));
"""


def extracted(source: str) -> str:
    """Args:
        source: the text of page-frame.js.

    Returns:
        The declarations of NAMES, a const as a var so the probe's context holds it.
    """
    parts = []
    for name in NAMES:
        found = re.search(rf"^  const {name} = [^\n]*;$", source, re.MULTILINE) or re.search(rf"^  function {name}\(.*?^  }}$", source, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} not found in page-frame.js")
        parts.append(found.group(0).replace(f"const {name} = ", f"var {name} = "))
    return "\n".join(parts)


def probed(source: str) -> dict:
    """Args:
        source: the text of page-frame.js, as it is or changed for a negative control.

    Returns:
        Per fit of a five-tool row (400 px with room, 150 px tight, 400 px again, 150 px again, 150 px under the 640 px
        band) the row's children, whether the "+N" menu shows, the tools folded into it, its count and the elements that
        left through vanish().
    """
    done = subprocess.run(["node", "-e", PROBE, extracted(source), str(TEMPLATES / "pagebar.js")], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestToolFold(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (TEMPLATES / "page-frame.js").read_text(encoding="utf-8")
        cls.found = probed(cls.source)

    def test_a_row_with_room_holds_no_more_menu_and_ends_with_its_last_tool(self):
        self.assertEqual(self.found["roomy"], {"row": ROW, "shown": None, "folded": [], "count": None, "left": []})

    def test_a_tight_row_folds_its_last_tools_into_a_shown_menu_in_the_place_of_the_last_tool(self):
        self.assertEqual(self.found["tight"], {"row": ["match", "search", "actions", MENU, "tokens"], "shown": True, "folded": ["count", "filter"], "count": "+2", "left": []})

    def test_the_menu_leaves_through_vanish_once_the_row_has_room_and_returns_when_it_tightens(self):
        self.assertEqual(self.found["wide"], {"row": ROW, "shown": None, "folded": [], "count": None, "left": [MENU]})
        self.assertEqual(self.found["again"], self.found["tight"])

    def test_at_640_px_or_less_nothing_folds_and_the_menu_leaves(self):
        self.assertEqual(self.found["narrow"], {"row": ROW, "shown": None, "folded": [], "count": None, "left": [MENU]})

    def test_negative_control_a_menu_kept_after_the_last_unfold_is_caught(self):
        self.assertIn(DROP, self.source)
        broken = probed(self.source.replace(DROP, "", 1))["wide"]
        self.assertEqual((broken["row"], broken["shown"], broken["left"]), ([*ROW[:5], MENU, "tokens"], False, []))


if __name__ == "__main__":
    unittest.main()
