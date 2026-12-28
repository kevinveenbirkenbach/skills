from __future__ import annotations

import json
import re
import subprocess
import time
import unittest
from typing import ClassVar

from _home_support import HOME, PANELS, TAB_KIT, TEMPLATES, node
from hub_case import HubCase
from hub_support import (
    CORE_BRANCH,
    CORE_REPO,
    CORE_WORKTREE,
    LONG_BRANCH,
    LONG_REPO,
    LONG_TASK,
    LONG_VOLUME,
    LONG_WORKTREE,
    MERGED_BRANCH,
    long_repos,
    long_task,
)
from kvb_orchestrator.viewstore import SERIES_ID, SHOWN_LIMIT

DOM_KIT = """
const fs = require("fs");
const vm = require("vm");
const XHTML = "http://www.w3.org/1999/xhtml";
const parts = (selector) => selector.split(",").map((part) => {
  const found = /^\\s*([a-z]*)((?:\\[[^\\]]+\\])*)\\s*$/.exec(part);
  return {tag: found[1], attrs: [...found[2].matchAll(/\\[([\\w-]+)(?:="([^"]*)")?\\]/g)].map(([, name, value]) => [name, value])};
});
const matches = (node, selector) => parts(selector).some(({tag, attrs}) => (!tag || node.tagName === tag.toUpperCase()) && attrs.every(([name, value]) => node.attrs.has(name) && (value === undefined || node.attrs.get(name) === value)));
class El {
  constructor(tag, ns) { this.tagName = tag.toUpperCase(); this.namespaceURI = ns || XHTML; this.attrs = new Map(); this.children = []; this.parentNode = null; this.listeners = {}; this.style = {setProperty: () => null}; }
  setAttribute(name, value) { this.attrs.set(name, String(value)); }
  getAttribute(name) { return this.attrs.has(name) ? this.attrs.get(name) : null; }
  hasAttribute(name) { return this.attrs.has(name); }
  removeAttribute(name) { this.attrs.delete(name); }
  get classList() { const list = (this.getAttribute("class") || "").split(/\\s+/); return {contains: (name) => list.includes(name)}; }
  get isConnected() { let at = this; while (at.parentNode) { at = at.parentNode; } return at === document.body; }
  focus() { document.activeElement = this; }
  detach() {
    if (this.parentNode) {
      if (this.contains(document.activeElement)) { document.activeElement = document.body; }
      this.parentNode.children = this.parentNode.children.filter((child) => child !== this); this.parentNode = null;
    }
  }
  append(...nodes) { nodes.forEach((child) => { child.detach(); child.parentNode = this; this.children.push(child); }); }
  prepend(...nodes) { nodes.reverse().forEach((child) => { child.detach(); child.parentNode = this; this.children.unshift(child); }); }
  replaceChildren(...nodes) { [...this.children].forEach((child) => child.detach()); this.append(...nodes); }
  contains(node) { for (let at = node; at; at = at.parentNode) { if (at === this) { return true; } } return false; }
  all() { return this.children.flatMap((child) => [child, ...child.all()]); }
  querySelectorAll(selector) { return this.all().filter((child) => matches(child, selector)); }
  closest(selector) { for (let at = this; at; at = at.parentNode) { if (matches(at, selector)) { return at; } } return null; }
  addEventListener(name, listen) { (this.listeners[name] = this.listeners[name] || []).push(listen); }
}
const el = (tag, attrs, ...children) => {
  const made = new El(tag);
  Object.entries(attrs).forEach(([name, value]) => made.setAttribute(name, value));
  made.append(...children);
  return made;
};
const document = {createElement: (tag) => new El(tag), createElementNS: (ns, tag) => new El(tag, ns), body: null, activeElement: null};
document.body = new El("body");
document.activeElement = document.body;
const text = (value) => {
  const made = new El("#text");
  made.textContent = String(value);
  return made;
};
const h = (tag, attrs, ...children) => {
  const made = new El(tag);
  Object.entries(attrs || {}).filter(([name, value]) => name !== "on" && value !== null && value !== undefined && value !== false).forEach(([name, value]) => made.setAttribute(name, value));
  made.append(...children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false && child !== "").map((child) => (child instanceof El ? child : text(child))));
  return made;
};
const textOf = (node) => (node.tagName === "#TEXT" ? node.textContent : node.children.map(textOf).join(""));
const context = vm.createContext({document, MutationObserver: class { observe() {} }, console});
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), context);
const P = vm.runInContext("Panels", context);
"""
MARK_PROBE = DOM_KIT + """
const radio = el("section", {"aria-label": "Radio log"});
const kept = el("section", {"aria-label": "Radio log", "data-panel": "kept"});
const root = el("main", {}, radio, kept);
const mark = P.decorate(root, [['section[aria-label="Radio log"]', "radio-log"]]);
const first = [radio.getAttribute("data-panel"), kept.getAttribute("data-panel"), root.all().length];
const fresh = el("section", {"aria-label": "Radio log"});
root.append(fresh);
mark();
console.log(JSON.stringify({first, fresh: [fresh.getAttribute("data-panel"), root.all().length],
  targets: [P.targetOf(el("li", {"data-item": "task:work/a"})), P.targetOf(el("li", {"data-item": "nokind"})), P.targetOf(el("div", {"data-panel": "tasks/list"}))]}));
"""
VIEW_PROBE = """
const P = require(process.argv[1]);
const view = {chart: "hardware", tokens: "interval", shown: ["host:CPU"]};
const pin = {kind: "metric", id: "hardware/x", w: 4, h: 3, view};
P.item("metric", (id, seen) => `Metric ${id} ${seen ? seen.shown.join() : "none"}`, "#resources/overview", (size, id, seen) => (seen ? `${id} ${size.w} ${seen.chart}` : null));
const added = P.add([], "metric", "hardware/x", view);
const looked = P.lookup("metric", "hardware/x", view);
const bare = P.lookup("metric", "hardware/x");
console.log(JSON.stringify({
  valid: [P.validLayout([pin]), P.validLayout([{...pin, view: []}]), P.validLayout([{...pin, view: "x"}]), P.validLayout([{...pin, view: null}]), P.validLayout([{...pin, extra: 1}])],
  cleaned: P.clean([pin, {...pin, id: "hardware/y", view: [1]}]),
  added: [added.pins, P.add([], "task", "work/a").pins, P.add([], "task", "work/a", "x").pins],
  resized: P.resizeKey(added.pins, "metric:hardware/x", 6, 5),
  lookup: [looked.title, looked.render({w: 4, h: 3}), bare.title, bare.render({w: 1, h: 1})],
  digest: [P.digest("host:CPU") === P.digest("host:CPU"), P.digest("host:CPU") === P.digest("host:RAM"), /^[0-9a-f]{16}$/.test(P.digest("")), P.ID.test(`hardware/${P.digest("x")}`)],
}));
"""
CAPTURE_PROBE = DOM_KIT + """
let selection = null;
P.capture("resources-hardware", () => ({kind: "metric", id: selection === null ? "hardware/all" : "hardware/cpu", view: {chart: "hardware", tokens: "interval", shown: selection}}));
const chart = el("section", {"data-panel": "resources-hardware"});
const before = P.targetOf(chart);
selection = ["host:CPU"];
console.log(JSON.stringify({before, target: P.targetOf(chart), loose: P.targetOf(el("section", {"data-panel": "resources-unknown"}))}));
"""
METRIC_PROBE = """
const fs = require("fs");
const vm = require("vm");
const [panelsFile, resourcesFile, homeFile] = process.argv.slice(1);
const Resources = require(require("path").join(require("path").dirname(resourcesFile), "resources.js"));
const context = vm.createContext({ViewStore: {get: () => ({tokens: "accumulated"}), update: () => Promise.resolve(true), on: () => null}, labelOf: (key) => key, toast: () => null, Resources, console});
vm.runInContext(fs.readFileSync(panelsFile, "utf8"), context);
vm.runInContext(`${fs.readFileSync(resourcesFile, "utf8")}\\n${fs.readFileSync(homeFile, "utf8")}\\nglobalThis.probe = {resourcePin, resourceView, Panels};`, context);
const {resourcePin, resourceView, Panels} = context.probe;
const empty = resourcePin("tokens");
resourceView.series.hardware = {ids: ["host:RAM", "host:CPU", "disk:/"], shown: ["host:CPU"], tokens: "accumulated"};
resourceView.series.tokens = {ids: ["agent:Skills", "agent:Stage"], shown: ["agent:Stage", "agent:Skills"], tokens: "accumulated"};
resourceView.series.combined = {ids: ["host:CPU", "agent:Skills", "burn:done"], shown: ["host:CPU", "burn:done"], tokens: "interval"};
const pins = ["hardware", "tokens", "combined"].map(resourcePin);
resourceView.series.hardware = {ids: ["host:RAM", "host:CPU", "disk:/"], shown: ["host:RAM", "host:CPU", "disk:/"], tokens: "interval"};
const all = resourcePin("hardware");
const titles = [...pins, all, empty].map((pin) => Panels.lookup(pin.kind, pin.id, pin.view).title);
const four = Panels.lookup("metric", "x", {chart: "tokens", tokens: "interval", shown: ["agent:a", "agent:b", "agent:c", "agent:d"]}).title;
const broken = [Panels.lookup("metric", "x").title, Panels.lookup("metric", "x", {chart: "disks", shown: null}).render({w: 1, h: 1})];
const limit = Number(process.argv[4]);
const agents = (count) => Array.from({length: count}, (_, index) => `agent:a${String(index).padStart(3, "0")}`);
const selected = (count, off) => {
  resourceView.series.tokens = {ids: agents(count), shown: agents(count).slice(off), tokens: "interval"};
  const pin = resourcePin("tokens");
  return [pin.view.shown === null ? null : pin.view.shown.length, pin.refused || null, pin.id.split("/").length];
};
const limits = [selected(limit + 1, 1), selected(limit + 2, 1), selected(limit + 2, 0), selected(limit + 2, limit + 2)];
console.log(JSON.stringify({empty, pins, all, titles, four, broken, limits, digests: [Panels.digest("host:CPU"), Panels.digest("burn:done\\nhost:CPU")]}));
"""
PRESS_PROBE = TAB_KIT + """
const server = hub([]);
const tab = page(server);
const view = {chart: "hardware", tokens: "interval", shown: ["host:CPU"]};
(async () => {
  tab.homePress("metric", "hardware/abc", "Hardware: CPU", view);
  await settle();
  const stored = clone(server.value);
  tab.homePress("metric", "hardware/abc", "Hardware: CPU", view);
  await settle();
  console.log(JSON.stringify({stored, after: server.value, pins: tab.homeView.pins}));
})();
"""
REFUSED_PROBE = DOM_KIT + """
let over = true;
P.capture("resources-tokens", () => (over ? {kind: "metric", id: "tokens/interval/x", view: {chart: "tokens"}, refused: "too many series"} : {kind: "metric", id: "tokens/interval/y", view: {chart: "tokens"}}));
const chart = el("section", {"data-panel": "resources-tokens"});
const refused = P.targetOf(chart);
over = false;
console.log(JSON.stringify({refused, freed: P.targetOf(chart), long: P.targetOf(el("li", {"data-item": `artifact:wt:/${"p".repeat(300)}`})), pins: P.add([], "metric", "tokens/interval/y", {chart: "tokens"}).pins}));
"""
TREE_PROBE = DOM_KIT + """
const [, artifactsFile, treeFile, homeFile, dataFile] = process.argv.slice(1);
Object.assign(context, {
  h, icon: () => text(""), named: (label, hint) => ({title: hint || label, "aria-label": label}), iconBtn: (name, label, cls, run, hint) => h("button", {"aria-label": label, title: hint}),
  counter: (value) => text(value), emptyState: (title, words) => h("div", {class: "empty", "data-title": title}, words), branchAncestry: () => null, gateChips: () => h("span", {class: "gates"}), gateExplain: () => null,
  flowLine: () => null, flowDetails: () => null, flowEdges: () => [], copyButton: () => null, face: () => null, person: (name) => text(name), agentLink: (name) => text(name), status: (value) => text(value), pill: (words) => text(words),
  workChips: () => null, popupHead: (glyph, label) => h("h2", {class: "panel-title"}, label), meta: (rows) => h("dl", {}, rows.map(([key, value]) => h("div", {"data-key": key}, value === null || value === undefined ? "" : value))),
  WORK_CHIPS: {}, clock: {format: () => "c"}, stampOf: (t) => t, nowSeconds: () => 1763000000, labelOf: (key) => key, toast: () => null,
  BranchLights: {lights: () => [], worktreeLight: () => null, combined: () => []}, lightCell: () => null, RepoLinks: {ordered: (repos) => repos.map((repo) => ({repo, depth: 0, fork: null})), forks: () => new Map()},
  tree: {data: JSON.parse(fs.readFileSync(dataFile, "utf8")), model: null, busy: false, q: "", open: new Set(), dom: null},
});
vm.runInContext(`${[artifactsFile, treeFile, homeFile].map((file) => fs.readFileSync(file, "utf8")).join("\\n")}
tree.model = artifactModel(tree.data);
homeView.fetched.tree = Date.now();
globalThis.probe = {treeCards};`, context);
const {treeCards} = context.probe;
const tree = context.tree;
const flat = (nodes) => nodes.filter((node) => node instanceof El).flatMap((node) => [node, ...node.all()]);
const deletes = (nodes) => flat(nodes).filter((node) => node.getAttribute("aria-label") === "Delete").length;
const rows = flat(treeCards("", false).nodes).filter((node) => node.hasAttribute("data-item"));
const pinned = rows.map((row) => {
  const target = P.targetOf(row);
  const entry = target.id ? P.lookup(target.kind, target.id) : null;
  const shown = entry ? entry.render({w: 4, h: 3}) : null;
  const head = shown ? shown.all().find((node) => node.classList.contains("panel-title")) : null;
  const path = shown ? shown.all().find((node) => node.getAttribute("data-key") === "Path" || node.getAttribute("data-key") === "Ref") : null;
  return {id: target.id, refused: target.refused || null, title: entry ? entry.title : null, label: head ? textOf(head) : null, path: path ? textOf(path) : null, deletes: shown ? deletes([shown]) : null};
});
const home = P.lookup("panel", "artifacts/tree").render({w: 6, h: 4});
const glance = [deletes(treeCards("", false).nodes), deletes(treeCards("", true).nodes), deletes([home])];
const digested = pinned.map((entry) => entry.id).filter((id) => /_23_/.test(id || ""));
const kept = tree.data;
tree.data = {...kept, repos: [], tasks: [], cleanups: []};
const empty = [treeCards("", true).nodes[0].getAttribute("data-title"), treeCards("zz", false).nodes[0].getAttribute("data-title"), textOf(P.lookup("panel", "artifacts/tree").render({w: 6, h: 4}).children[0])];
tree.data = kept;
tree.model = context.artifactModel({...kept, repos: [], tasks: []});
const gone = digested.map((id) => [P.lookup("artifact", id).render({w: 4, h: 3}), P.lookup("artifact", id).title]);
console.log(JSON.stringify({pinned, glance, empty, gone}));
"""


