from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB
from kvb_orchestrator import flows

TEMPLATES = HUB / "templates"
REPO = "/r/core"
EDGES = [
    {"id": 1, "repo": REPO, "from": "iam", "to": "store", "result": "merged", "files": []},
    {"id": 2, "repo": REPO, "from": "iam", "to": "ha", "result": "conflict", "files": ["db.py", "schema.sql"]},
    {"id": 3, "repo": REPO, "from": "store", "to": "further", "result": "waiting", "files": []},
    {"id": 4, "repo": REPO, "from": "ha", "to": "further", "result": "up-to-date", "files": []},
    {"id": 5, "repo": REPO, "from": "iam", "to": "further", "result": None, "files": []},
    {"id": 6, "repo": "/r/other", "from": "further", "to": "iam", "result": None, "files": []},
    {"id": 7, "repo": REPO, "from": "further", "to": "release", "result": "merged", "files": []},
]
CASES = [
    ("allowed", "store", "ha"),
    ("self", "iam", "iam"),
    ("duplicate", "iam", "store"),
    ("direct cycle", "further", "iam"),
    ("indirect cycle", "release", "store"),
]
LAYOUT_PROBE = """
const F = require(process.argv[1]);
const [edges, cases, repo] = JSON.parse(process.argv[2]);
const mine = edges.filter((edge) => edge.repo === repo);
const graph = F.layout(["main", "loose"], mine);
const cycle = F.layers([], [{from: "a", to: "b"}, {from: "b", to: "a"}]);
console.log(JSON.stringify({
  layers: Object.fromEntries(F.layers(["main"], mine)),
  nodes: graph.nodes.map((node) => [node.name, node.layer, node.row, node.x, node.y, node.linked]),
  edges: graph.edges.map((edge) => [edge.id, edge.x1, edge.y1, edge.x2, edge.y2, edge.tone]),
  size: [graph.width, graph.height],
  grid: F.GRID,
  curve: F.curve({x1: 0, y1: 10, x2: 100, y2: 50}),
  tones: [null, "merged", "waiting", "up-to-date", "conflict", "nonsense"].map(F.tone),
  refusals: cases.map(([, from, to]) => F.refusal(edges, repo, from, to)),
  cycle: Object.fromEntries(cycle),
  context: [F.context({edges}), F.context(null), F.context({error: "down"})],
}));
"""
DOM_PROBE = """
const fs = require("fs");
const vm = require("vm");
const [layoutFile, lightsFile, pageFile] = process.argv.slice(1, 4);
const [edges] = JSON.parse(process.argv[4]);
class El {
  constructor(tag, attrs, kids) { this.tag = tag; this.attrs = attrs; this.kids = kids; this.style = {}; }
  get cls() { return String(this.attrs.class || "").split(/\\s+/); }
  addEventListener() {}
  all() { return this.kids.filter((kid) => kid instanceof El).flatMap((kid) => [kid, ...kid.all()]); }
  text() { return this.kids.map((kid) => (kid instanceof El ? kid.text() : String(kid))).join(""); }
}
const make = (tag, attrs, ...kids) => new El(tag, attrs || {}, kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false));
const branch = (name, extra) => ({name, head: "0123456789abcdef", upstream: `origin/${name}`, ahead: 0, behind: 0, gone: false, state: "unmerged", worktrees: [], ...extra});
const data = {repos: [
  {name: "github.com/me/core", path: "/r/core", detached: [], branches: ["main", "iam", "store", "ha", "further"].map((name) => branch(name, name === "store" ? {behind: 4} : {}))},
  {name: "github.com/me/other", path: "/r/other", detached: [], branches: [branch("iam"), branch("further")]},
  {name: "github.com/me/quiet", path: "/r/quiet", detached: [], branches: [branch("main")]},
]};
const context = vm.createContext({
  h: make, s: make, icon: () => "", named: (label) => ({"aria-label": label}), counter: (value) => String(value), emptyState: (title) => make("div", {class: "empty", "data-title": title}),
  chip: (name, label, tone, count) => make("span", {class: "state", "data-tone": tone, "aria-label": label}, count === undefined ? "" : String(count)), lightCell: (light) => make("span", {class: "light", "data-tone": light.tone}),
  commandChip: (value, cls) => make("code", {class: `cmd-chip ${cls}`}, value), iconBtn: () => make("button", {}), meta: () => make("dl", {}), toast: () => null,
  tree: {data, flows: {edges, results: []}},
});
vm.runInContext(`${[layoutFile, lightsFile, pageFile].map((file) => fs.readFileSync(file, "utf8")).join("\\n")}
globalThis.probe = {flowCards};`, context);
const read = (only, glance, q = "") => {
  const hit = (...texts) => !q || texts.some((text) => String(text).toLowerCase().includes(q));
  const found = context.probe.flowCards(hit, glance, only);
  const [card] = found.nodes;
  const sections = card.all().filter((node) => node.cls.includes("flow-group"));
  return {
    count: found.count,
    form: card.all().some((node) => node.cls.includes("flow-add")),
    empty: card.all().filter((node) => node.cls.includes("empty")).map((node) => node.attrs["data-title"]),
    sections: sections.map((section) => ({
      repo: section.attrs["data-repo"],
      nodes: section.all().filter((node) => node.cls.includes("flow-node")).map((node) => [node.attrs["data-branch"], node.all().filter((kid) => kid.cls.includes("state")).map((kid) => kid.text()).join("")]),
      edges: section.all().filter((node) => node.cls.includes("flow-edge")).map((node) => [node.attrs["data-edge"], node.attrs["data-tone"]]),
      files: section.all().filter((node) => node.cls.includes("flow-files")).map((node) => [node.attrs["data-edge"], node.attrs["data-full"]]),
      placed: section.all().filter((node) => node.cls.includes("flow-node")).every((node) => /px$/.test(node.style.left) && /px$/.test(node.style.top)),
    })),
  };
};
console.log(JSON.stringify({all: read(null, false), red: read(new Set(["flow:2"]), false), glance: read(null, true), searched: read(null, false, "zzz"), loading: (() => {
  context.tree.flows = null;
  const found = context.probe.flowCards(() => true, false, null);
  return found.nodes.map((node) => node.attrs["data-title"]);
})()}));
"""


