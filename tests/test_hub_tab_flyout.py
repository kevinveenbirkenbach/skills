from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import NAV
from kvb_orchestrator import events

DECIDED = {
    "stream": ["all", "fuer-dich", "funk", "arbeit", "transkripte", "audit"],
    "rules": ["overview", "tools", "rules", "schedules", "models", "diffs", "keys", "machine", "strip"],
    "agents": ["orbit", "chord", "swimlane", "tree", "3d", "hierarchy"],
    "tasks": ["list", "board", "rasci", "gantt", "burn", "graph", "repos", "3d", "queue"],
    "artifacts": ["orbit", "chord", "swimlane", "tree", "3d"],
    "harbour": ["bay", "galaxy", "island", "queue"],
    "resources": ["overview", "machine"],
}
RULE_SECTIONS = ["signed", "skips", "dialogs", "settings", "patterns", "groups", "limits", "sets", "routing"]
REGISTRY_PROBE = r"""
const Nav = require(process.argv[1]);
const tabs = Nav.TABS.map(([id]) => id);
const broken = {stream: [["all", "All", "bi-collection"], ["funk", "Radio", ""]], rules: [["queue", "Queue", "bi-hourglass-split"], ["queue", "Queue", "bi-hourglass-split"]]};
const leaf = (id) => [id, id.toUpperCase(), `bi-${id}`];
const tooDeep = {tasks: [["a", "A", "bi-a", [["b", "B", "bi-b", [["c", "C", "bi-c", [leaf("d")]]]], leaf("e")]]]};
const fourLevels = {tasks: [["a", "A", "bi-a", [["b", "B", "bi-b", [leaf("c")]]]]]};
const hashes = ["#rules", "#rules/rules", "#rules/rules/skips", "#rules/rules/sets", "#rules/rules/bogus", "#rules/bogus", "#rules/queue", "#rules/schedules", "#stream/rules", "#stream/schedules", "#tasks/board/extra"];
console.log(JSON.stringify({
  tabs,
  views: Object.fromEntries(tabs.map((tab) => [tab, Nav.subViews(tab)])),
  routed: Object.fromEntries(tabs.map((tab) => [tab, Nav.subViews(tab).map((entry) => Nav.route(entry.route, 0))])),
  leafOf: Object.fromEntries(tabs.map((tab) => [tab, Nav.subViews(tab).map((entry) => Nav.leafOf(tab, entry.view))])),
  problems: Nav.subViewProblems(),
  broken: Nav.subViewProblems(broken),
  deep: {problems: Nav.subViewProblems(tooDeep), rows: Nav.trail("tasks", "a/b/c/d", tooDeep).length, fine: Nav.subViewProblems(fourLevels), leaves: Nav.leaves("tasks", fourLevels)},
  maxDepth: Nav.MAX_DEPTH,
  ruleSections: Nav.subViews("rules", "rules"),
  leaves: Nav.leaves("rules"),
  trail: Nav.trail("rules", "rules/sets").map(({above, current, entries}) => [above, current, entries.map(({id}) => id)]),
  hashes: hashes.map((hash) => Nav.route(hash, 0)),
  leafRoutes: Nav.leaves("rules").map((path) => Nav.route(Nav.hashOf("rules", path), 0)),
  unknown: [Nav.leafOf("rules", null), Nav.leafOf("rules", "bogus"), Nav.leafOf("rules", "rules/bogus")],
}));
"""
DOM_STUB = r"""
const doc = {activeElement: null, addEventListener: () => {}, querySelectorAll: () => []};
class El {
  constructor(tag, attrs) {
    Object.assign(this, {tag, attrs: {}, children: [], listeners: {}, style: {}, hidden: false, parent: null, rect: {left: 0, right: 0}, flags: {}, connected: false});
    for (const [name, value] of Object.entries(attrs || {})) {
      if (name === "on") {
        Object.entries(value).forEach(([event, run]) => this.addEventListener(event, run));
      } else if (name === "hidden") {
        this.hidden = Boolean(value);
      } else if (value !== null && value !== undefined && value !== false) {
        this.attrs[name] = value === true ? "" : String(value);
      }
    }
  }
  get id() { return this.attrs.id; }
  get dataset() { return Object.fromEntries(Object.entries(this.attrs).filter(([name]) => name.startsWith("data-")).map(([name, value]) => [name.slice(5).replace(/-([a-z])/g, (_, letter) => letter.toUpperCase()), value])); }
  get isConnected() { let at = this; while (at.parent) { at = at.parent; } return at.connected; }
  get textContent() { return this.children.map((kid) => (kid instanceof El ? kid.textContent : String(kid))).join(""); }
  setAttribute(name, value) { this.attrs[name] = String(value); }
  getAttribute(name) { return Object.hasOwn(this.attrs, name) ? this.attrs[name] : null; }
  append(...kids) { kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false).forEach((kid) => { if (kid instanceof El) { kid.parent = this; } this.children.push(kid); }); }
  replaceChildren(...kids) { this.children.forEach((kid) => { if (kid instanceof El) { kid.parent = null; } }); this.children = []; this.append(...kids); }
  remove() { if (this.parent) { this.parent.children = this.parent.children.filter((kid) => kid !== this); this.parent = null; } }
  addEventListener(name, run, options) { (this.listeners[name] ||= []).push([run, Boolean(options && options.capture)]); }
  all() { return this.children.filter((kid) => kid instanceof El).flatMap((kid) => [kid, ...kid.all()]); }
  matches(selector) {
    if (selector.startsWith(":")) {
      return Boolean(this.flags[selector]);
    }
    const [, tag, classes, attrs] = /^([a-z]*)((?:\.[\w-]+)*)((?:\[[\w-]+\])*)$/.exec(selector);
    const own = String(this.attrs.class || "").split(" ");
    return (!tag || this.tag === tag) && classes.split(".").filter(Boolean).every((name) => own.includes(name)) && [...attrs.matchAll(/\[([\w-]+)\]/g)].every(([, name]) => Object.hasOwn(this.attrs, name));
  }
  querySelector(selector) { return this.all().find((node) => node.matches(selector)) || null; }
  querySelectorAll(selector) { return this.all().filter((node) => node.matches(selector)); }
  contains(node) { for (let at = node; at; at = at.parent) { if (at === this) { return true; } } return false; }
  getBoundingClientRect() { return this.rect; }
  focus() { doc.activeElement = this; }
  click() { return this.fire("click", {}); }
  fire(name, extra) {
    const event = {stopped: false, prevented: false, target: this, preventDefault() { this.prevented = true; }, stopPropagation() {}, stopImmediatePropagation() { this.stopped = true; }, ...extra};
    for (const [run] of [...(this.listeners[name] || [])].sort((one, two) => Number(two[1]) - Number(one[1]))) {
      if (event.stopped) {
        break;
      }
      run(event);
    }
    return event;
  }
}
const h = (tag, attrs, ...kids) => { const node = new El(tag, attrs); node.append(...kids); return node; };
const icon = (name) => new El("svg", {"data-icon": name});
const named = (label, hint) => ({title: hint || label, "aria-label": label});
"""
FLYOUT_PROBE = DOM_STUB + r"""
const fs = require("fs");
const vm = require("vm");
const dir = process.argv[1];
const timers = new Map();
let seq = 0;
const flush = () => {
  const due = [...timers.values()];
  timers.clear();
  due.forEach((run) => run());
};
const calls = [];
const tabs = new El("nav", {id: "tabs"});
doc.getElementById = (id) => (id === "tabs" ? tabs : null);
const context = vm.createContext({
  Nav: require(`${dir}/nav.js`), Shortcuts: require(`${dir}/shortcuts.js`), Object, String, Array, Map, Set, JSON, Math, Boolean, Number,
  h, icon, named,
  state: {badges: {tasks: 0, agents: 0, artifacts: 0}}, Leaks: {TAB: "leaks"}, AUDIT_VIEW: ["audit", "Audit"],
  ui: {screen: "stream", views: {agents: "orbit", artifacts: "tree", tasks: "list"}}, filter: {view: "funk"}, firewall: {tab: "models"},
  useView: (id) => calls.push(["view", id]),
  controlsPick: (id) => { calls.push(["pick", id]); return context.onControls; }, onControls: false,
  window: {innerWidth: 390, setTimeout: (run) => { timers.set(++seq, run); return seq; }, clearTimeout: (id) => timers.delete(id)},
  document: doc,
});
vm.runInContext(["page-tabflyout.js", "page-screens.js"].map((name) => fs.readFileSync(`${dir}/${name}`, "utf8")).join("\n"), context);
context.go = (screen, view) => calls.push(["go", screen, view]);
const group = (tab) => tabs.children.find((node) => node.querySelector(`.tab-button`).id === `tab-${tab}`);
const flyoutOf = (tab) => group(tab).querySelector(".tab-flyout");
const marked = (tab) => flyoutOf(tab).querySelectorAll("button[data-sub-view]").filter((button) => button.attrs["aria-current"] !== "false").map((button) => [button.id, button.attrs["aria-current"]]);
const rowsOf = (tab) => flyoutOf(tab).querySelectorAll(".tab-row").map((row) => [row.attrs["data-depth"], row.attrs["aria-label"], row.querySelectorAll("button[data-sub-view]").length]);
const out = {};
out.order = tabs.children.map((node) => node.querySelector(".tab-button").id);
out.subtabs = tabs.all().filter((node) => node.matches(".subtabs")).length;
out.flyouts = Object.fromEntries(tabs.children.filter((node) => node.querySelector(".tab-flyout")).map((node) => [node.dataset.flyout,
  node.querySelector(".tab-flyout").querySelectorAll("button[data-sub-view]").map((button) => ({id: button.id, label: button.attrs["aria-label"], tip: button.attrs["data-tip"], title: button.getAttribute("title"),
    glyph: button.children[0].attrs["data-icon"], kids: button.children.length, text: button.children.filter((kid) => !(kid instanceof El)).length, route: button.attrs["data-route"]}))]));
out.closedAtStart = Object.keys(out.flyouts).map((tab) => flyoutOf(tab).hidden);
out.rowsAtStart = rowsOf("rules");
flyoutOf("stream").rect = {left: 300, right: 560};
group("stream").fire("pointerenter", {pointerType: "mouse"});
out.beforeDelay = flyoutOf("stream").hidden;
flush();
out.hovered = {hidden: flyoutOf("stream").hidden, expanded: group("stream").querySelector(".tab-button").attrs["aria-expanded"],
  current: flyoutOf("stream").querySelectorAll("button[data-sub-view]").filter((button) => button.attrs["aria-current"] === "page").map((button) => button.id), left: flyoutOf("stream").style.left, shifted: flyoutOf("stream").attrs["data-shifted"]};
group("stream").fire("pointerleave", {pointerType: "mouse"});
flush();
out.left = flyoutOf("stream").hidden;
const button = group("tasks").querySelector(".tab-button");
calls.length = 0;
button.fire("pointerdown", {pointerType: "touch"});
button.fire("pointerup", {pointerType: "touch"});
flush();
button.fire("click", {});
out.tap = {calls: [...calls], hidden: flyoutOf("tasks").hidden};
calls.length = 0;
button.fire("pointerdown", {pointerType: "touch"});
flush();
const held = button.fire("click", {});
out.longPress = {calls: [...calls], hidden: flyoutOf("tasks").hidden, prevented: held.prevented};
calls.length = 0;
const click = (id) => tabs.all().find((node) => node.id === id).fire("click", {});
click("sub-tasks-board");
click("sub-stream-funk");
click("sub-stream-audit");
click("sub-tasks-queue");
context.onControls = true;
click("sub-rules-diffs");
out.picks = [...calls];
out.closedAfterPick = flyoutOf("tasks").hidden;
calls.length = 0;
context.onControls = false;
click("sub-rules-rules");
out.expanded = {calls: [...calls], rows: rowsOf("rules"), marked: marked("rules"), open: tabs.all().find((node) => node.id === "sub-rules-rules").attrs["aria-expanded"]};
click("sub-rules-rules-skips");
out.nestedPick = [...calls];
calls.length = 0;
context.ui.screen = "rules";
context.firewall.tab = "rules/sets";
const rules = group("rules");
const head = rules.querySelector(".tab-button");
head.focus();
out.keys = [];
const press = (key) => {
  const event = rules.fire("keydown", {key});
  out.keys.push([key, doc.activeElement.id, event.prevented]);
};
press("ArrowDown");
out.crumbs = {rows: rowsOf("rules"), marked: marked("rules"), hidden: flyoutOf("rules").hidden};
["ArrowRight", "ArrowLeft", "ArrowDown", "ArrowRight", "ArrowUp", "ArrowUp", "Escape"].forEach(press);
out.escaped = flyoutOf("rules").hidden;
context.firewall.tab = "models";
press("ArrowDown");
["ArrowLeft", "ArrowLeft", "ArrowDown"].forEach(press);
out.keyExpand = {rows: rowsOf("rules"), focus: doc.activeElement.id};
context.onControls = true;
doc.activeElement.click();
out.keyPick = {calls: [...calls], hidden: flyoutOf("rules").hidden};
console.log(JSON.stringify(out));
"""
DEEP_PROBE = DOM_STUB + r"""
const fs = require("fs");
const vm = require("vm");
const dir = process.argv[1];
const Real = require(`${dir}/nav.js`);
const leaf = (id, label) => [id, label, `bi-${id}`];
const deep = {tasks: [["a", "Alpha", "bi-a", [["b", "Beta", "bi-b", [leaf("c", "Gamma"), leaf("f", "Phi")]], leaf("e", "Epsilon")]], leaf("z", "Zeta")]};
const calls = [];
const context = vm.createContext({
  Nav: {...Real, subViews: (tab, above) => Real.subViews(tab, above, deep), trail: (tab, view) => Real.trail(tab, view, deep)},
  Object, String, Array, Map, Set, JSON, Math, Boolean, Number, h, icon, named,
  ui: {screen: "tasks", views: {tasks: "a/b/c"}}, filter: {view: "all"}, firewall: {tab: "overview"}, AUDIT_VIEW: ["audit", "Audit"],
  controlsPick: () => false, useView: () => {}, go: (screen, view) => calls.push([screen, view]),
  window: {innerWidth: 1366, setTimeout: () => 0, clearTimeout: () => {}}, document: doc,
});
vm.runInContext(fs.readFileSync(`${dir}/page-tabflyout.js`, "utf8"), context);
const group = context.tabGroup("tasks", "Tasks", h("button", {type: "button", id: "tab-tasks", class: "icon-only tab-button"}));
const flyout = group.querySelector(".tab-flyout");
const rows = () => flyout.querySelectorAll(".tab-row").map((row) => ({depth: row.attrs["data-depth"], label: row.attrs["aria-label"],
  buttons: row.querySelectorAll("button[data-sub-view]").map((button) => ({id: button.id, label: button.attrs["aria-label"], tip: button.attrs["data-tip"], title: button.getAttribute("title"),
    current: button.attrs["aria-current"], expanded: button.getAttribute("aria-expanded"), kids: button.children.map((kid) => (kid instanceof El ? kid.tag : "text"))}))}));
const out = {closed: rows()};
context.showFlyout(group, true);
out.open = rows();
out.attached = flyout.parent === group;
group.querySelectorAll("button[data-sub-view]").find((button) => button.id === "sub-tasks-a").click();
out.collapsed = rows().map(({depth}) => depth);
group.querySelectorAll("button[data-sub-view]").find((button) => button.id === "sub-tasks-a-b").click();
out.reopened = rows().map(({depth}) => depth);
group.querySelectorAll("button[data-sub-view]").find((button) => button.id === "sub-tasks-a-b-f").click();
out.picked = {calls, hidden: flyout.hidden};
console.log(JSON.stringify(out));
"""