def escaped(raw: str) -> str:
    return re.sub(r"[^A-Za-z0-9./-]", lambda found: f"_{ord(found.group()):x}_", raw)


class TestHomeMarks(unittest.TestCase):
    def test_decorate_tags_only_untagged_marks_adds_no_element_and_tags_a_redrawn_one(self):
        data = node(MARK_PROBE, str(PANELS))
        self.assertEqual((data["first"], data["fresh"]), (["radio-log", "kept", 2], ["radio-log", 3]))
        self.assertEqual(data["targets"], [{"kind": "task", "id": "work/a"}, None, {"kind": "panel", "id": "tasks/list"}])


class TestHomeBookmarks(unittest.TestCase):
    VIEW: ClassVar[dict] = {"chart": "hardware", "tokens": "interval", "shown": ["host:CPU"]}

    def test_a_pin_may_carry_a_plain_view_that_cleaning_adding_resizing_and_the_registry_keep(self):
        data = node(VIEW_PROBE, str(PANELS))
        pin = {"kind": "metric", "id": "hardware/x", "w": 4, "h": 3, "view": self.VIEW}
        self.assertEqual(data["valid"], [True, False, False, False, False])
        self.assertEqual(data["cleaned"], [pin])
        self.assertEqual(data["added"], [[pin], [{"kind": "task", "id": "work/a", "w": 4, "h": 3}], [{"kind": "task", "id": "work/a", "w": 4, "h": 3}]])
        self.assertEqual(data["resized"], [{**pin, "w": 6, "h": 5}])
        self.assertEqual(data["lookup"], ["Metric hardware/x host:CPU", "hardware/x 4 hardware", "Metric hardware/x none", None])
        self.assertEqual(data["digest"], [True, False, True, True])

    def test_a_captured_panel_targets_the_pin_its_capture_makes_now_with_its_view(self):
        data = node(CAPTURE_PROBE, str(PANELS))
        self.assertEqual(data["before"], {"kind": "metric", "id": "hardware/all", "view": {**self.VIEW, "shown": None}})
        self.assertEqual(data["target"], {"kind": "metric", "id": "hardware/cpu", "view": self.VIEW})
        self.assertEqual(data["loose"], {"kind": "panel", "id": "resources-unknown"})

    def test_a_chart_pin_takes_the_series_switched_on_now_so_another_selection_is_another_pin(self):
        data = node(METRIC_PROBE, str(PANELS), str(TEMPLATES / "page-resources.js"), str(HOME))
        cpu, mixed = data["digests"]
        self.assertEqual(data["empty"], {"kind": "metric", "id": "tokens/accumulated/all", "view": {"chart": "tokens", "tokens": "accumulated", "shown": None}})
        self.assertEqual(data["pins"], [
            {"kind": "metric", "id": f"hardware/{cpu}", "view": self.VIEW},
            {"kind": "metric", "id": "tokens/accumulated/all", "view": {"chart": "tokens", "tokens": "accumulated", "shown": None}},
            {"kind": "metric", "id": f"combined/interval/{mixed}", "view": {"chart": "combined", "tokens": "interval", "shown": ["burn:done", "host:CPU"]}},
        ])
        self.assertEqual(data["all"], {"kind": "metric", "id": "hardware/all", "view": {"chart": "hardware", "tokens": "interval", "shown": None}})
        self.assertEqual(data["titles"], ["Hardware: CPU", "Tokens (accumulated): all series", "Combined: done, CPU", "Hardware: all series", "Tokens (accumulated): all series"])
        self.assertEqual((data["four"], data["broken"]), ("Tokens: 4 series", ["Metric", None]))

    def test_pinning_a_metric_stores_its_view_with_the_pin_and_pinning_again_unpins_it(self):
        data = node(PRESS_PROBE, str(PANELS), str(HOME))
        pin = {"kind": "metric", "id": "hardware/abc", "w": 4, "h": 3, "view": self.VIEW}
        self.assertEqual((data["stored"], data["after"], data["pins"]), ([pin], [], []))

    def test_a_chart_pin_refuses_a_selection_past_the_view_stores_series_limit_and_names_why(self):
        data = node(METRIC_PROBE, str(PANELS), str(TEMPLATES / "page-resources.js"), str(HOME), str(SHOWN_LIMIT))
        why = f"more than {SHOWN_LIMIT} series are switched on: switch some off, or all of them on"
        self.assertEqual(data["limits"], [[SHOWN_LIMIT, None, 3], [SHOWN_LIMIT + 1, why, 3], [None, None, 3], [0, None, 3]])

    def test_a_refused_capture_or_an_overlong_id_names_its_reason_and_a_freed_one_adds_its_pin(self):
        data = node(REFUSED_PROBE, str(PANELS))
        self.assertEqual(data["refused"], {"kind": "metric", "id": "tokens/interval/x", "view": {"chart": "tokens"}, "refused": "too many series"})
        self.assertEqual(data["freed"], {"kind": "metric", "id": "tokens/interval/y", "view": {"chart": "tokens"}})
        self.assertEqual(data["long"], {"kind": "artifact", "id": None, "refused": "the id runs past 200 characters"})
        self.assertEqual(data["pins"], [{"kind": "metric", "id": "tokens/interval/y", "w": 4, "h": 3, "view": {"chart": "tokens"}}])

    def test_the_client_pin_id_grammar_is_the_hubs(self):
        done = subprocess.run(["node", "-e", "console.log(JSON.stringify(require(process.argv[1]).ID.source))", str(PANELS)], capture_output=True, text=True, timeout=60, check=True)
        self.assertEqual(json.loads(done.stdout), f"^{SERIES_ID.pattern}$")


