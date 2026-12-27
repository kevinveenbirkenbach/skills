from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB

TEMPLATES = HUB / "templates"
SOURCES = ["page-constants.js", "unshown.js", "page-diff.js", "page-palette.js", "page-context.js"]
GENERAL_TAIL = ["Radio …", "Mute radio", "Cancel mayday", "Drain", "Suspend", "Resume", "Settings …", "Music on", "Toggle control room", "Enable notifications", "Keyboard shortcuts"]
SKY = ["Look at the sky", "Colors: Sky (follows the light outside)", "Colors: Always light", "Colors: Always dark", "Colors: Custom colors", "Location and colors …"]
AGENTS_TAB = ["Agents: Orbit", "Agents: Chord", "Agents: Swimlane", "Agents: Tree", "Agents: 3D", "Agents: Hierarchy", "Priority …"]
TABS = ["home", "stream", "rules", "agents", "artifacts", "tasks", "harbour", "resources"]
STREAM_TAB = ["Stream: All", "Stream: For you", "Stream: Radio", "Stream: Work", "Stream: Transcripts", "Stream: Audit", "Stream: Mine"]
PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const [dir, names] = [process.argv[1], JSON.parse(process.argv[2])];
const Nav = require(`${dir}/nav.js`);
const Shortcuts = require(`${dir}/shortcuts.js`);
const Panels = require(`${dir}/panels.js`);
const Prune = require(`${dir}/prune.js`);
const QueueTab = require(`${dir}/queuetab.js`);
class Element {
  constructor(tag, attrs, parent) {
    Object.assign(this, {tagName: tag.toUpperCase(), attrs: {...attrs}, parentElement: parent || null, rect: null});
  }
  getAttribute(name) { return Object.hasOwn(this.attrs, name) ? this.attrs[name] : null; }
  hasAttribute(name) { return Object.hasOwn(this.attrs, name); }
  matches(selector) {
    return selector.split(",").map((part) => /^([\w-]*)(?:\[([\w-]+)\])?$/.exec(part.trim())).some((found) => Boolean(found) && (!found[1] || this.tagName === found[1].toUpperCase()) && (!found[2] || this.hasAttribute(found[2])));
  }
  get dataset() { return Object.fromEntries(Object.entries(this.attrs).filter(([name]) => name.startsWith("data-")).map(([name, value]) => [name.slice(5), value])); }
  get classList() { return {contains: (name) => String(this.attrs.class || "").split(" ").includes(name)}; }
  closest(selector) { return this.matches(selector) ? this : this.parentElement && this.parentElement.closest(selector); }
  contains(node) { return Boolean(node) && (node === this || this.contains(node.parentElement)); }
  getBoundingClientRect() { return this.rect; }
}
const make = (tag, attrs, ...kids) => {
  const node = {tag, attrs: {}, children: [],
    append(...items) { this.children.push(...items.flat(Infinity).filter((item) => item !== null && item !== undefined && item !== false)); },
    replaceChildren(...items) { this.children = []; this.append(...items); },
    setAttribute(name, value) { this.attrs[name] = String(value); },
    getAttribute(name) { return Object.hasOwn(this.attrs, name) ? this.attrs[name] : null; }};
  Object.entries(attrs || {}).filter(([, value]) => value !== null && value !== undefined && value !== false).forEach(([name, value]) => { node.attrs[name] = String(value); });
  node.append(...kids);
  return node;
};
const drawn = {Resources: require(`${dir}/resources.js`), Limits: require(`${dir}/limits.js`), ViewStore: require(`${dir}/view-store.js`), s: make, h: make,
  fixed: (value) => value.toFixed(1), dash: (value) => (value === null ? "–" : value), DAY: 86400, absolute: {format: () => "d"}, clock: {format: () => "c"},
  stampOf: (t) => new Date(t * 1000), stored: (key, fallback) => fallback};
