from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_case import HubCase
from hub_support import HUB
from kvb_orchestrator.viewstore import value_at

TEMPLATES = HUB / "templates"
CARDS = "area:stream/queue_3e_Queue_20_cards"
BOARD = ("tasks/board", "Tasks: board", "Board lanes")
LANES = "area:tasks/board_3e_Board_20_lanes"
LANES_TITLE = "Tasks: board › Board lanes"
ROUND_TRIP = r"""
const fs = require("fs");
const vm = require("vm");
const [dir, base, panelId, panelTitle, areaName] = process.argv.slice(1);
const code = `${fs.readFileSync(`${dir}/view-store.js`, "utf8")}\n${fs.readFileSync(`${dir}/panels.js`, "utf8")}\nstore = ViewStore;\npanels = Panels;`;
const homePath = vm.runInNewContext(`${/^ *const HOME_PATH = .*;$/m.exec(fs.readFileSync(`${dir}/page-home.js`, "utf8"))[0]}\nHOME_PATH`);
const node = (attrs, parent) => ({
  attrs, parentElement: parent,
  hasAttribute: (name) => Object.hasOwn(attrs, name),
  getAttribute: (name) => (Object.hasOwn(attrs, name) ? attrs[name] : null),
  closest(selector) {
    return this.hasAttribute(selector.slice(1, -1)) ? this : this.parentElement && this.parentElement.closest(selector);
  },
});
const tab = async () => {
  const doc = await (await fetch(`${base}/api/view`)).json();
  const context = {
    setTimeout, clearTimeout, document: {getElementById: () => ({textContent: JSON.stringify(doc)})},
    fetch: (url, options) => fetch(`${base}${url}`, {...options, headers: {...options.headers, Origin: base}}),
  };
  vm.runInNewContext(code, context);
  context.panels.panel(panelId, panelTitle, `#${panelId}`, () => null);
  return {pins: context.panels.store(context.store, homePath), panels: context.panels};
};
(async () => {
  const writer = await tab();
  const section = node({"data-panel": panelId}, null);
  const area = writer.panels.targetOf(node({"data-area": areaName}, node({}, section)));
  const view = {chart: "hardware", tokens: "interval", shown: null};
  const targets = [writer.panels.targetOf(section), {kind: "metric", id: "hardware/all", view}, area];
  const saved = [];
  for (const target of targets) {
    saved.push(await writer.pins.change((pins) => writer.panels.add(pins, target.kind, target.id, target.view).pins));
  }
  const reader = await tab();
  const found = reader.panels.lookup(area.kind, area.id);
  console.log(JSON.stringify({
    path: homePath, saved, keys: targets.map(writer.panels.keyOf), written: writer.pins.read(), read: reader.pins.read(), title: found ? found.title : null, error: writer.pins.error(),
  }));
})().catch((error) => {
  console.error(error && error.stack || error);
  process.exit(1);
});
"""
PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const dir = process.argv[1];
const Panels = require(`${dir}/panels.js`);
const Nav = require(`${dir}/nav.js`);
const Prune = require(`${dir}/prune.js`);
class El {
  constructor(tag, attrs, parent, rect, text) {
    Object.assign(this, {tagName: tag.toUpperCase(), attrs: {...attrs}, parentElement: parent || null, children: [], rect: rect || null, text: text || ""});
    if (parent) {
      parent.children.push(this);
    }
  }
  getAttribute(name) { return Object.hasOwn(this.attrs, name) ? this.attrs[name] : null; }
  hasAttribute(name) { return Object.hasOwn(this.attrs, name); }
  matches(selector) {
    return selector.split(",").map((part) => /^([\w-]*)(?:\[([\w-]+)\])?$/.exec(part.trim())).some((found) => Boolean(found) && (!found[1] || this.tagName === found[1].toUpperCase()) && (!found[2] || this.hasAttribute(found[2])));
  }
  closest(selector) { return this.matches(selector) ? this : this.parentElement && this.parentElement.closest(selector); }
  querySelectorAll(selector) { return this.children.flatMap((child) => [...(child.matches(selector) ? [child] : []), ...child.querySelectorAll(selector)]); }
  get isConnected() { return true; }
  get dataset() { return Object.fromEntries(Object.entries(this.attrs).filter(([name]) => name.startsWith("data-")).map(([name, value]) => [name.slice(5), value])); }
  get textContent() { return [this.text, ...this.children.map((child) => child.textContent)].filter(Boolean).join(" "); }
  getBoundingClientRect() { return this.rect; }
}
const build = (parent) => {
  const section = new El("section", {"data-panel": "stream/queue"}, parent, {left: 0, top: 0, width: 900, height: 600});
  new El("h2", {}, section, null, "Queue heading");
  const strip = new El("div", {"data-area": "Queue strip"}, section, {left: 10, top: 40, width: 880, height: 200});
  new El("p", {}, strip, null, "strip legend");
  const cards = new El("ol", {"data-area": "Queue cards"}, strip, {left: 20, top: 80, width: 400, height: 120});
  const card = new El("li", {"data-item": "task:work/x", "data-task": "work/x"}, cards, {left: 24, top: 84, width: 200, height: 40}, "card work/x");
  new El("div", {"data-area": "Schedules"}, section, {left: 10, top: 300, width: 880, height: 200}, "sibling schedules");
  return {section, strip, cards, card};
};
Panels.panel("stream/queue", "Tasks: queue", "#tasks/queue", () => build(null).section);
Panels.item("task", (id) => `Task ${id}`, "#tasks/list", () => null);
const body = {kids: [], append: (node) => body.kids.push(node)};
const calls = {pins: [], toasts: []};
const pins = {now: []};
const h = (tag, attrs, ...children) => {
  const node = {tag, attrs, children: children.flat(Infinity), style: {}};
  node.remove = () => body.kids.includes(node) && body.kids.splice(body.kids.indexOf(node), 1);
  return node;
};
const context = vm.createContext({
  Panels, Nav, Prune, El, JSON, Object, Array, String, Math, Number, Boolean, Set, Map,
  HUMAN: "Operator", state: {tasks: [], inbox: [], graph: {nodes: []}}, ui: {screen: "stream"}, tree: {model: null},
  document: {body, activeElement: null}, window: {innerWidth: 1366, innerHeight: 768}, navigator: {},
  h, revealed: (text) => text, icon: (name) => ({tag: "svg", attrs: {"data-icon": name}, children: []}), face: () => null,
  paletteItems: () => [], homePins: () => pins.now, homePress: (kind, id, title) => calls.pins.push([`${kind}:${id}`, title]),
  toast: (...args) => calls.toasts.push(args), HOME_OPENERS: {}, undoWords: () => "", sweepTask: () => null, keepStale: () => null, taskSheet: () => null,
});
vm.runInContext(fs.readFileSync(`${dir}/page-context.js`, "utf8"), context);
const page = build(new El("main", {}));
const sectionsOf = (target) => vm.runInContext("ctxSections", context)(target);
const element = sectionsOf(new El("span", {}, page.card))[0];
const areaItems = element.items.filter((item) => item.area);
const out = {title: element.title, labels: element.items.map((item) => item.label), areas: areaItems.map((item) => [item.label, item.area.node === page.card ? "card" : item.area.node.getAttribute("data-area") || item.area.node.getAttribute("data-panel")])};
const ctxItem = vm.runInContext("ctxItem", context);
const nodes = element.items.map(ctxItem);
const marks = () => body.kids.map((mark) => ({rect: [mark.style.left, mark.style.top, mark.style.width, mark.style.height], outline: mark.style.outline, label: mark.children[0].children.join("")}));
const fire = (item, name) => nodes[element.items.indexOf(item)].attrs.on[name]();
fire(areaItems[1], "mouseenter");
out.hoverCards = marks();
fire(areaItems[2], "focus");
out.hoverStrip = marks();
fire(areaItems[2], "blur");
out.left = marks();
out.plainHandlers = element.items.filter((item) => !item.area).map((item) => Object.keys(nodes[element.items.indexOf(item)].attrs.on).sort());
areaItems[1].run();
out.pressed = calls.pins;
const [key, title] = calls.pins[0];
const id = key.slice(key.indexOf(":") + 1);
const entry = Panels.lookup("area", id);
const drawn = entry.render({w: 4, h: 3});
out.tile = {title: entry.title, area: drawn.getAttribute("data-area"), text: drawn.textContent, pressedTitle: title};
out.missing = [Panels.lookup("area", Panels.token("stream/queue>Nope")).render({w: 4, h: 3}), Panels.lookup("area", Panels.token("no/panel>Queue cards"))];
const added = Panels.add([], "area", id);
out.added = [added.refused, added.pins.length, Panels.validLayout(added.pins)];
pins.now = added.pins;
out.pinnedLabels = sectionsOf(new El("span", {}, page.card))[0].items.filter((item) => item.area).map((item) => item.label);
const loose = new El("div", {"data-area": "Loose"}, new El("main", {}), {left: 0, top: 0, width: 10, height: 10});
const refused = sectionsOf(new El("span", {}, loose))[0];
out.refused = [refused.title, refused.items.map((item) => [item.label, item.hint])];
refused.items[0].run();
out.toasts = calls.toasts;
out.pressedAfterRefused = calls.pins.length;
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestPinAreas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr.strip()[:1500])
        cls.data = json.loads(done.stdout)

    def test_the_menu_lists_every_nested_area_innermost_first_with_a_readable_name(self):
        self.assertEqual(self.data["title"], "Task work/x")
        self.assertEqual(self.data["areas"], [
            ["Pin to Home › Task work/x", "card"],
            ["Pin to Home › Queue cards", "Queue cards"],
            ["Pin to Home › Queue strip", "Queue strip"],
            ["Pin to Home › Tasks: queue", "stream/queue"],
        ])
        self.assertEqual(self.data["labels"][-4:], [label for label, _ in self.data["areas"]])

    def test_hovering_or_focusing_an_entry_outlines_exactly_that_area_with_its_name(self):
        self.assertEqual(self.data["hoverCards"], [{"rect": ["20px", "80px", "400px", "120px"], "outline": "2px solid var(--accent)", "label": "Queue cards"}])
        self.assertEqual(self.data["hoverStrip"], [{"rect": ["10px", "40px", "880px", "200px"], "outline": "2px solid var(--accent)", "label": "Queue strip"}])

    def test_negative_control_leaving_an_entry_removes_the_outline_and_other_entries_mark_nothing(self):
        self.assertEqual(self.data["left"], [])
        self.assertEqual(self.data["plainHandlers"], [["click"], ["click"]])

    def test_picking_an_area_pins_only_it_and_its_widget_renders_only_that_area(self):
        self.assertEqual(self.data["pressed"], [[CARDS, "Tasks: queue › Queue cards"]])
        tile = self.data["tile"]
        self.assertEqual((tile["title"], tile["area"]), ("Tasks: queue › Queue cards", "Queue cards"))
        self.assertIn("card work/x", tile["text"])
        for other in ("Queue heading", "strip legend", "sibling schedules"):
            with self.subTest(other=other):
                self.assertNotIn(other, tile["text"])
        self.assertEqual(self.data["added"], ["", 1, True])

    def test_a_pinned_area_offers_unpin_and_the_others_stay_pinnable(self):
        self.assertEqual(self.data["pinnedLabels"], ["Pin to Home › Task work/x", "Unpin from Home › Queue cards", "Pin to Home › Queue strip", "Pin to Home › Tasks: queue"])

    def test_negative_control_an_area_the_panel_render_lacks_or_an_unknown_panel_draws_nothing(self):
        self.assertEqual(self.data["missing"], [None, None])

    def test_negative_control_an_area_outside_every_panel_is_refused_and_pins_nothing(self):
        why = "no panel around it draws it on Home"
        self.assertEqual(self.data["refused"], ["Home pin", [["Pin to Home › Loose", f"not possible, {why}"]]])
        self.assertEqual(self.data["toasts"], [["Not pinned", [f"Pin to Home is not possible: {why}."], False]])
        self.assertEqual(self.data["pressedAfterRefused"], 1)


