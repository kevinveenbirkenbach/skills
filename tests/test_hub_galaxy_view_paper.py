from __future__ import annotations

import functools
import json
import shutil
import unittest

from hub_support import HUB
from test_hub_galaxy_view import FEED, GALAXY, SKILLS, node_probe

THREE = HUB / "vendor" / "three" / "three.core.js"
COLOURS = {"--ok": "#2e7d32", "--bad": "#c62828", "--warn": "#f9a825", "--text": "#222222"}
PROBE = r"""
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
  const paper = P.kit(THREE);
  P.signals(paper, read);
  const parts = (group) => {
    const found = [];
    group.traverse((node) => found.push(node.name));
    return found.filter(Boolean);
  };
  const colourOf = (group, name) => {
    let found = null;
    group.traverse((node) => {
      if (node.name === name && node.material && node.material.color) {
        found = node.material.color.getHexString();
      }
    });
    return found;
  };
  const out = {};
  out.planets = Object.fromEntries(world.planets.map((planet) => {
    const group = P.body(paper, planet);
    return [planet.id, {parts: parts(group), ring: colourOf(group, "signal-ring")}];
  }));
  out.sun = parts(P.body(paper, world.suns[0]));
  const ship = (extra) => P.ship(paper, {sails: [], more: null, flag: null, lantern: null, fading: false, ...extra});
  out.ships = {
    sails: parts(ship({sails: ["green", "red", "amber"], more: "red", flag: "review-pending"})),
    flags: ["approved", "changes-requested", "review-pending", "draft"].map((flag) => colourOf(ship({flag}), "signal-flag")),
    lantern: colourOf(ship({lantern: "red"}), "signal-lantern"),
    calm: parts(ship({})),
  };
  const repainted = P.kit(THREE);
  P.signals(repainted, (name) => ({...colours, "--ok": "#00ff00"})[name] || "");
  out.repainted = colourOf(P.body(repainted, world.planets.find((planet) => planet.id === "github.com/kevinveenbirkenbach/skills")), "signal-ring");
  out.station = parts(P.station(paper, world.stations[0]));
  out.edges = P.edges(paper, P.body(paper, world.suns[0]).children[0]).type;
  const model = new THREE.Group();
  const beam = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshBasicMaterial({color: 0xffffff}));
  beam.name = "signal-beam";
  const tower = new THREE.Mesh(new THREE.BoxGeometry(1, 4, 1), new THREE.MeshBasicMaterial({color: 0x888888}));
  tower.name = "tower";
  let shared = 0;
  [tower.geometry, tower.material].forEach((part) => part.addEventListener("dispose", () => {
    shared += 1;
  }));
  model.add(beam, tower);
  const asked = [];
  const handed = [];
  const town = global.HarbourGalaxyTown.create(THREE, read, {
    load: (name) => {
      asked.push(name);
      return Promise.resolve(name === "town-ci-lighthouse" ? model : null);
    },
    release: (name) => handed.push(name),
  });
  const skills = world.bodies.get("github.com/kevinveenbirkenbach/skills");
  town.draw(global.HarbourGalaxySurface.town({ci: "green", readme: {length: 100}, requirements: [{open: 2}], tags: [{name: "v1"}], workshop: []}, skills));
  await new Promise((resolve) => setTimeout(resolve, 20));
  const holders = town.group.children.filter((child) => child.name !== "plate");
  const lighthouse = holders[2];
  out.town = {spots: town.spots().map((one) => [one.id, one.kind]), asked, lighthouse: parts(lighthouse), beams: [], plate: town.group.children.some((child) => child.name === "plate")};
  lighthouse.traverse((node) => {
    if (node.name === "signal-beam") {
      out.town.beams.push(node.material.color.getHexString());
    }
  });
  const before = handed.length;
  town.dispose();
  out.released = {spots: town.spots().length, children: town.group.children.length, before, handed, shared};
  P.dispose(paper);
  out.disposed = {materials: paper.materials.size, geometries: paper.geometries.size};
  process.stdout.write(JSON.stringify(out));
"""


