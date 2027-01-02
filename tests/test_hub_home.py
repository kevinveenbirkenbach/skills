from __future__ import annotations

import json
import re
import subprocess
import unittest
from typing import ClassVar

from _home_support import HOME, PANELS, TAB_KIT, TEMPLATES, node
from hub_case import HubCase
from hub_support import NAV, template_files

REGISTRY_PROBE = """
const P = require(process.argv[1]);
P.panel("tasks/gantt", "Tasks: Gantt", "#tasks/gantt", (size) => `gantt ${size.w}x${size.h}`);
P.item("task", (id) => `Task ${id}`, "#tasks/list", (size, id) => (id === "work/live" ? `task ${id} ${size.w}` : null));
P.item("artifact", "Artifact", "#artifacts/orbit", (size, id) => id);
const odd = "branch:/repo\\u0000feature x";
const token = P.token(odd);
const gantt = P.lookup("panel", "tasks/gantt");
const live = P.lookup("task", "work/live");
const art = P.lookup("artifact", token);
console.log(JSON.stringify({
  gantt: [gantt.title, gantt.render({w: 6, h: 4})],
  live: [live.title, live.render({w: 3, h: 2})],
  gone: P.lookup("task", "work/deleted").render({w: 3, h: 2}),
  unknownPanel: P.lookup("panel", "nope"),
  unknownKind: P.lookup("nope", "x"),
  token: [token, P.ID.test(token), P.raw(token) === odd, art.render({w: 1, h: 1}) === odd, P.token("work/plain"), P.token("a_b"), P.raw(P.token("a_b")), P.token("y".repeat(400)), P.token("1763.5/radio:work/x:9")],
}));
"""
STORE_PROBE = """
const P = require(process.argv[1]);
const calls = [];
const listeners = [];
const pin = (id) => ({kind: "task", id, w: 1, h: 1});
const backend = {
  value: [{kind: "task", id: "work/a", w: 4, h: 3}, {kind: "task", id: "bad id", w: 1, h: 1}],
  get(path) { calls.push(["get", path]); return this.value; },
  update(path, change) { this.value = change(this.value); calls.push(["update", path, this.value.map((one) => one.id)]); return Promise.resolve(true); },
  set(path) { throw new Error(`${path} holds a list: use update()`); },
  on(path, listen) { calls.push(["on", path]); listeners.push(listen); },
};
const store = P.store(backend, "home.pins");
const seen = [];
store.watch((pins) => seen.push(pins.length));
listeners.forEach((listen) => listen([{kind: "task", id: "work/b", w: 2, h: 2}, "junk"]));
(async () => {
  const read = store.read();
  backend.value = [...backend.value, pin("work/other")];
  const wrote = await store.change((pins) => [...pins, pin("work/c")]);
  const refused = await store.change(() => Array.from({length: 65}, (_, index) => pin(`t${index}`))).then(() => "stored", (error) => error.message);
  backend.value = Array.from({length: 64}, (_, index) => pin(`t${index}`));
  backend.get = () => backend.value.slice(0, 63);
  const late = await store.change((pins) => [...pins, pin("work/late")]);
  const memory = P.memory();
  const heard = [];
  memory.on("home.pins", (value) => heard.push(value.length));
  await memory.update("home.pins", () => [1, 2]);
  const unknownPath = () => { throw new Error("unknown view path home.pins"); };
  const strict = P.store({get: unknownPath, update: unknownPath, on: unknownPath, error: () => "another browser kept changing home.pins; try again"}, "home.pins");
  const thrown = await strict.change(() => []).then(() => "stored", (error) => error.message);
  const unknown = [strict.read(), strict.watch(() => null), thrown, strict.error(), P.store(backend, "home.pins").error()];
  console.log(JSON.stringify({read: read.map((one) => one.id), wrote, refused, late: [late, backend.value.length, calls.at(-1)[2].includes("work/late")], calls: calls.slice(0, 4), seen,
    memory: [memory.get("home.pins").length, heard], unknown}));
})();
"""
START_PROBE = """
const N = require(process.argv[1]);
console.log(JSON.stringify({
  first: N.TABS[0], icon: N.ICONS.home,
  routes: [["", 0], ["", 1], ["#", 3], ["#home", 0], ["#home", 2], ["#tasks/gantt", 2], ["#stream", 5], ["#bogus", 1], ["", undefined]].map(([hash, pinned]) => N.route(hash, pinned)),
}));
"""
PAGE_PROBE = TAB_KIT + """
const server = hub([]);
const tab = page(server);
const {homePress, homeUnpin, homeView, Panels} = tab;
const ids = Object.fromEntries(["panel", "task", "message", "artifact", "agent", "ancestry", "metric", "nope"].map((kind) => [kind, Boolean(Panels.lookup(kind, kind === "panel" ? "stream" : "x"))]));
const panels = ["stream", "radio-log", "radio", "radio-device", "radio-speak", "agents/orbit", "agents/chord", "agents/swimlane", "agents/3d", "agents/tree", "agents/hierarchy", "agents/order",
  "artifacts/orbit", "artifacts/chord", "artifacts/swimlane", "artifacts/tree", "artifacts/3d", "artifacts/packages",
  "tasks/list", "tasks/board", "tasks/rasci", "tasks/gantt", "tasks/burn", "tasks/3d", "tasks/operator"].filter((id) => !Panels.lookup("panel", id));
(async () => {
  homePress("panel", "tasks/gantt", "Gantt");
  await settle();
  const one = keys(server.value);
  homePress("panel", "tasks/gantt", "Gantt");
  await settle();
  const none = server.value.length;
  homePress("panel", "agents/3d", "Agents: 3D");
  homePress("panel", "tasks/3d", "Tasks: 3D");
  await settle();
  const solid = keys(server.value);
  homeUnpin("panel:agents/3d");
  await settle();
  Array.from({length: 64}, (_, index) => homePress("task", `work/t${index}`, `t${index}`));
  await settle();
  const sent = tab.store.sent.length;
  homePress("task", "work/t64", "Task work/t64");
  await settle();
  const full = [server.value.length, tab.store.sent.length - sent];
  homeUnpin("task:work/t0");
  await settle();
  const after = server.value.length;
  server.hostile = true;
  const patches = server.patches;
  homeUnpin("task:work/t1");
  const optimistic = homeView.pins.length;
  await settle();
  console.log(JSON.stringify({ids, panels, one, none, solid, full, after, optimistic, reverted: homeView.pins.length, tries: server.patches - patches,
    fellBack: JSON.stringify(homeView.pins) === JSON.stringify(Panels.clean(server.value)), paths: [...new Set(tab.store.sent)], toasts: tab.toasts}));
})();
"""
RACE_PROBE = TAB_KIT + """
(async () => {
  const server = hub([]);
  const one = page(server);
  const other = page(server);
  one.homePress("panel", "tasks/gantt", "Gantt");
  other.homePress("task", "work/b", "Task work/b");
  await settle();
  const pinned = [keys(server.value), server.patches, keys(other.store.get("home.pins"))];
  const seed = Array.from({length: 63}, (_, index) => ({kind: "task", id: `work/s${index}`, w: 2, h: 1}));
  const crowded = hub(seed);
  const first = page(crowded);
  const late = page(crowded);
  first.homePress("task", "work/c", "Task work/c");
  late.homePress("task", "work/d", "Task work/d");
  await settle();
  const ids = keys(crowded.value);
  const stale = hub([{kind: "task", id: "work/a", w: 4, h: 3}, {kind: "task", id: "work/b", w: 4, h: 3}]);
  const mover = page(stale);
  const pinner = page(stale);
  pinner.homePress("task", "work/c", "Task work/c");
  mover.homeUnpin("task:work/a");
  await settle();
  console.log(JSON.stringify({pinned, full: [ids.length, ids.includes("task:work/c"), ids.includes("task:work/d"), late.toasts, first.toasts],
    unpinned: keys(stale.value), toasts: [...one.toasts, ...other.toasts, ...mover.toasts, ...pinner.toasts]}));
})();
"""
MESSAGE_PROBE = """
const fs = require("fs");
const vm = require("vm");
const [panelsFile, homeFile] = process.argv.slice(1);
const urls = [];
const answers = {1762999999: {events: [{id: "radio:abc", ts: 1763000000.5}], entries: []}, 1762999899: {events: [], entries: [{id: "transcript:9", ts: 1762999900}]}};
const fetch = async (url) => {
  urls.push(url);
  return {ok: true, json: async () => answers[new URL(url, "http://hub.invalid").searchParams.get("from")]};
};
const stream = {events: [], entries: [{id: "transcript:7", ts: 5}], key: "view=fuer-dich", busy: false};
const context = vm.createContext({fetch, stream, filter: {view: "fuer-dich", waiting: true}, ui: {}, labelOf: (key) => key, toast: () => null, emptyState: () => "wait",
  eventRow: (entry) => `row ${entry.id}`, h: (tag, attrs, child) => child, URL, console});
vm.runInContext(fs.readFileSync(panelsFile, "utf8"), context);
vm.runInContext(fs.readFileSync(homeFile, "utf8"), context);
const P = vm.runInContext("Panels", context);
const tile = (raw) => P.lookup("message", P.token(raw)).render({w: 4, h: 3});
const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
(async () => {
  const first = tile("1763000000.5/radio:abc");
  await settle();
  await settle();
  const found = tile("1763000000.5/radio:abc");
  tile("1762999900/radio:gone");
  await settle();
  await settle();
  const gone = tile("1762999900/radio:gone");
  const cached = tile("5/transcript:7");
  const broken = tile("nonsense");
  console.log(JSON.stringify({first, found, gone, cached, broken, urls, fetches: urls.length}));
})();
"""
LINK_PROBE = """
const fs = require("fs");
const vm = require("vm");
const [navFile, panelsFile, homeFile] = process.argv.slice(1);
const context = vm.createContext({labelOf: (key) => key, toast: () => null, tree: {data: null, model: null}, HumanAgents: {PREFIX: "person:"}, URLSearchParams, console});
[navFile, panelsFile].forEach((file) => vm.runInContext(fs.readFileSync(file, "utf8"), context));
vm.runInContext(`${fs.readFileSync(homeFile, "utf8")}
globalThis.probe = {homeLink, Panels, Nav};`, context);
const {homeLink, Panels, Nav} = context.probe;
const items = {task: "work/a", message: "1763000000.5/radio:abc", artifact: "branch:/repo\\u0000feature x", agent: "s1", ancestry: "/repo", person: "p1", metric: "hardware/0123456789abcdef"};
const canonical = (href) => {
  const route = Nav.route(href, 1);
  return Nav.hashOf(route.screen, route.view) === href.split("?")[0];
};
const link = (pin) => {
  const href = homeLink(pin);
  return {href, route: href === null ? null : Nav.route(href, 1), canonical: href === null ? null : canonical(href)};
};
const pinOf = (entry) => (entry.kind === Panels.PANEL ? {kind: entry.kind, id: entry.id, w: 6, h: 4} : {kind: entry.kind, id: Panels.token(items[entry.kind]), w: 4, h: 3});
const refused = [["panel", () => Panels.panel("x/y", "X", undefined, () => null)], ["item", () => Panels.item("x", "X", "rules/queue", () => null)], ["empty", () => Panels.panel("x/z", "X", "#", () => null)]]
  .map(([name, register]) => {
    try {
      register();
      return [name, null];
    } catch (error) {
      return [name, error.message];
    }
  });
console.log(JSON.stringify({
  registered: Panels.registered().map((entry) => ({...entry, ...link(pinOf(entry))})),
  guessed: canonical("#stream/queue"),
  refused,
  unknown: homeLink({kind: "nope", id: "x", w: 1, h: 1}),
}));
"""
OPEN_PROBE = """
const fs = require("fs");
const vm = require("vm");
const [panelsFile, homeFile] = process.argv.slice(1);
const calls = [];
const context = vm.createContext({
  labelOf: (key) => key, toast: () => null, ui: {screen: "artifacts"}, art: {repo: ""}, tree: {data: null, model: null, dom: null}, window: {setTimeout}, console,
  artSelect: (id) => calls.push(["artSelect", id]), drawArtifacts: () => calls.push(["drawArtifacts"]), taskSheet: (id) => calls.push(["taskSheet", id]),
  openAgent: (key, anchor) => calls.push(["openAgent", key, typeof anchor]), pickOf: (id) => () => id,
});
vm.runInContext(fs.readFileSync(panelsFile, "utf8"), context);
vm.runInContext(`${fs.readFileSync(homeFile, "utf8")}
globalThis.probe = {homeOpen, HOME_RETRY};`, context);
const {homeOpen, HOME_RETRY} = context.probe;
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
(async () => {
  ["nokind", ":x", "task:", "task:bad id", "nope:x", "artifact"].forEach((open) => homeOpen(open, "artifacts", 3));
  const refused = calls.splice(0);
  homeOpen("task:work/a", "tasks", 3);
  const elsewhere = calls.splice(0);
  context.ui.screen = "tasks";
  homeOpen("task:work/a", "tasks", 3);
  homeOpen("agent:name_3a_Stage", "tasks", 3);
  const direct = calls.splice(0);
  context.ui.screen = "artifacts";
  homeOpen("artifact:wt_3a_/r/w", "artifacts", 3);
  await wait(HOME_RETRY / 2);
  const waiting = calls.splice(0);
  context.tree.model = {byRef: new Map([["wt:/r/w", {id: "wt:/r/w", repo: "/r"}]])};
  await wait(HOME_RETRY * 2);
  const opened = [calls.splice(0), context.art.repo];
  context.tree.model = null;
  homeOpen("artifact:wt_3a_/r/w", "artifacts", 1);
  context.ui.screen = "stream";
  await wait(HOME_RETRY * 3);
  context.ui.screen = "artifacts";
  context.tree.model = {byRef: new Map()};
  homeOpen("artifact:wt_3a_/r/gone", "artifacts", 3);
  await wait(HOME_RETRY * 2);
  console.log(JSON.stringify({refused, elsewhere, direct, waiting, opened, left: calls}));
})();
"""
FLATTEN_PROBE = """
const fs = require("fs");
const vm = require("vm");
const [panelsFile, homeFile] = process.argv.slice(1);
const CLEAR = {position: "static", borderTopWidth: "0px", backgroundColor: "rgba(0, 0, 0, 0)", backgroundImage: "none"};
const BOX = {borderTopWidth: "1px", backgroundColor: "rgb(20, 20, 30)"};
const ABSOLUTE = {position: "absolute"};
class Box {
  constructor(name, size, look, attrs, children) {
    [this.offsetWidth, this.offsetHeight] = size;
    Object.assign(this, {name, look: {...CLEAR, ...look}, attrs, children, isConnected: true, classes: new Set(name.split(" "))});
    this.classList = {add: (...names) => names.forEach((one) => this.classes.add(one)), remove: (...names) => names.forEach((one) => this.classes.delete(one))};
  }
  get firstElementChild() { return this.children[0] || null; }
  getAttribute(name) { return name in this.attrs ? this.attrs[name] : null; }
  matches(selector) { return this.classes.has(selector.slice(1)); }
  all() { return this.children.flatMap((child) => [child, ...child.all()]); }
  querySelectorAll() { return this.all().filter((one) => one.classes.has("home-flat") || one.classes.has("home-chain")); }
}
const el = (name, size, look = {}, attrs = {}, ...children) => new Box(name, size, look, attrs, children);
const context = vm.createContext({ViewStore: null, labelOf: (key) => key, toast: () => {}, tree: {data: null, model: null}, console, getComputedStyle: (one) => one.look});
vm.runInContext(fs.readFileSync(panelsFile, "utf8"), context);
vm.runInContext(`${fs.readFileSync(homeFile, "utf8")}
globalThis.probe = {homeFlatten};`, context);
const {homeFlatten} = context.probe;
const marked = (body, name) => body.all().filter((one) => one.classes.has(name)).map((one) => one.name);
const flatten = (...children) => {
  const body = el("home-body", [400, 300], {}, {}, ...children);
  homeFlatten(body);
  homeFlatten(body);
  return {flat: marked(body, "home-flat"), chain: marked(body, "home-chain")};
};
const deck = (layer) => el("match-stack", [400, 300], {}, {}, el("match-deck", [400, 280], {}, {}, layer, el("card match-card front", [400, 256], BOX, {})));
console.log(JSON.stringify({
  absolute: flatten(deck(el("match-layer", [400, 256], {...BOX, ...ABSOLUTE}, {}))),
  hidden: flatten(deck(el("match-layer", [400, 256], BOX, {"aria-hidden": "true"}))),
  inFlow: flatten(deck(el("match-layer", [400, 256], BOX, {}))),
  short: flatten(el("match-stack", [400, 300], {}, {}, el("match-deck", [400, 100], {}, {}, el("match-layer", [400, 76], {...BOX, ...ABSOLUTE}, {"aria-hidden": "true"}), el("card match-card front", [400, 76], BOX, {})),
    el("match-actions", [400, 140], {}, {}), el("match-dots match-deck-dots", [400, 40], {}, {}))),
  overlay: flatten(el("wrap", [400, 300], {}, {}, el("overlay", [400, 300], ABSOLUTE, {}), el("box", [400, 240], BOX, {}))),
  badge: flatten(el("wrap", [400, 300], {}, {}, el("badge", [20, 20], {...BOX, ...ABSOLUTE}, {"aria-hidden": "true"}), el("box", [400, 280], BOX, {}))),
  legend: flatten(el("wrap", [400, 300], {}, {}, el("box", [400, 200], BOX, {}), el("legend", [400, 40], {}, {}))),
}));
"""