vm.runInNewContext(`${["page-resources.js", "page-limits.js"].map((name) => fs.readFileSync(`${dir}/${name}`, "utf8")).join("\n")}
resourceView.show = {limits: true};
limitView.data = {limits: Object.fromEntries(Limits.METRICS.map((metric) => [metric, {lower: 20, upper: 40, stop: 60, mayday: 80}])), totals: null, target: null};
panel = make("section", {class: "card res-panel res-hardware", "data-panel": "resources-hardware"}, make("div", {class: "res-plot"}, hardwareChart({kind: "hardware", label: "Hardware"}, {hardware: [], hidden: new Set(), marks: []}, {from: 0, to: 600}, {width: 800, height: 200}).svg));`, Object.assign(drawn, {make}));
const adopt = (node, parent, found) => {
  const element = new Element(node.tag, node.attrs, parent);
  found.push(element);
  node.children.filter((kid) => kid && typeof kid === "object").forEach((kid) => adopt(kid, element, found));
  return found;
};
const productLimit = adopt(drawn.panel, null, []).find((element) => element.tagName === "G" && element.classList.contains("res-limit"));
Panels.item("task", (id) => `Task ${id}`, "#tasks/list", () => null);
const KEYS_OF = {Stage: "s2", Docs: "s3"};
const NAMES = {s2: "Stage", s3: "Docs"};
const calls = {tasks: [], pins: [], feedback: [], shown: [], toasts: [], closed: 0, stale: [], priority: [], rings: []};
const context = {
  AvatarRings: require(`${dir}/avatarrings.js`), agentRingItems: (name, ring) => [{label: `${ring} of ${name}`, hint: "the ring's own entry", run: () => calls.rings.push(`${ring} ${name}`)}],
  console, Nav, Shortcuts, Panels, Prune, Element, QueueTab, agentPriority: () => "flexible", priorityAfter: (mode) => ({absolute: "flexible", flexible: "normal", normal: "absolute"})[mode], priorityLabel: (mode) => ({absolute: "Absolute", flexible: "Flexible", normal: "Normal"})[mode] ?? mode,setAgentPriority: (name) => calls.priority.push(name), sweepTask: (id) => calls.stale.push(`prune ${id}`), keepStale: (id) => calls.stale.push(`keep ${id}`), undoWords: () => "3 s remain to undo", JSON, Math, Object, Array, String, Number, Boolean, Promise, Map, Set, Intl,
  document: {activeElement: null, currentScript: null}, window: {innerWidth: 1366, innerHeight: 768, matchMedia: () => ({matches: false})}, navigator: {},
  state: {views: {all: {label: "All"}, "fuer-dich": {label: "For you"}}, tasks: [{task: "work/feature"}], inbox: [{kind: "review", id: "r1", title: "feat: x"}], graph: {nodes: []}},
  ui: {screen: "tasks"}, tree: {model: null}, settings: {music: {on: false}}, radioSet: {mode: "auto"}, toggleMute: () => {}, space: {look: false}, userViews: [{name: "Mine"}],
  palette: {plan: null, input: {value: ""}, index: 0, items: [], list: {replaceChildren: () => {}, children: []}},
  h: (tag, attrs, ...children) => ({tag, attrs, children}), face: () => null, ringedFace: () => null, revealed: (text) => text,
  agentNames: () => ["Docs", "Stage"], agentKey: (who) => KEYS_OF[who] || who, nameOf: (key) => NAMES[key] || key, labelOf: (key) => NAMES[key] || key, keyOf: (item) => `${item.kind}:${item.id}`,
  go: () => {}, useView: () => {}, useSaved: () => {}, openAgent: () => {}, openRadio: () => {}, confirmAct: () => {}, openAgentOrder: () => {}, settingsSheet: () => {},
  toggleMusic: () => {}, skyLook: () => {}, toggleLeitstand: () => {}, askNotify: () => {}, helpSheet: () => {}, micFrame: (field) => field,
  taskSheet: (id) => calls.tasks.push(id), artSelect: () => {}, select: () => {}, openItem: () => {}, openSheet: () => {}, glossarySections: () => [], toast: (...args) => calls.toasts.push(args),
  homePins: () => [], homePress: (kind, id) => calls.pins.push(`${kind}:${id}`), HOME_OPENERS: {task: (id) => calls.tasks.push(`home ${id}`)},
  closeMenus: () => { calls.closed += 1; }, calls, productLimit, icon: (name) => ({tag: "svg", attrs: {"data-icon": name}, children: []}),
};
const probe = `
ctxShow = (sections, at) => calls.shown.push({at, sections: labels(sections)});
selectionFeedback = () => null;
markLines = (picked) => calls.feedback.push(picked.path + ":" + picked.from + "-" + picked.until);
const labels = (sections) => sections.map((section) => [section.scope, section.title, section.items.map((item) => item.label)]);
const out = {};
const panel = new Element("div", {"data-panel": "tasks/list"});
const card = new Element("li", {"data-task": "work/feature", "data-item": "task:work/feature"}, panel);
const inside = new Element("span", {}, card);
const taskSections = ctxSections(inside);
out.task = labels(taskSections);
taskSections[0].items.forEach((item) => item.label !== "Copy task id" && item.run());
out.ran = {tasks: calls.tasks, pins: calls.pins};
const staleCard = new Element("li", {"data-task": "work/feature", "data-card-state": "stale", "data-stale-actions": "prune keep"}, panel);
const staleSections = ctxSections(new Element("code", {}, staleCard));
out.stale = labels(staleSections)[0];
staleSections[0].items.filter((item) => ["Prune", "Keep"].includes(item.label)).forEach((item) => item.run());
out.staleRan = calls.stale;
out.fresh = labels(ctxSections(new Element("li", {"data-task": "work/feature", "data-card-state": "queued"}, panel)))[0];
const refused = ctxSections(new Element("li", {"data-item": "artifact:wt:/" + "p".repeat(300)}))[0];
out.refused = [refused.title, refused.items.map((item) => [item.label, item.hint])];
refused.items[0].run();
out.toasts = calls.toasts;
ui.screen = "agents";
const agentSections = ctxSections(new Element("g", {"data-face": "s2", "data-pick": "s2"}));
out.agent = labels(agentSections);
out.agentHints = agentSections[0].items.filter((item) => item.label.startsWith("Priority")).map((item) => item.hint);
agentSections[0].items.filter((item) => item.label.startsWith("Priority")).forEach((item) => item.run());
out.priority = calls.priority;
out.operator = labels(ctxSections(new Element("span", {"data-face": "Operator"})))[0][0];
const holder = new Element("div", {"data-agent": "s2"});
const ringHit = new Element("span", {"data-avatar-ring": "isolation", "data-ring-agent": "Stage"}, holder);
out.ring = labels(ctxSections(ringHit));
ctxSections(ringHit)[0].items.forEach((item) => item.run());
out.ringRan = calls.rings;
out.ringHolder = labels(ctxSections(holder))[0];
ui.screen = "rules";
out.rules = labels(ctxSections(new Element("main", {})));
ui.screen = "audit";
out.audit = labels(ctxSections(new Element("main", {})));
ui.screen = "tasks";
const fire = (target, extra) => {
  let prevented = false;
  const before = calls.shown.length;
  ctxContextMenu({target, clientX: 12, clientY: 34, shiftKey: false, defaultPrevented: false, ...extra, preventDefault: () => { prevented = true; }});
  const last = calls.shown.length > before ? calls.shown[calls.shown.length - 1] : null;
  return {prevented, at: last && last.at, sections: last && last.sections};
};
out.mouse = {plain: fire(inside, {}), shift: fire(inside, {shiftKey: true}), handled: fire(inside, {defaultPrevented: true}), field: fire(new Element("textarea", {}, card), {})};
out.closed = calls.closed;
const key = (target, extra) => {
  document.activeElement = target;
  let prevented = false;
  const before = calls.shown.length;
  ctxKeydown({key: "ContextMenu", shiftKey: false, ctrlKey: false, altKey: false, metaKey: false, ...extra, preventDefault: () => { prevented = true; }});
  const last = calls.shown.length > before ? calls.shown[calls.shown.length - 1] : null;
  return {prevented, at: last && last.at, element: last && last.sections[0][1]};
};
const focused = new Element("article", {"data-task": "work/feature", tabindex: "0"});
focused.rect = {left: 30, top: 40, right: 230, bottom: 90, width: 200, height: 50};
out.keys = {menu: key(focused, {}), shiftF10: key(focused, {key: "F10", shiftKey: true}), f10: key(focused, {key: "F10"}), ctrl: key(focused, {ctrlKey: true}), field: key(new Element("input", {}), {})};
ui.screen = "inbox";
const entry = new Element("li", {"data-ref": "review:r1", "data-to": "Skills"});
const file = new Element("section", {"data-path": "src/app.py"}, entry);
const cell = new Element("td", {}, file);
out.unselected = labels(ctxSections(cell))[0];
const row = new Element("tr", {"data-line": "7"}, file);
const code = new Element("td", {}, row);
out.row = fire(code, {});
ctxSections(code)[0].items[0].run();
const note = new Element("tr", {"data-line": "7", class: "match-mark"}, file);
out.note = fire(new Element("td", {}, note), {}).sections[0][2];
selectionFeedback = () => ({ref: "review:r1", to: "Skills", path: "src/app.py", from: 2, until: 3, quote: "new"});
out.selected = fire(cell, {});
ctxSections(cell)[0].items[0].run();
out.feedback = calls.feedback;
out.palette = paletteItems().map((item) => [item.label, item.scope, item.id === undefined ? null : item.id]);
drawPalette();
out.paletteShown = palette.items.length;
out.keysHelp = {general: Shortcuts.sheet("")[0].rows.map(([keys]) => keys), gestures: Shortcuts.GESTURES.map(([name]) => name)};
const keyed = (label) => ctxItem(paletteItems().find((item) => item.label === label)).children.filter(Boolean).map((child) => [child.tag, (child.attrs || {}).class || null, (child.children || []).join("")]);
out.menuKeys = {help: keyed("Keyboard shortcuts").at(-1), home: keyed("View: Home").at(-1), music: keyed("Music on").at(-1)};
const line = productLimit;
ui.screen = "resources";
out.chartLine = line ? [line.attrs["data-metric"], line.closest("svg").attrs["data-chart"]] : null;
out.chart = labels(ctxSections(line));
out.chartMouse = fire(line, {});
ui.screen = "tasks";
const kinds = [paletteItems().find((item) => item.radio), paletteItems().find((item) => item.label === "Keyboard shortcuts")];
out.roles = kinds.map((item) => [ctxItem(item).attrs.role, ctxItem(item).attrs["aria-checked"] || null, ctxItem(item).attrs.title === item.hint]);
out.tabs = Nav.TABS.map(([, label]) => label);
out.views = Object.fromEntries(["tasks", "rules"].map((tab) => [tab, Nav.subViews(tab).map((entry) => entry.label)]));
console.log(JSON.stringify(out));
`;
const source = names.map((name) => fs.readFileSync(`${dir}/${name}`, "utf8")).join("\n");
vm.runInNewContext(`${source}\n${probe}`, context);
"""


def probed(folder: Path) -> dict:
    """Args:
        folder: the page templates PROBE reads, TEMPLATES or a changed copy for a negative control.

    Returns:
        What PROBE finds in the context menu they build.
    """
    done = subprocess.run(["node", "-e", PROBE, str(folder), json.dumps(SOURCES)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr.strip()[:1200])
    return json.loads(done.stdout)


class TestHubContextMenu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed(TEMPLATES)
        cls.general = [*(f"View: {label}" for label in cls.data["tabs"]), *GENERAL_TAIL]

    def test_a_ring_of_the_agent_dialog_opens_its_own_entries_alone_and_its_holder_the_agent_menu_it_had(self):
        self.assertEqual(self.data["ring"], [["element", "Ring 2", ["isolation of Stage"]]])
        self.assertEqual(self.data["ringRan"], ["isolation Stage"])
        self.assertEqual(self.data["ringHolder"], self.data["agent"][0])

    def test_negative_control_a_ring_menu_merged_with_the_page_entries_is_caught(self):
        with tempfile.TemporaryDirectory() as scratch:
            shutil.copytree(TEMPLATES, scratch, dirs_exist_ok=True)
            page = Path(scratch) / "page-context.js"
            source = page.read_text(encoding="utf-8")
            self.assertIn("    if (ring) {\n", source)
            page.write_text(source.replace("    if (ring) {\n", "    if (ring && false) {\n", 1), encoding="utf-8")
            merged = probed(Path(scratch))["ring"]
        self.assertNotEqual(merged, self.data["ring"])

    def test_the_element_items_come_first_then_the_tab_then_the_general_ones(self):
        self.assertEqual(self.data["task"], [
            ["element", "Task work/feature", ["Open task", "Copy task id", "Pin to Home › Task work/feature"]],
            ["tasks", "Tasks", [f"Tasks: {label}" for label in self.data["views"]["tasks"]]],
            ["sky", "Sky", SKY],
            ["general", "General", self.general],
        ])

    def test_a_stale_card_offers_prune_keep_and_open_and_a_fresh_card_neither_prune_nor_keep(self):
        self.assertEqual(self.data["stale"], ["element", "Task work/feature", ["Prune", "Keep", "Open task", "Copy task id"]])
        self.assertEqual(self.data["staleRan"], ["prune work/feature", "keep work/feature"])
        self.assertEqual(self.data["fresh"], ["element", "Task work/feature", ["Open task", "Copy task id"]])

    def test_the_element_items_act_on_the_clicked_element(self):
        self.assertEqual(self.data["ran"], {"tasks": ["work/feature"], "pins": ["task:work/feature"]})

    def test_a_refused_pin_keeps_its_menu_item_names_why_and_pins_nothing(self):
        why = "the id runs past 200 characters"
        self.assertEqual(self.data["refused"], ["Home pin", [["Pin to Home › This area", f"not possible, {why}"]]])
        self.assertEqual(self.data["toasts"], [["Not pinned", [f"Pin to Home is not possible: {why}."], False]])
        self.assertEqual(self.data["ran"]["pins"], ["task:work/feature"])

    def test_an_agent_scoped_palette_item_shows_only_on_its_own_agent(self):
        self.assertEqual(self.data["agent"], [["element", "Stage", ["Stage", "Copy name", "Priority"]], ["agents", "Agents", AGENTS_TAB], ["sky", "Sky", SKY], ["general", "General", self.general]])
        self.assertEqual(self.data["operator"], "agents")

    def test_the_face_menu_cycles_the_agent_s_priority_one_step_and_names_the_current_and_next_mode(self):
        self.assertEqual(len(self.data["agentHints"]), 1)
        self.assertTrue(self.data["agentHints"][0].startswith("Flexible → Normal"), self.data["agentHints"])
        self.assertEqual(self.data["priority"], ["Stage"])

    def test_audit_takes_the_stream_views_from_the_registry_and_controls_has_a_tab_of_its_own(self):
        self.assertEqual(self.data["audit"], [["stream", "Stream", STREAM_TAB], ["sky", "Sky", SKY], ["general", "General", self.general]])
        scope, title, items = self.data["rules"][0]
        self.assertEqual((scope, title), ("rules", "Controls"))
        self.assertEqual(items[:len(self.data["views"]["rules"])], [f"Controls: {label}" for label in self.data["views"]["rules"]])
        self.assertNotIn("Controls: Queue", items)
        self.assertEqual(items[-2:], ["Controls …", "Schedules …"])
        self.assertNotIn("›", json.dumps(self.data["palette"], ensure_ascii=False))

    def test_every_palette_item_has_a_scope_and_the_palette_still_lists_them_all(self):
        palette = self.data["palette"]
        self.assertLessEqual({scope for _, scope, _ in palette}, {"general", "sky", "agent", *TABS})
        self.assertEqual([label for label, scope, _ in palette if scope == "sky"], SKY)
        self.assertEqual([[label, key] for label, scope, key in palette if scope == "agent"], [["Docs", "s3"], ["Stage", "s2"]])
        self.assertEqual([key for _, scope, key in palette if scope != "agent"], [None] * (len(palette) - 2))
        self.assertEqual([label for label, scope, _ in palette if scope == "general"], self.general)
        self.assertEqual(self.data["paletteShown"], len(palette))

    def test_a_right_click_opens_the_menu_at_the_pointer_and_shift_or_a_handled_event_or_a_text_field_keep_the_native_one(self):
        mouse = self.data["mouse"]
        self.assertEqual((mouse["plain"]["prevented"], mouse["plain"]["at"]), (True, {"x": 12, "y": 34}))
        self.assertEqual(mouse["plain"]["sections"], self.data["task"])
        for case in ("shift", "handled", "field"):
            with self.subTest(case=case):
                self.assertEqual(mouse[case], {"prevented": False, "at": None, "sections": None})
        self.assertEqual(self.data["closed"], 1)

    def test_the_menu_key_and_shift_f10_open_the_menu_of_the_focused_element_at_its_rect(self):
        keys = self.data["keys"]
        opened = {"prevented": True, "at": {"x": 30, "y": 90}, "element": "Task work/feature"}
        self.assertEqual((keys["menu"], keys["shiftF10"]), (opened, opened))
        for case in ("f10", "ctrl", "field"):
            with self.subTest(case=case):
                self.assertEqual(keys[case], {"prevented": False, "at": None, "element": None})

    def test_a_selection_or_a_right_clicked_code_row_in_a_diff_makes_comment_the_first_item_of_the_menu(self):
        self.assertEqual(self.data["unselected"], ["element", "src/app.py", ["Copy path", "Open entry", "Copy id"]])
        self.assertEqual(self.data["row"]["sections"][0], ["element", "src/app.py", ["Comment", "Copy path", "Open entry", "Copy id"]])
        self.assertEqual(self.data["note"], ["Copy path", "Open entry", "Copy id"])
        selected = self.data["selected"]
        self.assertTrue(selected["prevented"])
        self.assertEqual(selected["sections"][0], ["element", "src/app.py", ["Comment", "Copy path", "Open entry", "Copy id"]])
        self.assertEqual(self.data["feedback"], ["src/app.py:7-7", "src/app.py:2-3"])

    def test_a_right_click_on_a_limit_line_of_the_hardware_chart_opens_the_plain_menu_without_a_limits_section(self):
        chart, mouse = self.data["chart"], self.data["chartMouse"]
        self.assertEqual(self.data["chartLine"], ["cpu", "hardware"])
        scopes = [scope for scope, _, _ in chart]
        self.assertEqual(scopes[-2:], ["sky", "general"], chart)
        self.assertEqual([scope for scope in scopes if scope.startswith("limits")], [], chart)
        self.assertEqual({title for _, title, _ in chart} & {"Limits", "Metric", "Lines", "Profile", "Matrix"}, set(), chart)
        self.assertEqual((mouse["prevented"], mouse["at"], mouse["sections"]), (True, {"x": 12, "y": 34}, chart))

    def test_a_choice_renders_as_a_radio_item_with_its_checked_state_and_an_action_as_a_plain_item_titled_by_its_hint(self):
        self.assertEqual(self.data["roles"], [["menuitemradio", "false", True], ["menuitem", None, True]])

    def test_the_shortcuts_sheet_names_the_context_menu_keys(self):
        keys = self.data["keysHelp"]
        self.assertEqual(keys["general"][:4], ["Ctrl+K or /", "?", "Esc", "Menu key or Shift+F10"])
        self.assertEqual(keys["gestures"][:2], ["Right-click", "Shift+right-click"])

    def test_a_menu_entry_with_a_shortcut_ends_in_its_key_and_one_without_ends_in_its_hint(self):
        menu = self.data["menuKeys"]
        self.assertEqual(menu["help"], ["kbd", "ctx-key", "?"])
        self.assertEqual(menu["home"], ["kbd", "ctx-key", "G H or 1"])
        self.assertEqual(menu["music"][:2], ["span", "muted"])


if __name__ == "__main__":
    unittest.main()