def node(probe: str, *args: str) -> dict:
    done = subprocess.run(["node", "-e", probe, *args], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


def shortest_layers(edges: list[dict]) -> dict[str, int]:
    """Returns:
        The layer of each branch by the fewest hops from a source, the
        layering the Flow type must not use: a shortcut edge would pull its
        target left of a branch that flows into it.
    """
    targets = {edge["to"] for edge in edges}
    layer = {edge["from"]: 0 for edge in edges if edge["from"] not in targets}
    frontier = list(layer)
    while frontier:
        following = []
        for branch in frontier:
            for edge in edges:
                if edge["from"] == branch and edge["to"] not in layer:
                    layer[edge["to"]] = layer[branch] + 1
                    following.append(edge["to"])
        frontier = following
    return layer


def reverse_only_refusal(edges: list[dict], source: str, target: str) -> str | None:
    """Returns:
        A refusal that checks only the direct reverse edge: the cycle check
        the negative control proves too weak.
    """
    return "cycle" if any(edge["from"] == target and edge["to"] == source for edge in edges) else None


@unittest.skipUnless(shutil.which("node"), "no node")
class TestFlowLayout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = node(LAYOUT_PROBE, str(TEMPLATES / "flowlayout.js"), json.dumps([EDGES, CASES, REPO]))
        cls.mine = [edge for edge in EDGES if edge["repo"] == REPO]

    def test_layers_follow_the_longest_path_from_the_sources(self):
        self.assertEqual(self.found["layers"], {"main": 0, "iam": 0, "store": 1, "ha": 1, "further": 2, "release": 3})

    def test_negative_control_the_shortest_path_layering_pulls_further_left_of_store(self):
        shortest = shortest_layers(self.mine)
        self.assertEqual(shortest["further"], 1)
        self.assertEqual(shortest["further"], shortest["store"])
        self.assertNotEqual(shortest["further"], self.found["layers"]["further"])

    def test_every_edge_runs_left_to_right_from_the_source_box_into_the_target_box(self):
        grid = self.found["grid"]
        boxes = {name: (x, y) for name, _, _, x, y, _ in self.found["nodes"]}
        for edge_id, x1, y1, x2, y2, _ in self.found["edges"]:
            edge = next(one for one in EDGES if one["id"] == edge_id)
            with self.subTest(edge=edge_id):
                self.assertLess(x1, x2)
                self.assertEqual((x1, y1), (boxes[edge["from"]][0] + grid["width"], boxes[edge["from"]][1] + grid["height"] / 2))
                self.assertEqual((x2, y2), (boxes[edge["to"]][0], boxes[edge["to"]][1] + grid["height"] / 2))

    def test_no_two_boxes_share_a_spot_and_the_size_holds_them_all(self):
        grid = self.found["grid"]
        spots = [(x, y) for _, _, _, x, y, _ in self.found["nodes"]]
        self.assertEqual(len(spots), len(set(spots)))
        width, height = self.found["size"]
        self.assertTrue(all(x + grid["width"] <= width and y + grid["height"] <= height for x, y in spots), self.found)

    def test_linked_branches_come_first_in_a_layer_and_unlinked_ones_last(self):
        first = sorted((row, name, linked) for name, layer, row, _, _, linked in self.found["nodes"] if layer == 0)
        self.assertEqual(first, [(0, "iam", True), (1, "loose", False), (2, "main", False)])

    def test_edge_tones_are_green_merged_red_conflict_grey_otherwise(self):
        self.assertEqual(self.found["tones"], ["neutral", "ok", "neutral", "neutral", "bad", "neutral"])
        self.assertEqual({edge_id: tone for edge_id, *_, tone in self.found["edges"]}, {1: "ok", 2: "bad", 3: "neutral", 4: "neutral", 5: "neutral", 7: "ok"})

    def test_the_curve_starts_and_ends_on_the_edge_ends(self):
        self.assertEqual(self.found["curve"], "M0,10 C50,10 50,50 100,50")

    def test_refusals_mirror_the_hubs_refusal_case_by_case(self):
        for (name, source, target), mirrored in zip(CASES, self.found["refusals"]):
            with self.subTest(case=name):
                self.assertEqual(mirrored or None, flows.refusal(EDGES, REPO, source, target))

    def test_negative_control_a_reverse_edge_check_misses_the_indirect_cycle(self):
        indirect = self.found["refusals"][CASES.index(("indirect cycle", "release", "store"))]
        self.assertIn("closes a cycle", indirect)
        self.assertIsNone(reverse_only_refusal(self.mine, "release", "store"))

    def test_a_stored_cycle_still_lays_out_instead_of_recursing_forever(self):
        self.assertEqual(sorted(self.found["cycle"]), ["a", "b"])

    def test_the_filter_context_marks_only_conflicts_red_and_is_null_until_flows_are_read(self):
        listed, missing, failed = self.found["context"]
        self.assertEqual([(row["id"], row["red"]) for row in listed], [("flow:1", False), ("flow:2", True), ("flow:3", False), ("flow:4", False), ("flow:5", False), ("flow:6", False), ("flow:7", False)])
        self.assertEqual((missing, failed), (None, None))


@unittest.skipUnless(shutil.which("node"), "no node")
class TestFlowCards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = node(DOM_PROBE, str(TEMPLATES / "flowlayout.js"), str(TEMPLATES / "branchlights.js"), str(TEMPLATES / "page-flowgraph.js"), json.dumps([EDGES]))

    def test_each_repository_with_an_edge_gets_its_graph_and_the_form_repository_shows_every_branch(self):
        found = self.found["all"]
        self.assertEqual((found["count"], found["form"]), (7, True))
        self.assertEqual([section["repo"] for section in found["sections"]], ["/r/core", "/r/other"])
        core, other = found["sections"]
        self.assertEqual(sorted(name for name, _ in core["nodes"]), ["further", "ha", "iam", "main", "release", "store"])
        self.assertEqual(sorted(name for name, _ in other["nodes"]), ["further", "iam"])
        self.assertTrue(core["placed"] and other["placed"])

    def test_nodes_carry_their_behind_count_and_edges_their_tone(self):
        core = self.found["all"]["sections"][0]
        self.assertEqual(dict(core["nodes"])["store"], "4")
        self.assertEqual(sorted(core["edges"]), [[1, "ok"], [2, "bad"], [3, "neutral"], [4, "neutral"], [5, "neutral"], [7, "ok"]])

    def test_a_red_edge_carries_its_files_for_the_full_text_tooltip(self):
        core = self.found["all"]["sections"][0]
        self.assertEqual([edge for edge, _ in core["files"]], [2])
        self.assertTrue(core["files"][0][1].endswith("db.py\nschema.sql"), core["files"])

    def test_the_filter_keeps_only_its_edges_and_their_branches(self):
        found = self.found["red"]
        self.assertEqual(found["count"], 1)
        self.assertEqual([(section["repo"], sorted(name for name, _ in section["nodes"]), section["edges"]) for section in found["sections"]], [("/r/core", ["ha", "iam"], [[2, "bad"]])])

    def test_a_glance_drops_the_form_and_no_match_or_no_answer_shows_an_empty_state(self):
        self.assertFalse(self.found["glance"]["form"])
        self.assertEqual((self.found["searched"]["sections"], self.found["searched"]["empty"]), ([], ["Nothing found"]))
        self.assertEqual(self.found["loading"], ["Reading flows …"])


if __name__ == "__main__":
    unittest.main()