class TestHomeFlatten(unittest.TestCase):
    def test_the_box_pick_skips_absolutely_positioned_and_aria_hidden_layers_and_flattens_the_pile_wrapper(self):
        data = node(FLATTEN_PROBE, str(PANELS), str(HOME))
        pile = {"flat": ["match-deck"], "chain": ["match-stack"]}
        self.assertEqual(data["absolute"], pile)
        self.assertEqual(data["hidden"], pile)
        self.assertEqual(data["inFlow"], {"flat": ["match-layer"], "chain": ["match-stack", "match-deck"]})
        self.assertEqual(data["short"], pile)
        self.assertEqual(data["overlay"], {"flat": ["box"], "chain": ["wrap"]})
        self.assertEqual(data["badge"], {"flat": ["box"], "chain": ["wrap"]})
        self.assertEqual(data["legend"], {"flat": ["box"], "chain": ["wrap"]})


class TestHomeRegistry(unittest.TestCase):
    def test_the_registry_finds_panels_and_item_kinds_and_a_missing_item_renders_none(self):
        data = node(REGISTRY_PROBE, str(PANELS))
        self.assertEqual(data["gantt"], ["Tasks: Gantt", "gantt 6x4"])
        self.assertEqual(data["live"], ["Task work/live", "task work/live 3"])
        self.assertIsNone(data["gone"])
        self.assertIsNone(data["unknownPanel"])
        self.assertIsNone(data["unknownKind"])
        self.assertEqual(data["token"], ["branch_3a_/repo_0_feature_20_x", True, True, True, "work/plain", "a_5f_b", "a_b", None, "1763.5/radio_3a_work/x_3a_9"])

    @unittest.skipUnless((TEMPLATES / "view-store.js").exists(), "waits on 007: view-store.js is not on this branch yet")
    def test_pin_ids_follow_the_view_store_id_grammar(self):
        probe = 'const P = require(process.argv[1]); const V = require(process.argv[2]); const ids = ["work/a", "branch:/r\\u0000x y", "a_b", "1763.5/radio:w:9"]; console.log(JSON.stringify(ids.map((id) => [P.token(id), V.id(id)])));'
        done = subprocess.run(["node", "-e", probe, str(PANELS), str(TEMPLATES / "view-store.js")], capture_output=True, text=True, timeout=60, check=True)
        for mine, theirs in json.loads(done.stdout):
            self.assertEqual(mine, theirs)

    def test_the_store_changes_the_stored_pins_through_update_and_refuses_an_invalid_layout_before_the_backend(self):
        data = node(STORE_PROBE, str(PANELS))
        self.assertEqual(data["read"], ["work/a"])
        self.assertTrue(data["wrote"])
        self.assertEqual(data["calls"], [["on", "home.pins"], ["get", "home.pins"], ["get", "home.pins"], ["update", "home.pins", ["work/a", "work/other", "work/c"]]])
        self.assertEqual(data["refused"], "invalid layout")
        self.assertEqual(data["late"], [True, 64, False])
        self.assertEqual(data["unknown"], [[], False, "unknown view path home.pins", "another browser kept changing home.pins; try again", ""])
        self.assertEqual(data["seen"], [1])
        self.assertEqual(data["memory"], [2, [2]])