@functools.cache
def probed() -> dict:
    return node_probe(PROBE, str(GALAXY), str(THREE), json.dumps(FEED), json.dumps(COLOURS))


@unittest.skipUnless(shutil.which("node"), "no node")
class TestPaperBodies(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_a_ci_ring_is_a_signal_mesh_in_the_hubs_colour_and_unknown_ci_draws_none(self):
        planets = self.data["planets"]
        self.assertEqual(planets[SKILLS]["ring"], COLOURS["--ok"].lstrip("#"))
        self.assertEqual(planets["github.com/infinito-nexus/core"]["ring"], COLOURS["--bad"].lstrip("#"))
        self.assertIsNone(planets["github.com/kevinveenbirkenbach/cosmos"]["ring"])

    def test_negative_control_another_hub_colour_repaints_the_ring_so_nothing_is_baked(self):
        self.assertEqual(self.data["repainted"], "00ff00")

    def test_a_planet_with_building_sites_carries_a_crane_and_one_without_none(self):
        planets = self.data["planets"]
        self.assertIn("crane", planets[SKILLS]["parts"])
        self.assertNotIn("crane", planets["github.com/kevinveenbirkenbach/cosmos"]["parts"])

    def test_only_a_planet_with_activity_glows(self):
        planets = self.data["planets"]
        self.assertIn("glow", planets[SKILLS]["parts"])
        self.assertNotIn("glow", planets["github.com/kevinveenbirkenbach/cosmos"]["parts"])
        self.assertIn("glow", self.data["sun"])

    def test_every_sail_flag_and_lantern_is_a_signal_mesh(self):
        ships = self.data["ships"]
        self.assertEqual(ships["sails"].count("signal-sail"), 3)
        self.assertEqual(ships["sails"].count("signal-sail-more"), 1)
        self.assertIn("signal-flag", ships["sails"])
        self.assertEqual(ships["lantern"], COLOURS["--bad"].lstrip("#"))
        self.assertNotIn("signal-lantern", ships["calm"])

    def test_the_four_review_flags_differ(self):
        self.assertEqual(len(set(self.data["ships"]["flags"])), 4)

    def test_a_station_stands_in_with_its_health_ring_and_cut_edges_are_lines(self):
        self.assertEqual(self.data["station"][0], "stand-in")
        self.assertIn("signal-ring", self.data["station"])
        self.assertEqual(self.data["edges"], "LineSegments")

    def test_disposing_the_kit_frees_every_material_and_geometry(self):
        self.assertEqual(self.data["disposed"], {"materials": 0, "geometries": 0})


@unittest.skipUnless(shutil.which("node"), "no node")
class TestPaperTown(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.town = probed()["town"]

    def test_the_town_spots_its_six_buildings_and_its_sites(self):
        kinds = [kind for _, kind in self.town["spots"]]
        self.assertEqual(kinds, ["building"] * 6 + ["site"] * 2)
        self.assertTrue(self.town["plate"])

    def test_every_building_and_site_asks_the_loader_for_its_model_of_407(self):
        self.assertEqual(self.town["asked"][:6], ["town-release-harbour", "town-readme-tower", "town-ci-lighthouse", "town-requirement-library", "town-issue-market", "town-workshop"])
        self.assertEqual(self.town["asked"][6:], ["kit-pegs-sign", "kit-pegs-sign"])

    def test_a_loaded_model_replaces_the_stand_in_and_its_signal_meshes_take_the_run_time_colour(self):
        self.assertNotIn("stand-in", self.town["lighthouse"])
        self.assertEqual(set(self.town["beams"]), {COLOURS["--ok"].lstrip("#")})

    def test_releasing_the_surface_empties_it_and_hands_every_model_back_to_the_loader(self):
        released = probed()["released"]
        self.assertEqual((released["spots"], released["children"]), (0, 0))
        self.assertEqual(released["before"], 0)
        self.assertEqual(sorted(released["handed"]), sorted(self.town["asked"]))

    def test_negative_control_the_loaders_own_geometry_and_material_outlive_the_surface(self):
        self.assertEqual(probed()["released"]["shared"], 0)


if __name__ == "__main__":
    unittest.main()
