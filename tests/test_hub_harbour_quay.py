from __future__ import annotations

import functools
import itertools
import json
import subprocess
import unittest

from harbour_support import LAYOUT
from hub_support import HUB

TEMPLATES = HUB / "templates"
HARBOUR = TEMPLATES / "harbour"
SOURCES = [TEMPLATES / "queuetab.js", HARBOUR / "scene" / "model.js", HARBOUR / "scene" / "layout.js", HARBOUR / "scene" / "sprites.json", HARBOUR / "steer" / "plan.js",
           HARBOUR / "ui" / "overlay.js"]
PROBE = LAYOUT + r"""
const fs = require("fs");
const [tabPath, modelPath, layoutPath, spritesPath, planPath, overlayPath] = process.argv.slice(1);
global.QueueTab = require(tabPath);
const M = require(modelPath);
global.HarbourModel = M;
const L = harbourLayout(layoutPath);
global.HarbourLayout = L;
const S = require(planPath);
const O = require(overlayPath);
const table = JSON.parse(fs.readFileSync(spritesPath, "utf8"));
const node = (id, kind, extra = {}) => ({id, kind, label: id, ...extra});
const input = (workers, tasks = []) => ({harbour: {repos: ["alpha", "beta", "gamma"], memory: "ok"}, state: {
  graph: {everyone: [node("op", "operator"), ...workers.map(([id]) => node(id, "session"))]}, presence: Object.fromEntries(workers.map(([id]) => [id, "working"])),
  tasks: [...workers.map(([id, repo], at) => ({task: `t${at}`, worker: id, repo})), ...tasks], queue_jobs: []}});
const crew = [["w1", "alpha"]];
const lay = (stored, workers = crew, tasks = []) => L.place(M.build(input(workers, tasks)), table, stored);
const span = (pier) => [Math.min(pier.x, pier.slipway.x), Math.max(pier.shed.x + pier.shed.w, pier.slipway.x + pier.slipway.w)];
const view = (scene) => ({world: scene.world.w, piers: Object.fromEntries(scene.piers.map((pier) => [pier.repo, span(pier)])),
  halls: Object.fromEntries(scene.entities.filter((one) => one.kind === "station" && one.hall).map((one) => [one.hall, [one.box.x, one.box.x + one.box.w]]))});
const near = lay({piers: {beta: 20}});
const gamma = near.entities.find((one) => one.id === "repo:gamma");
const back = S.shift(gamma, {piers: {beta: 20}, halls: {}, shift: 100}, -gamma.displaced);
const out = {plain: view(lay({})), far: view(lay({piers: {beta: 40}})), near: view(near), back: {dx: back.dx, scene: view(lay({piers: {beta: 20, gamma: back.dx}}))},
  same: JSON.stringify(lay({piers: {beta: 20}, halls: {forge: -3}})) === JSON.stringify(lay({piers: {beta: 20}, halls: {forge: -3}}))};
const real = global.HarbourQuay;
global.HarbourQuay = {EDGE: real.EDGE, settle: (lots) => new Map(lots.map((lot) => [lot.id, {x: lot.x + (lot.by === null ? 0 : lot.by), displaced: 0}]))};
out.naive = view(lay({piers: {beta: 20}}));
global.HarbourQuay = real;

const box = ({x, y, w, h}) => ({x, y, w, h});
const thirteen = Array.from({length: 13}, (_, at) => [`w${String(at).padStart(2, "0")}`, "alpha"]);
out.sheds = Object.fromEntries([["thirteen", thirteen], ["nine", thirteen.slice(0, 9)]].map(([name, workers]) => {
  const scene = lay({}, workers);
  return [name, {shed: scene.piers.find((pier) => pier.repo === "alpha").shed, view: view(scene),
    parts: scene.sprites.filter((one) => one.sprite === "workshop-shed" && one.state === "repo:alpha").map(box),
    benches: scene.sprites.filter((one) => one.sprite === "workbench").map(box),
    props: scene.sprites.filter((one) => one.entity && one.entity.startsWith("agent:") && ["radio-set", "telephone"].includes(one.sprite)).map(box),
    gear: scene.entities.filter((one) => one.kind === "bench").map((one) => one.box),
    workers: scene.entities.filter((one) => one.kind === "worker").map((one) => one.box)}];
}));

const office = (scene) => [scene.sprites.find((one) => one.sprite === "crane").x, scene.entities.find((one) => one.id === "station:design-office").box.x];
out.crane = {plain: office(lay({})), moved: office(lay({halls: {"design-office": 12}}))};

out.external = M.build({state: {graph: {everyone: [node("x-sub", "subagent", {scope: "external"}), node("x-ses", "session", {scope: "external"}),
  node("x-kim", "person", {scope: "external"})]}}, harbour: {}}).guests.map((one) => [one.key, one.figure]);

const element = () => {
  const made = {dataset: {}, attrs: {}, children: [], textContent: "", style: {}, setAttribute: (name, value) => {
    made.attrs[name] = value;
  }, getAttribute: (name) => (name in made.attrs ? made.attrs[name] : null), append: (...nodes) => made.children.push(...nodes)};
  Object.defineProperty(made, "firstElementChild", {get: () => made.children[0] || null});
  Object.defineProperty(made, "lastElementChild", {get: () => made.children[made.children.length - 1] || null});
  return made;
};
const layer = {ownerDocument: {activeElement: null, createElement: element}, querySelectorAll: () => [], append: () => null};
const walk = (entities) => [...O.sync(layer, entities, () => null).keys()];
const busy = lay({}, crew, [{task: "fix-1", worker: "Ann", repo: "alpha", kind: "hotfix"}]);
out.walk = {owners: Object.fromEntries(busy.entities.filter((one) => one.owner).map((one) => [one.id, one.owner])), ids: walk(busy.entities),
  bare: walk(busy.entities.map(({owner, ...rest}) => rest))};
process.stdout.write(JSON.stringify(out));
"""