class TestHomeStart(unittest.TestCase):
    def test_home_is_the_first_tab_and_the_start_once_a_pin_exists_while_an_explicit_hash_wins(self):
        data = node(START_PROBE, str(NAV))
        self.assertEqual((data["first"], data["icon"]), (["home", "Home"], "bi-house-door"))
        stream = {"screen": "stream", "view": None, "redirect": None}
        home = {"screen": "home", "view": None, "redirect": None}
        self.assertEqual(data["routes"], [
            stream, {"screen": "home", "view": None, "redirect": "#home"}, {"screen": "home", "view": None, "redirect": "#home"}, home, home,
            {"screen": "tasks", "view": "gantt", "redirect": None}, stream, stream, stream,
        ])


class TestHomePage(unittest.TestCase):
    def test_the_page_registers_every_panel_and_item_kind_and_refuses_the_65th_pin_before_any_update(self):
        data = node(PAGE_PROBE, str(PANELS), str(HOME))
        self.assertEqual(data["ids"], {"panel": True, "task": True, "message": True, "artifact": True, "agent": True, "ancestry": True, "metric": True, "nope": False})
        self.assertEqual(data["panels"], [])
        self.assertEqual((data["one"], data["none"], data["solid"], data["full"], data["after"]), (["panel:tasks/gantt"], 0, ["panel:agents/3d"], [64, 0], 63))
        self.assertEqual(data["paths"], ["home.pins"])
        self.assertEqual(data["toasts"][:2], [
            ["One 3D tile at a time", "Home already holds Agents: 3D: unpin it before you pin Tasks: 3D.", False],
            ["Home is full", "At most 64 pins: unpin one before you pin Task work/t64.", False],
        ])

    def test_a_refused_update_falls_back_to_the_stored_pins_and_shows_the_store_error(self):
        data = node(PAGE_PROBE, str(PANELS), str(HOME))
        self.assertEqual((data["optimistic"], data["tries"], data["reverted"], data["fellBack"]), (62, 3, 63, True))
        self.assertEqual(data["toasts"][2:], [["Home not saved", "another browser kept changing home.pins; try again", False]])

    def test_two_stale_tabs_keep_both_pins_and_a_late_65th_pin_is_refused_visibly(self):
        data = node(RACE_PROBE, str(PANELS), str(HOME))
        both = ["panel:tasks/gantt", "task:work/b"]
        self.assertEqual(data["pinned"], [both, 3, both])
        self.assertEqual(data["full"], [64, True, False, [["Home is full", "At most 64 pins: unpin one before you pin Task work/d.", False]], []])
        self.assertEqual(data["unpinned"], ["task:work/b", "task:work/c"])
        self.assertEqual(data["toasts"], [])

    def test_every_data_panel_and_data_item_kind_in_the_templates_is_registered(self):
        home = HOME.read_text(encoding="utf-8")
        registered = set(re.findall(r'Panels\.panel\("([^"]+)"', home))
        kinds = set(re.findall(r'Panels\.item\("([^"]+)"', home))
        sources = "\n".join(path.read_text(encoding="utf-8") for _, path in template_files(TEMPLATES, ".js"))
        literal = set(re.findall(r'"data-panel": "([^"]+)"', sources))
        views = {"agents": ["orbit", "chord", "swimlane", "3d"], "artifacts": ["orbit", "chord", "swimlane", "3d"], "tasks": ["list", "board", "rasci", "gantt", "burn", "graph", "repos"]}
        dynamic = {f"{tab}/{view}" for tab in re.findall(r'"data-panel": `(\w+)/\$\{view\}`', sources) for view in views[tab]}
        used = set(re.findall(r'(?:"data-item"|item): `(\w+):', sources))
        marked = set(re.findall(r"\['[^']+', \"([^\"]+)\"\]", home))
        captured = set(re.findall(r'Panels\.capture\("([^"]+)"', home))
        made = set(re.findall(r'\{kind: "(\w+)", id, view[,}]', sources))
        self.assertEqual(marked, {"radio-log"})
        literal |= marked
        self.assertEqual(sorted(literal | dynamic), sorted(registered))
        self.assertIn('"data-panel": `resources-${kind}`', sources)
        self.assertEqual(captured, {"resources-hardware", "resources-tokens", "resources-combined"})
        self.assertFalse(captured & registered)
        self.assertEqual((made, sorted(used | made)), ({"metric"}, sorted(kinds)))


