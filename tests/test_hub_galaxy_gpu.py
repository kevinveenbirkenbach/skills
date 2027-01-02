from __future__ import annotations

import functools
import json
import shutil
import unittest

from test_hub_galaxy_view import FEED, GALAXY, SKILLS, node_probe
from test_hub_galaxy_view_paper import COLOURS, THREE

SCENE_PROBE = r"""
const [scenePath] = process.argv.slice(1);
const anything = () => new Proxy(function () {}, {
  get: (target, key) => (key === Symbol.toPrimitive ? () => "stub" : anything()),
  apply: () => anything(),
  construct: () => anything(),
});
global.HarbourGalaxyPaper = anything();
global.HarbourGalaxyTown = anything();
global.HarbourGalaxyOrrery = {CITADEL: {radius: 5}};
global.HarbourGalaxyWorld = {};
global.HarbourGalaxyCamera = {FOV: 50};
HarbourGalaxyPaper.kit = () => anything();
HarbourGalaxyPaper.dispose = () => null;
const calls = [];
function Renderer() {
  return new Proxy(anything(), {get: (target, key) => (key === "dispose" || key === "forceContextLoss" ? () => calls.push(key) : anything())});
}
const THREE = new Proxy({}, {get: (target, key) => (key === "WebGLRenderer" ? Renderer : anything())});
const Scene = require(scenePath);
const loads = [];
const released = [];
const models = {load: (name) => {
  loads.push(name);
  return Promise.resolve(null);
}, release: (name) => released.push(name)};
const body = (id, pos) => ({id, pos, radius: 1, sun: "s", to: "p"});
const sun = body("s", [0, 0, 0]);
const galaxy = (x, type) => {
  const planet = body("p", [x, 0, 0]);
  return {citadel: body("citadel", [0, 0, 0]), suns: [sun], planets: [planet], plots: [], moons: [], stations: [{...body("st", [20, 0, 0]), type}], ships: [body("sh", [5, 0, 0])],
    bodies: new Map([["s", sun], ["p", planet]])};
};
const tier = {edges: false};
const scene = Scene.create(THREE, {}, () => "", models);
const out = {};
scene.sync(galaxy(10, "server"), tier);
out.first = {loads: [...loads], released: [...released]};
scene.sync(galaxy(11, "server"), tier);
out.unchanged = [...released];
const cut = scene.phases(galaxy(12, "storage"), tier);
cut.next();
cut.return();
out.stopped = [...released];
scene.sync(galaxy(13, "storage"), tier);
out.changed = [...released];
scene.dispose();
out.disposed = {released: [...released], calls};
process.stdout.write(JSON.stringify(out));
"""

PAPER_PROBE = r"""
const {pathToFileURL} = require("node:url");
const [dir, three, feedText, coloursText] = process.argv.slice(1);
const THREE = await import(pathToFileURL(three).href);
const pen = {createRadialGradient: () => ({addColorStop: () => null}), fillRect: () => null, fillStyle: ""};
global.document = {createElement: () => ({getContext: () => pen, width: 0, height: 0})};
for (const [name, file] of [["HarbourGalaxyOrrery", "world/orrery"], ["HarbourGalaxyWorld", "world/world"], ["HarbourGalaxySurface", "world/surface"], ["HarbourGalaxyPaper", "draw/paper"],
  ["HarbourGalaxyTown", "draw/town"]]) {
  global[name] = require(`${dir}/${file}.js`);
}
const P = global.HarbourGalaxyPaper;
const colours = JSON.parse(coloursText);
const read = (name) => colours[name] || "";
const world = global.HarbourGalaxyWorld.build(JSON.parse(feedText));
const out = {};
const freed = (items) => {
  const tally = {count: 0};
  items.forEach((item) => item.addEventListener("dispose", () => {
    tally.count += 1;
  }));
  return tally;
};

const paper = P.kit(THREE);
P.signals(paper, read);
const halo = P.glow(paper, P.PALETTE.glow, 4, 0.5);
const sun = P.body(paper, world.suns[0]).children.find((child) => child.name === "glow");
const sprites = freed([halo.material, sun.material]);
P.dispose(paper);
out.sprites = sprites.count;

const asked = [];
const handed = [];
const town = global.HarbourGalaxyTown.create(THREE, read, {
  load: (name) => {
    asked.push(name);
    return Promise.resolve(null);
  },
  release: (name) => handed.push(name),
});
const skills = world.bodies.get(global.SKILLS_ID);
const facts = (extra) => global.HarbourGalaxySurface.town({ci: "green", readme: {length: 100}, requirements: [{open: 2}], tags: [{name: "v1"}], workshop: [], ...extra}, skills);
const meshes = () => {
  const found = new Set();
  town.group.traverse((node) => {
    if (node.geometry) {
      found.add(node.geometry);
    }
  });
  return [...found];
};
town.draw(facts({}));
const first = meshes();
const firstFreed = freed(first);
const firstAsked = asked.splice(0);
town.draw(facts({requirements: [{open: 2}, {open: 1}]}));
const secondAsked = asked.splice(0);
out.redraw = {geometries: first.length, freed: firstFreed.count, handed: [...handed], sameModels: JSON.stringify(firstAsked) === JSON.stringify(secondAsked)};
town.draw(facts({tags: []}));
const thirdAsked = asked.splice(0);
out.changed = {handed: [...handed], dropped: [...new Set(secondAsked.filter((name) => !thirdAsked.includes(name)))]};
process.stdout.write(JSON.stringify(out));
"""