@functools.cache
def probed() -> dict:
    done = subprocess.run(["node", "-e", PROBE, *map(str, SOURCES)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


def crossings(view: dict) -> list:
    spans = sorted([*view["halls"].values(), *view["piers"].values()])
    return [(left, right) for left, right in itertools.pairwise(spans) if left[1] > right[0] + 1e-9]


def outside(view: dict) -> list:
    return [span for span in [*view["halls"].values(), *view["piers"].values()] if span[0] < 0 or span[1] > view["world"]]


def inside(box: dict, other: dict) -> bool:
    return other["x"] >= box["x"] - 1e-9 and other["y"] >= box["y"] - 1e-9 and other["x"] + other["w"] <= box["x"] + box["w"] + 1e-9 and other["y"] + other["h"] <= box["y"] + box["h"] + 1e-9


class TestHarbourQuaySettle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_a_pier_moved_past_its_neighbour_lands_where_it_was_dropped(self):
        plain, far = self.data["plain"], self.data["far"]
        self.assertAlmostEqual(far["piers"]["beta"][0] - plain["piers"]["beta"][0], 40)
        self.assertEqual(far["piers"]["alpha"], plain["piers"]["alpha"])
        self.assertEqual(far["halls"], plain["halls"])

    def test_a_pier_moved_onto_its_neighbour_moves_that_one_only_as_far_as_needed(self):
        plain, near = self.data["plain"], self.data["near"]
        self.assertAlmostEqual(near["piers"]["beta"][0] - plain["piers"]["beta"][0], 20)
        self.assertGreater(near["piers"]["gamma"][0], plain["piers"]["gamma"][0])
        self.assertAlmostEqual(near["piers"]["gamma"][0], near["piers"]["beta"][1])
        self.assertEqual(near["piers"]["alpha"], plain["piers"]["alpha"])

    def test_dragging_the_pushed_pier_back_stores_its_home_and_keeps_the_two_in_order(self):
        back = self.data["back"]
        self.assertEqual(back["dx"], 0)
        self.assertEqual(back["scene"]["piers"], self.data["near"]["piers"])
        self.assertLess(back["scene"]["piers"]["beta"][0], back["scene"]["piers"]["gamma"][0])

    def test_no_two_lots_overlap_none_leaves_the_world_and_the_same_offsets_give_the_same_quay(self):
        for name in ("plain", "far", "near"):
            with self.subTest(scene=name):
                self.assertEqual(crossings(self.data[name]), [])
                self.assertEqual(outside(self.data[name]), [])
        self.assertTrue(self.data["same"])

    def test_negative_control_without_the_quay_rule_the_moved_pier_lands_on_its_neighbour(self):
        self.assertTrue(crossings(self.data["naive"]))


class TestHarbourSheds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()["sheds"]

    def test_thirteen_workers_on_one_pier_grow_the_shed_sideways_below_the_worlds_top(self):
        found = self.data["thirteen"]
        shed = found["shed"]
        self.assertGreaterEqual(shed["y"], 0)
        self.assertEqual(len({part["x"] for part in found["parts"]}), 2)
        self.assertEqual(len(found["workers"]), 13)
        for kind in ("workers", "benches", "props", "gear"):
            with self.subTest(kind=kind):
                self.assertTrue(found[kind])
                self.assertTrue(all(inside(shed, one) for one in found[kind]), found[kind])
        benches = sorted((one["y"], one["x"], one["x"] + one["w"]) for one in found["benches"])
        self.assertFalse([pair for pair in itertools.pairwise(benches) if pair[0][0] == pair[1][0] and pair[0][2] > pair[1][1]])
        self.assertEqual(crossings(found["view"]), [])

    def test_nine_workers_fill_three_floors_of_one_shed(self):
        found = self.data["nine"]
        self.assertGreaterEqual(found["shed"]["y"], 0)
        self.assertEqual(len({part["x"] for part in found["parts"]}), 1)
        self.assertEqual(len({part["y"] for part in found["parts"]}), 3)


class TestHarbourQuayNeighbours(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_the_crane_stands_at_the_design_office_where_it_was_settled(self):
        crane = self.data["crane"]
        self.assertEqual(crane["plain"][0], crane["plain"][1])
        self.assertEqual(crane["moved"][0], crane["moved"][1])
        self.assertNotEqual(crane["moved"][1], crane["plain"][1])

    def test_an_external_subagent_is_an_agent_figure_and_an_external_person_a_human(self):
        self.assertEqual(self.data["external"], [["x-kim", "human"], ["x-ses", "agent"], ["x-sub", "agent"]])

    def test_tab_walks_a_piers_boats_right_after_the_pier_and_a_workers_bench_right_after_the_worker(self):
        walk = self.data["walk"]
        ids, owners = walk["ids"], walk["owners"]
        self.assertEqual(owners, {"pilot:alpha": "repo:alpha", "pilot:beta": "repo:beta", "pilot:gamma": "repo:gamma", "cutter:fix-1": "repo:alpha", "notebook:w1": "agent:w1"})
        for owner in set(owners.values()):
            with self.subTest(owner=owner):
                group = sorted(one for one, by in owners.items() if by == owner)
                at = ids.index(owner)
                self.assertEqual(sorted(ids[at + 1:at + 1 + len(group)]), group)

    def test_negative_control_without_owners_a_piers_boat_waits_until_every_pier_is_walked(self):
        bare = self.data["walk"]["bare"]
        self.assertGreater(bare.index("pilot:alpha"), bare.index("repo:gamma"))


if __name__ == "__main__":
    unittest.main()