class TestHomeTree(HubCase):
    def served_tree(self) -> str:
        scanned = {"generated_at": "2026-11-14T12:00:00+00:00", "delete_ready": False, "delete_reason": "Secret Service locked", "repos": long_repos()}
        self.tree_file.write_text(json.dumps(scanned), encoding="utf-8")
        self.write_local_plan(scanned, {MERGED_BRANCH: {"skip": None, "actions": ["local-branch"]}})
        self.write_council({"rasci.json": {LONG_TASK: long_task(time.time())}})
        status, _, body = self.get("/api/tree")
        self.assertEqual(status, 200, body[:300])
        served = self.outside / "served-tree.json"
        served.write_bytes(body)
        return str(served)

    def test_every_tree_row_on_paths_of_real_length_pins_shows_that_one_element_on_home_and_turns_gone(self):
        data = node(TREE_PROBE, str(PANELS), str(TEMPLATES / "page-artifacts.js"), str(TEMPLATES / "page-tree.js"), str(HOME), self.served_tree())
        rows = [
            (f"repo:{CORE_REPO}", "github.com/infinito-nexus/core", CORE_REPO),
            (f"branch:{CORE_REPO}\0{CORE_BRANCH}", CORE_BRANCH, None),
            (f"wt:{CORE_WORKTREE}", CORE_BRANCH, CORE_WORKTREE),
            (f"repo:{LONG_REPO}", "github.com/operator-example-01/skills", LONG_REPO),
            (f"branch:{LONG_REPO}\0{LONG_BRANCH}", LONG_BRANCH, None),
            (f"wt:{LONG_WORKTREE}", LONG_BRANCH, LONG_WORKTREE),
            (f"artefact:wt:{LONG_WORKTREE}\0{LONG_TASK}\0{LONG_VOLUME}", LONG_VOLUME.split(":", 1)[1], LONG_VOLUME),
            (f"branch:{LONG_REPO}\0{MERGED_BRANCH}", MERGED_BRANCH, None),
        ]
        self.assertEqual(len(data["pinned"]), len(rows), data["pinned"])
        digested = []
        for found, (raw, label, path) in zip(data["pinned"], rows, strict=True):
            with self.subTest(row=raw):
                self.assertEqual((found["refused"], found["title"], found["label"], found["path"], found["deletes"]), (None, f"Artifact {raw.replace(chr(0), ' ')}", label, path, 0), found)
                self.assertTrue(SERIES_ID.fullmatch(found["id"]), found)
                if len(escaped(raw)) <= 200:
                    self.assertEqual(found["id"], escaped(raw))
                else:
                    self.assertRegex(found["id"], rf"^{raw.split(':', 1)[0]}_23_[0-9a-f]{{16}}$")
                    digested.append(found["id"].split("_23_")[0])
        self.assertEqual(digested, ["wt", "artefact"])
        self.assertEqual(data["glance"], [1, 0, 0])
        self.assertEqual(data["empty"], ["No repository", "Nothing found", "pkgmgr names no repository."])
        self.assertEqual([gone[0] for gone in data["gone"]], [None, None])
        for gone, kind in zip(data["gone"], digested, strict=True):
            self.assertRegex(gone[1], rf"^Artifact {kind}#[0-9a-f]{{16}}$")


if __name__ == "__main__":
    unittest.main()