REUSE_PROBE = r"""
const [dir, galaxy] = process.argv.slice(1);
const fs = require("fs");
global.HarbourTint = require(`${dir}/harbour/view/tint.js`);
global.QueueTab = require(`${dir}/queuetab.js`);
global.HarbourModel = require(`${dir}/harbour/scene/model.js`);
global.Kanban = require(`${dir}/kanban.js`);
global.HarbourGalaxyOrrery = require(`${galaxy}/world/orrery.js`);
Object.assign(global, {HarbourGalaxyWorld: require(`${galaxy}/world/world.js`), HarbourGalaxySurface: require(`${galaxy}/world/surface.js`), HarbourGalaxyReads: require(`${galaxy}/reads.js`),
  HarbourGalaxyTiers: require(`${galaxy}/tiers.js`), HarbourGalaxyCamera: require(`${galaxy}/camera.js`), HarbourGalaxyCitadel: require(`${galaxy}/world/citadel.js`), HARBOUR_READ_MS: 15000});
const frames = [];
const claimed = [];
global.document = {hidden: false, documentElement: {dataset: {}}};
global.window = {requestAnimationFrame: (callback) => frames.push(callback)};
global.PageBar = {hidden: (page, node) => claimed.push(["hidden", page, node.id]), tools: (page, node) => claimed.push(["tools", page, node.id])};
const body = ["page.js", "input.js", "world/visit.js"].map((name) => fs.readFileSync(`${galaxy}/${name}`, "utf8")).join("\n");
const page = new Function(`${body}\nreturn {galaxyView, galaxyScreen};`)();
const screen = {id: "screen"};
Object.assign(page.galaxyView, {dom: {screen, stage: {isConnected: true}, quality: {bar: {id: "bar"}}, tools: {id: "tools"}}, scene: {}, changed: false, frame: 0});
const shown = page.galaxyScreen();
process.stdout.write(JSON.stringify({same: shown === screen, frames: frames.length, changed: page.galaxyView.changed, claimed}));
"""


@functools.cache
def reuse() -> dict:
    return node_probe(REUSE_PROBE, str(GALAXY.parent.parent), str(GALAXY))


@functools.cache
def scene() -> dict:
    return node_probe(SCENE_PROBE, str(GALAXY / "draw" / "scene.js"))


@functools.cache
def paper() -> dict:
    return node_probe(f"global.SKILLS_ID = {json.dumps(SKILLS)};\n{PAPER_PROBE}", str(GALAXY), str(THREE), json.dumps(FEED), json.dumps(COLOURS))


@unittest.skipUnless(shutil.which("node"), "no node")
class TestGalaxyGpuRelease(unittest.TestCase):
    def test_disposing_the_scene_loses_the_webgl_context_after_freeing_the_renderer(self):
        self.assertEqual(scene()["disposed"]["calls"], ["dispose", "forceContextLoss"])

    def test_a_rebuild_with_the_same_models_hands_none_back_to_the_loader(self):
        self.assertEqual(scene()["first"]["loads"], ["citadel-island-base", "station-server"])
        self.assertEqual(scene()["first"]["released"], [])
        self.assertEqual(scene()["unchanged"], [])

    def test_a_build_stopped_part_way_hands_back_no_model(self):
        self.assertEqual(scene()["stopped"], [])

    def test_a_rebuild_with_another_station_type_hands_back_only_the_dropped_model(self):
        self.assertEqual(scene()["changed"], ["station-server"])

    def test_disposing_the_scene_hands_back_every_model_still_asked_for(self):
        self.assertEqual(sorted(scene()["disposed"]["released"]), ["citadel-island-base", "station-server", "station-storage"])

    def test_disposing_the_kit_frees_every_glow_sprite_material(self):
        self.assertEqual(paper()["sprites"], 2)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestScreenReuse(unittest.TestCase):
    def test_a_redraw_while_the_galaxy_shows_keeps_its_screen_and_hands_its_bars_back(self):
        self.assertTrue(reuse()["same"])
        self.assertEqual(reuse()["claimed"], [["hidden", "harbour", "bar"], ["tools", "harbour", "tools"]])

    def test_a_reused_screen_marks_the_scene_changed_and_asks_for_a_frame(self):
        self.assertEqual((reuse()["changed"], reuse()["frames"]), (True, 1))


@unittest.skipUnless(shutil.which("node"), "no node")
class TestTownRedraw(unittest.TestCase):
    def test_a_redraw_frees_every_geometry_of_the_town_before(self):
        redraw = paper()["redraw"]
        self.assertGreater(redraw["geometries"], 0)
        self.assertEqual(redraw["freed"], redraw["geometries"])

    def test_a_redraw_with_the_same_models_keeps_them_all_loaded(self):
        redraw = paper()["redraw"]
        self.assertTrue(redraw["sameModels"])
        self.assertEqual(redraw["handed"], [])

    def test_a_redraw_with_another_model_set_hands_back_only_the_dropped_models(self):
        changed = paper()["changed"]
        self.assertTrue(changed["dropped"])
        self.assertEqual(sorted(set(changed["handed"])), sorted(changed["dropped"]))


if __name__ == "__main__":
    unittest.main()
