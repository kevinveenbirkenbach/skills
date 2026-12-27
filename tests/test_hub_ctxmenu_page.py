from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
SOURCES = ["page-context.js", "page-ctxlist.js", "page-ctxradial.js"]
PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const dir = process.argv[1];
const names = JSON.parse(process.argv[2]);
const document = {body: null, activeElement: null};
class El {
  constructor(tag, attrs) {
    Object.assign(this, {tagName: tag.toUpperCase(), attrs: {}, children: [], parentElement: null, on: {}, style: {}, vars: {}, hidden: false, rect: {left: 100, top: 100, right: 300, bottom: 140, width: 200, height: 40}});
    Object.entries(attrs || {}).forEach(([name, value]) => this.setAttribute(name, value));
  }
  setAttribute(name, value) { if (name === "hidden") { this.hidden = true; } else { this.attrs[name] = String(value); } }
  getAttribute(name) { return Object.hasOwn(this.attrs, name) ? this.attrs[name] : null; }
  hasAttribute(name) { return Object.hasOwn(this.attrs, name); }
  get dataset() { return Object.fromEntries(Object.entries(this.attrs).filter(([name]) => name.startsWith("data-")).map(([name, value]) => [name.slice(5), value])); }
  get classList() {
    const list = () => (this.attrs.class || "").split(" ").filter(Boolean);
    return {contains: (name) => list().includes(name), add: (name) => { this.attrs.class = [...new Set([...list(), name])].join(" "); }, remove: (name) => { this.attrs.class = list().filter((one) => one !== name).join(" "); }};
  }
  append(...kids) { kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false).forEach((kid) => { if (kid instanceof El) { kid.parentElement = this; } this.children.push(kid); }); }
  replaceChildren(...kids) { this.children = []; this.append(...kids); }
  matches(selector) {
    return selector.split(",").map((part) => part.trim()).some((part) => {
      const valued = /^\[([\w-]+)="([^"]*)"\]$/.exec(part);
      if (valued) { return this.attrs[valued[1]] === valued[2]; }
      if (part === "[hidden]") { return this.hidden; }
      const found = /^([\w-]*)(?:\[([\w-]+)\])?$/.exec(part);
      return Boolean(found) && (!found[1] || this.tagName === found[1].toUpperCase()) && (!found[2] || this.hasAttribute(found[2]));
    });
  }
  closest(selector) { return this.matches(selector) ? this : this.parentElement && this.parentElement.closest(selector); }
  querySelectorAll(selector) { return this.children.filter((kid) => kid instanceof El).flatMap((kid) => [...(kid.matches(selector) ? [kid] : []), ...kid.querySelectorAll(selector)]); }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
  contains(node) { return Boolean(node) && (node === this || this.contains(node.parentElement)); }
  get isConnected() { return true; }
  getBoundingClientRect() { return this.rect; }
  focus() { document.activeElement = this; }
  blur() { document.activeElement = null; }
  click() { (this.on.click || []).forEach((handler) => handler({})); }
  addEventListener(name, handler) { (this.on[name] = this.on[name] || []).push(handler); }
  get text() { return this.children.map((kid) => (kid instanceof El ? kid.text : String(kid))).join(""); }
}
document.body = new El("body", {});
const h = (tag, attrs, ...children) => {
  const node = new El(tag, {});
  Object.entries(attrs || {}).forEach(([name, value]) => {
    if (name === "on") { Object.entries(value).forEach(([event, handler]) => node.addEventListener(event, handler)); } else if (value !== null && value !== undefined && value !== false) { node.setAttribute(name, value === true ? "" : value); }
  });
  node.append(...children);
  return node;
};
const calls = [];
const timers = [];
const storage = {};
const context = vm.createContext({
  console, JSON, Math, Object, Array, String, Number, Boolean, Set, Map, Element: El, document,
  Nav: require(`${dir}/nav.js`), Shortcuts: require(`${dir}/shortcuts.js`), Panels: require(`${dir}/panels.js`), Prune: require(`${dir}/prune.js`), ContextMenu: require(`${dir}/ctxmenu.js`),
  window: {innerWidth: 1366, innerHeight: 768, setTimeout: (run, ms) => timers.push({run, ms, live: true}), clearTimeout: (id) => { if (timers[id - 1]) { timers[id - 1].live = false; } }},
  h, icon: (name) => new El("svg", {"data-icon": name}), revealed: (text) => text, tinted: (node, name, value) => { node.vars[name] = value; }, vanish: () => null,
  stored: (key, fallback) => (Object.hasOwn(storage, key) ? JSON.parse(storage[key]) : fallback), keep: (key, value) => { storage[key] = JSON.stringify(value); return true; },
  HUMAN: "Operator", state: {tasks: [{task: "work/x"}], inbox: [], graph: {nodes: []}}, ui: {screen: "tasks"}, tree: {model: null}, diffView: {}, matchView: {press: null},
  taskSheet: (id) => calls.push(`open ${id}`), toast: () => null, homePins: () => [], ringedFace: () => null, undoWords: () => "",
  paletteItems: () => [
    {label: "Pause", hint: "hold the task", scope: "task", id: "work/x", run: () => calls.push("pause")},
    {label: "View: Home", hint: "#home", scope: "general", group: "navigate", run: () => calls.push("home")},
    {label: "Drain", hint: "Day/Night", scope: "general", group: "danger", run: () => calls.push("drain")},
  ],
});
vm.runInContext(names.map((name) => fs.readFileSync(`${dir}/${name}`, "utf8")).join("\n"), context);
vm.runInContext("closeMenus = (keep) => ctxDismiss(keep);", context);
const run = (code) => vm.runInContext(code, context);
const ctxMenu = run("ctxMenu");
const labelOf = (row) => {
  const span = row ? row.querySelectorAll("span").find((one) => one.attrs.class === "ctx-label") : null;
  return span ? span.text : null;
};
const rows = () => (ctxMenu.node ? run("ctxMenu.node.querySelectorAll(CTX_ITEMS)") : []);
const groups = () => ctxMenu.node.children.filter((kid) => kid instanceof El && kid.classList.contains("ctx-group")).map((group) => [group.attrs["data-group"], group.attrs["aria-label"], group.classList.contains("ctx-danger"), group.querySelectorAll("button").map(labelOf)]);
const key = (word) => run("ctxKeys")({currentTarget: ctxMenu.node, key: word, ctrlKey: false, metaKey: false, altKey: false, preventDefault: () => null, stopPropagation: () => null});
const target = new El("li", {"data-task": "work/x"});
const inner = new El("code", {});
target.append(inner);
const out = {};
run("ctxContextMenu")({target: inner, clientX: 10, clientY: 20, shiftKey: false, defaultPrevented: false, preventDefault: () => null});
out.list = groups();
out.lastIsDanger = out.list.at(-1)[2];
out.icons = rows().map((row) => Boolean(row.querySelector("svg")));
out.scopes = rows().map((row) => [labelOf(row), row.attrs["data-scope"]]);
out.focused = labelOf(document.activeElement);
["p", "a", "u"].forEach(key);
out.filtered = groups();
out.filterLine = ctxMenu.node.children[0].text;
["Backspace", "Backspace", "Backspace"].forEach(key);
out.cleared = groups().map(([id]) => id);
rows().find((row) => labelOf(row) === "Pause").click();
out.ranPause = [calls.slice(), ctxMenu.node];
run("ctxContextMenu")({target: inner, clientX: 10, clientY: 20, shiftKey: false, defaultPrevented: false, preventDefault: () => null});
out.again = groups()[0];
out.againFocus = [labelOf(document.activeElement), document.activeElement.hasAttribute("data-recent"), document.activeElement.attrs["data-scope"] || null];
const listed = [...new Set(rows().map(labelOf))];
run("ctxClose(false)");
run("ctxTouchDown")({pointerType: "mouse", target: inner, clientX: 50, clientY: 60});
out.mouseTimers = timers.length;
run("ctxTouchDown")({pointerType: "touch", target: inner, clientX: 50, clientY: 60});
run("ctxTouchMove")({clientX: 80, clientY: 60});
out.movedAway = timers.map((timer) => timer.live);
run("ctxTouchDown")({pointerType: "touch", target: inner, clientX: 50, clientY: 60});
out.delay = timers.at(-1).ms;
out.beforeFire = Boolean(ctxMenu.node);
timers.at(-1).run();
out.radial = {form: ctxMenu.form, ring: ctxMenu.node.classList.contains("ctx-radial"), labels: rows().map(labelOf), listed, turns: rows().map((row) => row.vars["--ctx-turn"])};
run("ctxClose(false)");
const pad = (pressed, axes) => run("ctxPad")({buttons: Array.from({length: 16}, (_, index) => ({pressed: pressed.includes(index)})), axes: axes || [0, 0]});
document.activeElement = target;
pad([10]);
out.padOpen = {form: ctxMenu.form, labels: rows().map(labelOf)};
pad([10]);
out.heldStaysOpen = Boolean(ctxMenu.node);
pad([], [1, 0]);
out.stickRight = labelOf(document.activeElement);
pad([0], [1, 0]);
out.padRan = [calls.at(-1), ctxMenu.node];
pad([]);
pad([10]);
pad([]);
pad([1]);
out.padBack = ctxMenu.node;
run("ctxShow")([{scope: "element", title: "x", items: [{label: "Move to", hint: "", items: [{label: "Lane A", hint: "", run: () => calls.push("lane a")}]}]}], {x: 0, y: 0}, "task");
const parent = rows()[0];
const sub = ctxMenu.node.querySelector("[hidden]");
out.sub = {head: labelOf(parent), popup: parent.attrs["aria-haspopup"], shut: Boolean(sub) && sub.hidden};
parent.click();
out.sub.open = [sub.hidden, parent.attrs["aria-expanded"], Boolean(ctxMenu.node)];
try {
  run("ctxShow")([{scope: "element", title: "x", items: [{label: "Move to", hint: "", items: [{label: "Lane", hint: "", items: [{label: "Deep", hint: ""}]}]}]}], {x: 0, y: 0}, "task");
  out.deep = null;
} catch (error) {
  out.deep = error.message;
}
console.log(JSON.stringify(out));
"""


def probe() -> dict:
    done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES), json.dumps(SOURCES)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr.strip()[:1500])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestGroupedContextMenuPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probe()

    def test_a_right_click_renders_the_group_headings_in_order_with_the_dangerous_group_last_and_red(self):
        self.assertEqual(self.data["list"], [
            ["object", "Actions", False, ["Pause"]],
            ["navigate", "Go to", False, ["Open task", "View: Home"]],
            ["share", "Share and copy", False, ["Copy task id"]],
            ["danger", "Dangerous", True, ["Drain"]],
        ])
        self.assertTrue(self.data["lastIsDanger"])
        self.assertEqual(self.data["focused"], "Pause")

    def test_every_row_has_an_icon_and_keeps_its_section_scope(self):
        self.assertTrue(all(self.data["icons"]), self.data["icons"])
        self.assertEqual(dict(self.data["scopes"])["Pause"], "element")
        self.assertEqual(dict(self.data["scopes"])["View: Home"], "general")

    def test_typing_pau_leaves_only_the_matching_rows_and_backspace_brings_them_back(self):
        self.assertEqual(self.data["filtered"], [["object", "Actions", False, ["Pause"]]])
        self.assertEqual(self.data["filterLine"], "pau")
        self.assertEqual(self.data["cleared"], ["object", "navigate", "share", "danger"])

    def test_after_pause_on_a_task_the_next_task_menu_lists_it_in_the_recent_group(self):
        self.assertEqual(self.data["ranPause"], [["pause"], None])
        self.assertEqual(self.data["again"], ["recent", "Recent", False, ["Pause"]])
        self.assertEqual(self.data["againFocus"], ["Pause", True, None])

    def test_a_500_ms_touch_press_opens_the_radial_form_with_the_same_actions(self):
        self.assertEqual(self.data["mouseTimers"], 0)
        self.assertEqual(self.data["movedAway"], [False])
        self.assertEqual((self.data["delay"], self.data["beforeFire"]), (500, False))
        radial = self.data["radial"]
        self.assertEqual((radial["form"], radial["ring"]), ("radial", True))
        self.assertEqual(radial["labels"], radial["listed"])
        self.assertEqual(radial["turns"], ["0turn", "0.2turn", "0.4turn", "0.6turn", "0.8turn"])

    def test_l3_on_a_stubbed_pad_opens_the_ring_the_stick_picks_and_a_runs_or_b_closes(self):
        self.assertEqual(self.data["padOpen"], {"form": "radial", "labels": self.data["radial"]["labels"]})
        self.assertTrue(self.data["heldStaysOpen"])
        self.assertEqual(len(self.data["radial"]["labels"]), 5)
        self.assertEqual(self.data["stickRight"], "Open task")
        self.assertEqual(self.data["padRan"], ["open work/x", None])
        self.assertIsNone(self.data["padBack"])

    def test_a_submenu_row_folds_open_in_place_and_a_deeper_one_is_refused(self):
        self.assertEqual(self.data["sub"]["head"], "Move to")
        self.assertEqual((self.data["sub"]["popup"], self.data["sub"]["shut"]), ("true", True))
        self.assertEqual(self.data["sub"]["open"], [False, "true", True])
        self.assertIn("a submenu inside a submenu is refused", self.data["deep"])


if __name__ == "__main__":
    unittest.main()