class TestHomeMessage(unittest.TestCase):
    def test_a_pinned_message_resolves_by_its_own_id_and_time_whatever_the_stream_shows(self):
        data = node(MESSAGE_PROBE, str(PANELS), str(HOME))
        self.assertEqual(data["first"], "wait")
        self.assertEqual(data["urls"], ["/api/events?from=1762999999&to=1763000002&after=0", "/api/events?from=1762999899&to=1762999901&after=0"])
        self.assertEqual((data["found"], data["gone"], data["cached"], data["broken"]), ("row radio:abc", None, "row transcript:7", None))
        self.assertEqual(len(data["urls"]), data["fetches"])


class TestHomeOpen(unittest.TestCase):
    PANEL_IDS = (
        "stream", "radio-log", "agents/orbit", "agents/chord", "agents/swimlane", "agents/3d", "agents/tree", "agents/hierarchy", "agents/order",
        "artifacts/orbit", "artifacts/chord", "artifacts/swimlane", "artifacts/tree", "artifacts/3d", "artifacts/packages",
        "tasks/list", "tasks/board", "tasks/rasci", "tasks/gantt", "tasks/burn", "tasks/3d", "tasks/operator", "stream/schedules",
        "resources-accounts", "resources-usage", "resources-github", "resources/machine", "resources/daily",
    )
    RESOURCE_PANELS = ("resources-accounts", "resources-usage", "resources-github")
    ITEMS: ClassVar[dict] = {
        "task": ("#tasks/list", "task:work/a", "tasks", "list"),
        "message": ("#stream", "message:1763000000.5/radio_3a_abc", "stream", None),
        "artifact": ("#artifacts/orbit", "artifact:branch_3a_/repo_0_feature_20_x", "artifacts", "orbit"),
        "agent": ("#agents/orbit", "agent:s1", "agents", "orbit"),
        "ancestry": ("#artifacts/tree", "ancestry:/repo", "artifacts", "tree"),
        "metric": ("#resources/overview", "metric:hardware/0123456789abcdef", "resources", "overview"),
    }

    def test_a_hash_may_name_a_pin_to_open_and_then_redirects_to_its_screen_without_it(self):
        hashes = ["#agents/orbit?open=agent:s1", "#stream/radio?open=x:y", "#tasks/operator?open=panel:tasks/operator", "#agents/orbit?other=1", "#resources?open=metric:hardware/x", "#?open=task:a"]
        probe = "const N = require(process.argv[1]); console.log(JSON.stringify(JSON.parse(process.argv[2]).map((hash) => N.route(hash, 1))));"
        done = subprocess.run(["node", "-e", probe, str(NAV), json.dumps(hashes)], capture_output=True, text=True, timeout=60, check=True)
        self.assertEqual(json.loads(done.stdout), [
            {"screen": "agents", "view": "orbit", "redirect": "#agents/orbit", "open": "agent:s1"},
            {"screen": "radio", "view": None, "redirect": "#radio", "open": "x:y"},
            {"screen": "inbox", "view": None, "redirect": "#tasks/operator", "open": "panel:tasks/operator"},
            {"screen": "agents", "view": "orbit", "redirect": None},
            {"screen": "resources", "view": "overview", "redirect": "#resources/overview", "open": "metric:hardware/x"},
            {"screen": "home", "view": None, "redirect": "#home", "open": "task:a"},
        ])

    def test_every_registered_widget_links_to_its_declared_canonical_origin_and_an_item_names_itself_to_open(self):
        data = node(LINK_PROBE, str(NAV), str(PANELS), str(HOME))
        found = {entry["id"] or entry["kind"]: entry for entry in data["registered"]}
        self.assertTrue(set(self.PANEL_IDS) <= set(found), sorted(found))
        for key, entry in found.items():
            with self.subTest(widget=key):
                self.assertTrue(entry["canonical"], entry)
                if entry["kind"] == "panel":
                    self.assertEqual(entry["href"], entry["origin"], entry)
        special = {"stream": ("stream", None), "radio-log": ("radio", None), "agents/order": ("agents", "hierarchy"), "tasks/operator": ("inbox", None), "tasks/match": ("match", None),
                   "stream/schedules": ("rules", "schedules"), "stream/queue": ("tasks", "queue"), "stream/audit": ("audit", None), **{panel: ("resources", "overview") for panel in self.RESOURCE_PANELS}}
        for panel in self.PANEL_IDS:
            with self.subTest(panel=panel):
                screen, view = special.get(panel, tuple(panel.split("/")))
                self.assertEqual((found[panel]["route"]["screen"], found[panel]["route"]["view"]), (screen, view), found[panel])
        self.assertEqual((found["stream/queue"]["href"], found["stream/queue"]["route"]["screen"]), ("#tasks/queue", "tasks"))
        self.assertEqual([found[panel]["route"]["open"] for panel in ("agents/order", "radio-device")], ["panel:agents/order", "panel:radio-device"])
        for panel in self.RESOURCE_PANELS:
            self.assertEqual((found[panel]["href"], found[panel]["route"]["open"]), (f"#resources/overview?open=panel:{panel}", f"panel:{panel}"))
        for kind, (hash_, key, screen, view) in self.ITEMS.items():
            with self.subTest(kind=kind):
                self.assertEqual({name: found[kind][name] for name in ("href", "route")}, {"href": f"{hash_}?open={key}", "route": {"screen": screen, "view": view, "redirect": hash_, "open": key}})
        self.assertFalse(data["guessed"])
        self.assertIsNone(data["unknown"])

    def test_a_widget_registered_without_an_origin_hash_is_refused(self):
        data = node(LINK_PROBE, str(NAV), str(PANELS), str(HOME))
        self.assertEqual(data["refused"], [["panel", "panel x/y declares no origin hash"], ["item", "item x declares no origin hash"], ["empty", "panel x/z declares no origin hash"]])

    def test_an_opened_item_waits_for_its_data_gives_up_on_a_gone_one_and_stops_once_another_screen_shows(self):
        data = node(OPEN_PROBE, str(PANELS), str(HOME))
        self.assertEqual((data["refused"], data["elsewhere"], data["waiting"], data["left"]), ([], [], [], []), data)
        self.assertEqual(data["direct"], [["taskSheet", "work/a"], ["openAgent", "name:Stage", "function"]])
        self.assertEqual(data["opened"], [[["drawArtifacts"], ["artSelect", "wt:/r/w"]], "/r"])


class TestHomeIndex(HubCase):
    def test_the_index_embeds_the_registry_the_home_page_and_its_styles(self):
        html = self.loaded()
        for name in ("panels.js", "page-home.js", "style-home.css"):
            with self.subTest(name=name):
                self.assertIn((TEMPLATES / name).read_text(encoding="utf-8").strip(), html)
        for glyph in ("bi-house-door", "bi-grip-vertical", "bi-arrow-down-right", "bi-arrows-angle-expand"):
            with self.subTest(glyph=glyph):
                self.assertIn(f'<symbol id="{glyph}"', html)
        self.assertNotIn('<symbol id="bi-star"', html)


if __name__ == "__main__":
    unittest.main()
