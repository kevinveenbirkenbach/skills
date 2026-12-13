from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB

TEMPLATES = HUB / "templates"
FILES = ("panels.js", "nav.js", "glossary.js", "ancestry.js", "branchlights.js", "page-tree.js", "page-cleanup.js", "page-ancestry.js", "page-home.js", "page-context.js")
REPO = "/r/inventory"
PIN = f"ancestry:{REPO}"
PIN_LABEL = "Pin to Home › Branch graph"
UNPIN_LABEL = "Unpin from Home › Branch graph"
DRAGGED = ["parents", "add", "--repo", REPO, "--branch", "hotfix/c", "--parent", "feature/a"]
PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const [files, data] = process.argv.slice(1).map((arg) => JSON.parse(arg));
class El {
  constructor(tag, attrs) {
    Object.assign(this, {tagName: tag.toUpperCase(), attrs: {}, listeners: {}, children: [], parentElement: null, style: {setProperty: () => null}});
    for (const [key, value] of Object.entries(attrs || {})) {
      if (key === "on") {
        Object.assign(this.listeners, value);
      } else if (value !== null && value !== undefined && value !== false) {
        this.attrs[key] = value === true ? "" : String(value);
      }
    }
  }
  append(...kids) {
    for (const kid of kids.flat(Infinity).filter((one) => one !== null && one !== undefined && one !== false)) {
      if (kid instanceof El) {
        kid.parentElement = this;
      }
      this.children.push(kid);
    }
  }
  addEventListener(name, run) { this.listeners[name] = run; }
  getAttribute(name) { return Object.hasOwn(this.attrs, name) ? this.attrs[name] : null; }
  hasAttribute(name) { return Object.hasOwn(this.attrs, name); }
  setAttribute(name, value) { this.attrs[name] = String(value); }
  matches(selector) {
    return selector.split(",").map((part) => /^([\w-]*)(?:\[([\w-]+)\])?$/.exec(part.trim())).some((found) => Boolean(found) && (!found[1] || this.tagName === found[1].toUpperCase()) && (!found[2] || this.hasAttribute(found[2])));
  }
  closest(selector) { return this.matches(selector) ? this : this.parentElement && this.parentElement.closest(selector); }
  all() { return this.children.filter((kid) => kid instanceof El).flatMap((kid) => [kid, ...kid.all()]); }
  get dataset() { return Object.fromEntries(Object.entries(this.attrs).filter(([name]) => name.startsWith("data-")).map(([name, value]) => [name.slice(5), value])); }
  get textContent() { return this.children.map((kid) => (kid instanceof El ? kid.textContent : String(kid))).join(""); }
  get isConnected() { return true; }
  get cls() { return String(this.attrs.class || "").split(/\s+/).filter(Boolean); }
}
const h = (tag, attrs, ...kids) => {
  const node = new El(tag, attrs);
  node.append(...kids);
  return node;
};
const listeners = {};
const context = vm.createContext({
  console, h, s: h, El, named: (label, hint) => ({title: hint || label, "aria-label": label}), icon: (name) => h("svg", {"data-icon": name}),
  revealed: (text) => String(text), revealedLines: (text) => String(text), artifactRef: (id) => id, fixed: (value) => value.toFixed(1), short: (text) => text,
  iconBtn: (name, label) => h("button", {"aria-label": label}), counter: (value) => h("span", {class: "count"}, String(value)), pill: (words) => h("span", {class: "pill"}, words),
  status: (value) => value, copyButton: () => h("button", {class: "copy"}), flowLine: () => null, agentLink: (name) => h("a", {}, name), WORK_CHIPS: {}, ARTEFACT_ICONS: {},
  whyOff: () => ({root: null, set: () => null}), toast: () => null, sendJson: () => null, fail: () => [], labelOf: (key) => key, paletteItems: () => [],
  drawArtifacts: () => null, artSelect: () => null, emptyState: (title) => h("div", {class: "empty"}, title),
  RepoLinks: {ordered: (repos) => repos.map((repo) => ({repo, depth: 0, fork: null}))}, tree: {data, open: new Set(), model: null}, ui: {screen: "artifacts"},
  state: {inbox: [], graph: {nodes: []}, tasks: []}, hit: null,
  document: {addEventListener: (name, run) => { listeners[name] = run; }, elementFromPoint: () => context.hit, querySelectorAll: () => []},
});
vm.runInContext(`${files.map((file) => fs.readFileSync(file, "utf8")).join("\n")}
globalThis.probe = {treeCards, ctxSections, homeView, homePins, Panels, gateStage};`, context);
const {treeCards, ctxSections, homeView, homePins, Panels, gateStage} = context.probe;
const pinKeys = () => homePins().map((pin) => Panels.keyOf(pin));
const graphOf = (frame) => {
  const svg = frame ? frame.all().find((node) => node.tagName === "SVG" && node.cls.includes("ancestry")) : null;
  const nodes = svg ? svg.all().filter((node) => node.cls.includes("ancestry-node")) : [];
  const y = (node) => Number(/translate\([^ ]+ ([^)]+)\)/.exec(node.attrs.transform)[1]);
  return {
    item: frame ? frame.attrs["data-item"] : null, svg: svg ? svg.attrs.class : null, nodes,
    generations: Object.fromEntries(nodes.map((node) => [node.attrs["data-branch"], Number(node.attrs["data-generation"])])),
    ys: Object.fromEntries(nodes.map((node) => [node.attrs["data-branch"], y(node)])),
    edges: svg ? svg.all().filter((node) => node.cls.includes("ancestry-edge")).map((node) => [node.attrs["data-parent"], node.attrs["data-child"], node.cls.filter((name) => name !== "ancestry-edge")]).sort() : [],
  };
};
(async () => {
  const out = {};
  const [card] = treeCards("", false, "repos").nodes;
  out.card = {ancestry: card.attrs["data-ancestry"] || null, graphs: card.all().filter((node) => node.cls.some((name) => name.startsWith("ancestry"))).length};
  const target = card.all().find((node) => node.tagName === "STRONG" && node.textContent === "master");
  const menu = () => {
    const element = ctxSections(target).find((section) => section.scope === "element");
    return element ? element.items.filter((item) => item.label.endsWith("› Branch graph")) : [];
  };
  const first = menu();
  out.before = {labels: first.map((item) => item.label), pins: pinKeys()};
  first.forEach((item) => item.run());
  for (let tick = 0; tick < 8; tick += 1) {
    await null;
  }
  out.after = {labels: menu().map((item) => item.label), pins: pinKeys()};
  const entry = Panels.lookup("ancestry", Panels.token(data.repos[0].path));
  homeView.fetched.tree = Date.now();
  const tile = graphOf(entry.render({w: 4, h: 3}));
  out.tile = {title: entry.title, item: tile.item, svg: tile.svg, generations: tile.generations, ys: tile.ys, edges: tile.edges, head: homeView.heads.get(Panels.token(data.repos[0].path)) || null};
  const node = (branch) => tile.nodes.find((found) => found.attrs["data-branch"] === branch);
  node("hotfix/c").listeners.pointerdown({button: 0, clientX: 10, clientY: 10});
  context.hit = node("feature/a");
  listeners.pointerup({clientX: 180, clientY: 10});
  out.staged = gateStage.items.map((item) => item.argv);
  const again = graphOf(entry.render({w: 4, h: 3}));
  const head = homeView.heads.get(Panels.token(data.repos[0].path));
  out.dragged = {
    pending: again.edges.filter(([, , names]) => names.includes("pending")).map(([parent, child]) => [parent, child]),
    apply: head ? head.all().filter((found) => found.attrs["aria-label"] === "Apply").length : 0,
    count: head ? head.all().filter((found) => found.cls.includes("count")).map((found) => found.textContent) : [],
  };
  console.log(JSON.stringify(out));
})().catch((error) => {
  console.error(error && error.stack || error);
  process.exit(1);
});
"""


def branch(name: str, **extra: object) -> dict:
    """Args:
        name: the branch name.
        extra: fields that differ from a plain unmerged branch.

    Returns:
        One branch of the tree file.
    """
    return {"name": name, "head": "0123456789abcdef0123", "upstream": f"origin/{name}", "ahead": 0, "behind": 0, "gone": False, "state": "unmerged", "worktrees": [], **extra}


DATA = {
    "delete_ready": True, "cleanups": [], "tasks": [],
    "repos": [{"name": "example.org/me/inventory", "path": REPO, "detached": [], "branches": [branch("master", state="protected"), branch("feature/a"), branch("feature/b"), branch("hotfix/c")]}],
    "gates": {REPO: {
        "feature/a": {"resolved": {}, "rules": {}, "parents": [{"parent": "master", "source": "derived"}]},
        "feature/b": {"resolved": {}, "rules": {}, "parents": [{"parent": "master", "source": "recorded"}, {"parent": "feature/a", "source": "recorded"}]},
    }},
}


def run(swapped: dict[str, Path] | None = None) -> dict:
    """Args:
        swapped: template name to the path of a mutated copy that replaces it.

    Returns:
        What PROBE prints for the templates.
    """
    files = [str((swapped or {}).get(name, TEMPLATES / name)) for name in FILES]
    done = subprocess.run(["node", "-e", PROBE, json.dumps(files), json.dumps(DATA)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


def mutated(name: str, old: str, new: str, folder: str) -> dict[str, Path]:
    """Args:
        name: a template name.
        old: a text it holds.
        new: what replaces old.
        folder: where the copy goes.

    Returns:
        {name: the copy with old replaced}.
    """
    source = (TEMPLATES / name).read_text(encoding="utf-8")
    assert old in source, old
    copy = Path(folder) / name
    copy.write_text(source.replace(old, new), encoding="utf-8")
    return {name: copy}


@unittest.skipUnless(shutil.which("node"), "no node")
class TestTreeGraphPin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = run()

    def test_the_tree_card_stays_rows_only_and_names_its_repository_for_the_menu(self):
        self.assertEqual(self.found["card"], {"ancestry": REPO, "graphs": 0})

    def test_the_tree_menu_holds_one_entry_that_pins_the_branch_graph_to_home(self):
        self.assertEqual(self.found["before"], {"labels": [PIN_LABEL], "pins": []})
        self.assertEqual(self.found["after"], {"labels": [UNPIN_LABEL], "pins": [PIN]})

    def test_the_pinned_tile_draws_the_graph_generations_top_down_with_several_parents_and_a_dashed_derived_edge(self):
        tile = self.found["tile"]
        self.assertEqual((tile["title"], tile["item"], tile["svg"]), (f"Ancestry {REPO}", PIN, "chart ancestry"))
        self.assertEqual(tile["generations"], {"master": 0, "feature/a": 1, "feature/b": 2, "hotfix/c": 0})
        ys = tile["ys"]
        self.assertLess(ys["master"], ys["feature/a"])
        self.assertLess(ys["feature/a"], ys["feature/b"])
        self.assertEqual(tile["edges"], [["feature/a", "feature/b", []], ["master", "feature/a", ["derived"]], ["master", "feature/b", []]])
        self.assertIsNone(tile["head"])

    def test_a_branch_dragged_onto_another_in_the_tile_stages_a_parent_edge_for_apply(self):
        self.assertEqual(self.found["staged"], [DRAGGED])
        self.assertEqual(self.found["dragged"], {"pending": [["feature/a", "hotfix/c"]], "apply": 1, "count": ["1"]})


@unittest.skipUnless(shutil.which("node"), "no node")
class TestTreeGraphPinNegativeControls(unittest.TestCase):
    def test_negative_control_a_menu_without_the_ancestry_entry_pins_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            found = run(mutated("page-context.js", '    {kind: "ancestry", id: ctxAttr("data-ancestry")', '    {kind: "ancestry", id: () => null', folder))
        self.assertEqual(found["after"], {"labels": [], "pins": []})

    def test_negative_control_a_tree_card_without_its_repository_offers_no_entry(self):
        with tempfile.TemporaryDirectory() as folder:
            found = run(mutated("page-tree.js", '"data-ancestry": repo.path, ', "", folder))
        self.assertEqual((found["card"]["ancestry"], found["before"]["labels"]), (None, []))

    def test_negative_control_a_drop_that_stages_nothing_is_caught(self):
        with tempfile.TemporaryDirectory() as folder:
            found = run(mutated("page-ancestry.js", "stageParent(from.repo, from.branch, target.dataset.branch, false);", "null;", folder))
        self.assertEqual(found["staged"], [])


if __name__ == "__main__":
    unittest.main()