def node(probe: str, *args: str) -> dict:
    done = subprocess.run(["node", "-e", probe, *args], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestSubViewRegistry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node(REGISTRY_PROBE, str(NAV))

    def test_the_registry_lists_the_decided_sub_views_per_tab_in_order(self):
        for tab, ids in DECIDED.items():
            with self.subTest(tab=tab):
                listed = [entry["id"] for entry in self.data["views"][tab]]
                self.assertEqual([one for one in listed if one in ids], ids)

    def test_tabs_without_sub_views_list_none(self):
        self.assertEqual({tab: views for tab, views in self.data["views"].items() if views and tab not in DECIDED}, {})
        self.assertEqual(self.data["views"]["radio"], [])

    def test_every_entry_carries_id_label_icon_and_a_route_that_opens_its_first_leaf(self):
        for tab, entries in self.data["views"].items():
            for entry, routed, leaf in zip(entries, self.data["routed"][tab], self.data["leafOf"][tab]):
                with self.subTest(tab=tab, entry=entry["id"]):
                    self.assertTrue(entry["label"])
                    self.assertTrue(entry["icon"].startswith("bi-"))
                    self.assertEqual((routed["screen"], routed.get("view")), (entry["screen"], entry["view"] if entry["leaf"] else leaf))
                    self.assertEqual(routed.get("filter"), entry["filter"])

    def test_a_stream_view_route_sets_its_filter_and_lands_on_stream(self):
        funk = self.data["routed"]["stream"][2]
        self.assertEqual(funk, {"screen": "stream", "view": None, "redirect": "#stream", "filter": "funk"})

    def test_the_stream_views_follow_the_server_views(self):
        stream = {entry["id"]: entry["label"] for entry in self.data["views"]["stream"] if entry["id"] != "audit"}
        self.assertEqual(stream, {view_id: view["label"] for view_id, view in events.VIEWS.items()})

    def test_the_registry_passes_its_own_check(self):
        self.assertEqual(self.data["problems"], [])

    def test_negative_control_a_missing_icon_or_a_twice_listed_id_fails_the_check(self):
        self.assertEqual(self.data["broken"], ["stream/funk: no icon", "rules/queue: listed twice"])

    def test_every_rules_section_is_a_level_three_leaf_with_label_and_icon(self):
        sections = self.data["ruleSections"]
        self.assertEqual([entry["id"] for entry in sections], RULE_SECTIONS)
        for entry in sections:
            with self.subTest(entry=entry["id"]):
                self.assertTrue(entry["leaf"])
                self.assertEqual(entry["path"], f"rules/{entry['id']}")
                self.assertEqual(entry["route"], f"#rules/rules/{entry['id']}")
                self.assertTrue(entry["icon"].startswith("bi-"))
        self.assertEqual(self.data["leaves"], [leaf for one in DECIDED["rules"] for leaf in ([f"rules/{section}" for section in RULE_SECTIONS] if one == "rules" else [one])])

    def test_every_controls_leaf_hash_routes_to_itself_without_a_redirect(self):
        for path, routed in zip(self.data["leaves"], self.data["leafRoutes"]):
            with self.subTest(path=path):
                self.assertEqual(routed, {"screen": "rules", "view": path, "redirect": None})

    def test_old_hashes_resolve_to_leaves(self):
        self.assertEqual(self.data["hashes"], [
            {"screen": "rules", "view": None, "redirect": None},
            {"screen": "rules", "view": "rules/signed", "redirect": "#rules/rules/signed"},
            {"screen": "rules", "view": "rules/skips", "redirect": None},
            {"screen": "rules", "view": "rules/sets", "redirect": None},
            {"screen": "rules", "view": "rules/signed", "redirect": "#rules/rules/signed"},
            {"screen": "rules", "view": None, "redirect": None},
            {"screen": "tasks", "view": "queue", "redirect": "#tasks/queue"},
            {"screen": "rules", "view": "schedules", "redirect": None},
            {"screen": "rules", "view": None, "redirect": "#rules"},
            {"screen": "rules", "view": "schedules", "redirect": "#rules/schedules"},
            {"screen": "tasks", "view": "board", "redirect": None},
        ])

    def test_the_trail_lists_one_row_per_level_down_to_the_leaf(self):
        sections = self.data["ruleSections"]
        self.assertEqual(self.data["trail"], [["", "rules", [entry["id"] for entry in self.data["views"]["rules"]]], ["rules", "sets", [entry["id"] for entry in sections]]])

    def test_four_levels_pass_and_a_fifth_is_flagged_and_never_drawn(self):
        deep = self.data["deep"]
        self.assertEqual(self.data["maxDepth"], 4)
        self.assertEqual(deep["fine"], [])
        self.assertEqual(deep["leaves"], ["a/b/c"])
        self.assertEqual(deep["problems"], ["tasks/a/b/c: deeper than 4 levels"])
        self.assertEqual(deep["rows"], 3)

    def test_negative_control_an_empty_or_unknown_view_has_no_leaf(self):
        self.assertEqual(self.data["unknown"], [None, None, None])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestTopTabsAndFlyout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node(FLYOUT_PROBE, str(NAV.parent))

    def test_controls_and_radio_are_top_tabs_beside_stream_and_no_divider_remains(self):
        self.assertEqual(self.data["order"][:4], ["tab-home", "tab-stream", "tab-rules", "tab-radio"])
        self.assertEqual(self.data["subtabs"], 0)

    def test_only_tabs_with_sub_views_carry_a_flyout_of_icon_only_buttons_named_by_aria_label_and_data_tip(self):
        self.assertEqual(set(self.data["flyouts"]), set(DECIDED))
        for tab, buttons in self.data["flyouts"].items():
            with self.subTest(tab=tab):
                self.assertEqual([button["id"] for button in buttons if button["id"].split("-", 2)[2] in DECIDED[tab]], [f"sub-{tab}-{one}" for one in DECIDED[tab]])
                for button in buttons:
                    self.assertTrue(button["label"])
                    self.assertEqual(button["tip"], button["label"])
                    self.assertIsNone(button["title"])
                    self.assertEqual((button["kids"], button["text"]), (1, 0))
                    self.assertTrue(button["glyph"].startswith("bi-"))
                    self.assertTrue(button["route"].startswith("#"))

    def test_every_flyout_starts_closed_with_its_first_row_only(self):
        self.assertTrue(all(self.data["closedAtStart"]))
        self.assertEqual(self.data["rowsAtStart"], [["2", "views", len(DECIDED["rules"])]])

    def test_hover_opens_the_flyout_after_its_delay_marks_the_shown_view_and_keeps_it_inside_the_window(self):
        self.assertTrue(self.data["beforeDelay"])
        self.assertEqual(self.data["hovered"], {"hidden": False, "expanded": "true", "current": ["sub-stream-funk"], "left": "-178px", "shifted": "true"})

    def test_leaving_the_tab_closes_the_flyout(self):
        self.assertTrue(self.data["left"])

    def test_a_tap_opens_the_tab_and_a_long_press_opens_the_flyout_instead(self):
        self.assertEqual(self.data["tap"], {"calls": [["go", "tasks", None]], "hidden": True})
        self.assertEqual(self.data["longPress"], {"calls": [], "hidden": False, "prevented": True})

    def test_a_flyout_click_on_a_leaf_opens_its_sub_view_and_closes_the_flyout(self):
        self.assertEqual(self.data["picks"], [
            ["go", "tasks", "board"], ["view", "funk"], ["go", "audit", None], ["go", "tasks", "queue"], ["pick", "diffs"],
        ])
        self.assertTrue(self.data["closedAfterPick"])

    def test_picking_an_entry_with_children_attaches_their_row_below_and_opens_nothing(self):
        expanded = self.data["expanded"]
        self.assertEqual(expanded["calls"], [])
        self.assertEqual(expanded["rows"], [["2", "views", len(DECIDED["rules"])], ["3", "Rules", len(RULE_SECTIONS)]])
        self.assertEqual((expanded["marked"], expanded["open"]), ([["sub-rules-rules", "true"]], "true"))
        self.assertEqual(self.data["nestedPick"], [["pick", "rules/skips"], ["go", "rules", "rules/skips"]])

    def test_opening_shows_the_rows_down_to_the_shown_leaf_as_a_breadcrumb(self):
        self.assertEqual(self.data["crumbs"], {"rows": [["2", "views", len(DECIDED["rules"])], ["3", "Rules", len(RULE_SECTIONS)]], "marked": [["sub-rules-rules", "true"], ["sub-rules-rules-sets", "page"]], "hidden": False})

    def test_arrows_move_through_the_rows_and_escape_closes(self):
        self.assertEqual(self.data["keys"][:8], [
            ["ArrowDown", "sub-rules-rules", True],
            ["ArrowRight", "sub-rules-schedules", True],
            ["ArrowLeft", "sub-rules-rules", True],
            ["ArrowDown", "sub-rules-rules-sets", True],
            ["ArrowRight", "sub-rules-rules-routing", True],
            ["ArrowUp", "sub-rules-rules", True],
            ["ArrowUp", "tab-rules", True],
            ["Escape", "tab-rules", True],
        ])
        self.assertTrue(self.data["escaped"])

    def test_arrow_down_on_an_entry_with_children_attaches_its_row_and_enter_on_a_leaf_opens_it(self):
        self.assertEqual(self.data["keyExpand"], {"rows": [["2", "views", len(DECIDED["rules"])], ["3", "Rules", len(RULE_SECTIONS)]], "focus": "sub-rules-rules-signed"})
        self.assertEqual(self.data["keyPick"], {"calls": [["pick", "rules/signed"]], "hidden": True})


@unittest.skipUnless(shutil.which("node"), "no node")
class TestFourLevelRows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node(DEEP_PROBE, str(NAV.parent))

    def test_a_closed_flyout_holds_the_first_row_only(self):
        self.assertEqual([row["depth"] for row in self.data["closed"]], ["2"])

    def test_four_levels_render_as_three_attached_rows_of_icon_only_buttons_down_to_the_shown_leaf(self):
        rows = self.data["open"]
        self.assertTrue(self.data["attached"])
        self.assertEqual([(row["depth"], row["label"]) for row in rows], [("2", "views"), ("3", "Alpha"), ("4", "Beta")])
        self.assertEqual([[button["id"] for button in row["buttons"]] for row in rows], [["sub-tasks-a", "sub-tasks-z"], ["sub-tasks-a-b", "sub-tasks-a-e"], ["sub-tasks-a-b-c", "sub-tasks-a-b-f"]])
        self.assertEqual([[button["current"] for button in row["buttons"]] for row in rows], [["true", "false"], ["true", "false"], ["page", "false"]])
        for row in rows:
            for button in row["buttons"]:
                with self.subTest(button=button["id"]):
                    self.assertEqual(button["kids"], ["svg"])
                    self.assertEqual(button["tip"], button["label"])
                    self.assertIsNone(button["title"])

    def test_picking_a_level_collapses_the_rows_below_it_to_its_own_children(self):
        self.assertEqual(self.data["collapsed"], ["2", "3"])
        self.assertEqual(self.data["reopened"], ["2", "3", "4"])
        self.assertEqual(self.data["picked"], {"calls": [["tasks", "a/b/f"]], "hidden": True})


if __name__ == "__main__":
    unittest.main()