def keys_of(pins: list[dict]) -> list[str]:
    return [f"{pin['kind']}:{pin['id']}" for pin in pins]


@unittest.skipUnless(shutil.which("node"), "no node")
class TestPinStoreRoundTrip(HubCase):
    def round_trip(self) -> dict:
        """Returns:
            What one page pins through the Home pin store (Panels.store over
            the real ViewStore) on this hub: a panel, a metric and an area pin
            in that order under page-home.js's HOME_PATH, that path, and what
            a second page reads back after it.
        """
        done = subprocess.run(["node", "-e", ROUND_TRIP, str(TEMPLATES), self.origin, *BOARD], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr.strip()[:1500])
        return json.loads(done.stdout)

    def stored(self, path: str) -> list[dict]:
        status, _, body = self.get("/api/view")
        self.assertEqual(status, 200, body)
        return value_at(json.loads(body), path)

    def write(self, path: str, pins: list[dict], expect: list[dict]) -> tuple[int, bytes]:
        status, _, answer = self.call("PATCH", "/api/view", json.dumps({"set": {path: pins}, "expect": {path: expect}}).encode(), {**self.guard(self.host), "Content-Type": "application/json"})
        return status, answer

    def test_an_area_pin_round_trips_beside_a_panel_pin_and_a_metric_pin(self):
        found = self.round_trip()
        self.assertEqual((found["saved"], found["error"], found["keys"][-1]), ([True, True, True], "", LANES))
        stored = self.stored(found["path"])
        self.assertEqual(keys_of(stored), found["keys"])
        self.assertEqual((found["written"], found["read"]), (stored, stored))
        self.assertEqual(["view" in pin for pin in found["read"]], [False, True, False])
        self.assertEqual(found["title"], LANES_TITLE)

    def test_negative_control_an_area_pin_under_its_raw_name_sent_past_the_page_is_refused_and_the_stored_pins_stay(self):
        path = self.round_trip()["path"]
        before = self.stored(path)
        status, answer = self.write(path, [*before, {**before[-1], "id": f"{BOARD[0]}>{BOARD[2]}"}], before)
        self.assertEqual(status, 400, answer)
        self.assertEqual(self.stored(path), before)
        self.assertEqual(self.write(path, before, before)[0], 200)


if __name__ == "__main__":
    unittest.main()
