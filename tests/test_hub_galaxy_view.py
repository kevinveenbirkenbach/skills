from __future__ import annotations

import functools
import json
import math
import shutil
import subprocess
import unittest

from hub_support import HUB

GALAXY = HUB / "templates" / "harbour" / "galaxy"
SKILLS = "github.com/kevinveenbirkenbach/skills"
COSMOS = "github.com/kevinveenbirkenbach/cosmos"
MINE = "github.com/kevinveenbirkenbach"
THEIRS = "github.com/infinito-nexus"
MOON = f"{SKILLS}@feature/394-harbour-galaxy"
FAR = f"{SKILLS}@feature/far"
FEED = {
    "galaxy": {"id": "hub:home", "label": "Orchestrator", "home": True},
    "galaxies": [{"id": "hub:home", "label": "Orchestrator", "home": True}],
    "suns": [
        {"id": MINE, "galaxy": "hub:home", "provider": "github", "owner": "kevinveenbirkenbach", "kind": "user", "linked": True, "orbit": {"slot": 0}},
        {"id": THEIRS, "galaxy": "hub:home", "provider": "github", "owner": "infinito-nexus", "kind": "organization", "linked": False, "orbit": {"slot": 1}},
    ],
    "planets": [
        {"id": SKILLS, "sun": MINE, "size": 48211968, "activity": 37, "ci": "green", "building": False, "sites": 2, "orbit": {"ring": 1, "slot": 3}},
        {"id": COSMOS, "sun": MINE, "size": 1000, "activity": 0, "ci": None, "building": False, "sites": 0, "orbit": {"ring": 1, "slot": 0}},
        {"id": f"{THEIRS}/core", "sun": THEIRS, "size": None, "activity": 3, "ci": "red", "building": False, "sites": 0, "orbit": {"ring": 2, "slot": 1}},
    ],
    "moons": [
        {"id": MOON, "planet": SKILLS, "branch": "feature/394-harbour-galaxy", "ahead": 4, "behind": 0, "distance": 4, "ci": None, "orbit": {"slot": 2}},
        {"id": f"{SKILLS}@main", "planet": SKILLS, "branch": "main", "ahead": 0, "behind": 0, "distance": 0, "ci": "green", "orbit": {"slot": 0}},
        {"id": FAR, "planet": SKILLS, "branch": "feature/far", "ahead": 150, "behind": 50, "distance": 200, "ci": "red", "orbit": {"slot": 1}},
        {"id": f"{COSMOS}@main", "planet": COSMOS, "branch": "main", "ahead": 0, "behind": 0, "distance": 0, "ci": None, "orbit": {"slot": 0}},
        {"id": f"{THEIRS}/core@main", "planet": f"{THEIRS}/core", "branch": "main", "ahead": 0, "behind": 0, "distance": 0, "ci": "red", "orbit": {"slot": 0}},
    ],
    "stations": [{"id": "host:example", "sun": MINE, "type": "server", "health": "green", "orbit": {"slot": 0}}],
    "ships": [
        {"id": f"pr:{SKILLS}#1", "kind": "pull-request", "from": MOON, "to": SKILLS, "sails": ["green", "amber"], "flag": "review-pending", "progress": 0.5},
        {"id": "queue:gate-3", "kind": "queue", "from": SKILLS, "to": "citadel", "sails": [], "flag": None, "progress": 0.2},
    ],
    "heroes": [],
    "hud": {"attention": {"value": 3, "unit": "cards", "band": "ok", "read_at": 1797540000}},
    "orbits": "ok",
    "read_at": 1797540000,
}
PROBE = r"""
const [orreryPath, worldPath, cameraPath, keysPath, feedText, shortcutsPath] = process.argv.slice(1);
global.HarbourGalaxyOrrery = require(orreryPath);
const O = global.HarbourGalaxyOrrery;
const W = require(worldPath);
const C = require(cameraPath);
const K = require(keysPath);
const feed = JSON.parse(feedText);
const SKILLS = "github.com/kevinveenbirkenbach/skills";
const MOON = `${SKILLS}@feature/394-harbour-galaxy`;
const out = {};
const largest = Math.max(...feed.planets.map((planet) => planet.size || 0));
out.scale = {min: O.PLANET.min, max: O.PLANET.max, sizes: [0, 1000, 1e6, 1e7, largest].map((size) => O.radius(size, largest)), none: O.radius(null, largest), above: O.radius(1e10, largest)};
out.glow = [0, 1, 5, 20, 37].map((activity) => O.glow(activity, 37));
out.ring = ["green", "red", "pending", null, "bogus"].map(O.ring);
out.suns = [...Array(40).keys()].map(O.sunAt);
out.extent = O.extent();
out.citadelRadius = O.CITADEL.radius;
const world = W.build(feed);
const places = (built) => Object.fromEntries([...built.bodies.values()].map((body) => [body.id, body.pos]));
out.places = places(world);
out.again = places(W.build(JSON.parse(feedText)));
out.fewer = places(W.build({...feed, planets: feed.planets.filter((planet) => planet.id !== "github.com/kevinveenbirkenbach/cosmos")}));
out.more = places(W.build({...feed, moons: [...feed.moons, {id: `${SKILLS}@fix/new`, planet: SKILLS, branch: "fix/new", ahead: 1, behind: 1, distance: 2, ci: "green", orbit: {slot: 9}}]}));
out.bare = places(W.build({...feed, planets: [], moons: [], stations: [], ships: []}));
out.skipped = W.build({...feed, planets: [...feed.planets, {id: "x/y/z", sun: "x/y", orbit: {ring: 1, slot: 0}}, {id: "x/y/w", sun: "github.com/kevinveenbirkenbach", orbit: {}}]}).skipped;
const skills = world.bodies.get(SKILLS);
out.radii = Object.fromEntries(world.planets.map((planet) => [planet.id, planet.radius]));
out.glows = Object.fromEntries(world.planets.map((planet) => [planet.id, planet.glow]));
out.rings = Object.fromEntries([...world.planets, ...world.moons].map((body) => [body.id, body.ring]));
out.moons = Object.fromEntries(world.moons.map((moon) => [moon.id, {label: moon.label, away: Math.hypot(moon.pos[0] - world.bodies.get(moon.planet).pos[0], moon.pos[2] - world.bodies.get(moon.planet).pos[2]), planet: world.bodies.get(moon.planet).radius}]));
out.band = {gap: O.MOON.gap, band: O.MOON.band, clamp: O.MOON.clamp};
out.names = Object.fromEntries([...world.bodies.values(), ...world.ships].map((body) => [body.id, body.name]));
out.pose = [0, 15000, 30000, 45000, 60000].map((now) => W.pose(skills, now, false));
out.calm = [0, 60000].map((now) => W.pose(skills, now, true));
out.spots = {z0: W.spots(world, {level: "z0", sun: null}).map((body) => body.id), z1: W.spots(world, {level: "z1", sun: "github.com/kevinveenbirkenbach"}).map((body) => body.id),
  z2: W.spots(world, {level: "z2", sun: null}).length};
const ship = (extra) => W.build({...feed, ships: [{id: "pr:x#7", kind: "pull-request", from: MOON, to: SKILLS, sails: [], flag: "approved", progress: 0, ...extra}]}).ships[0] || null;
out.sails = {three: W.sailsOf(["success", "failure", "running"]), twenty: W.sailsOf([...Array(12).fill("success"), "success", "running", "failure", ...Array(5).fill("success")]),
  calm: W.sailsOf([...Array(12).fill("failure"), ...Array(8).fill("success")]), few: W.sailsOf(["success"]), unknown: W.sailsOf(["bogus", null, "success"])};
out.flags = W.FLAGS.map((flag) => ship({flag}).flag);
out.lane = {moon: world.bodies.get(MOON).pos, planet: skills.pos, half: ship({progress: 0.5}).pos, merged: ship({progress: 0.5, merged: true}).pos, closed: ship({progress: 0.5, closed: true})};
const deploy = (extra) => W.build({...feed, ships: [{id: "deploy:1", kind: "deploy", from: SKILLS, to: "host:example", progress: 0.95, ...extra}]}).ships[0];
out.deploy = {running: deploy({}), failed: deploy({failed: true}), station: world.bodies.get("host:example").pos};
out.queue = world.ships.map((one) => one.id);
out.focus = {planet: W.mapFocus(world, SKILLS), moon: W.mapFocus(world, MOON), sun: W.mapFocus(world, "github.com/kevinveenbirkenbach"), back: W.galaxyFocus(world, `repo:${SKILLS}`),
  station: W.galaxyFocus(world, "station:lighthouse"), unknown: W.galaxyFocus(world, "repo:nowhere")};
out.citadel = [world.citadel.pos, W.build({}).citadel.pos];

const size = {w: 1200, h: 800};
const bounds = world.bounds;
const start = {target: [120, -40], distance: 260, yaw: 0.7, pitch: 0.9};
const entries = K.effective(require(shortcutsPath).TABLE);
const chord = (event) => event.key;
out.keys =Object.fromEntries(["w", "a", "s", "d", "ArrowUp", "ArrowLeft", "ArrowDown", "ArrowRight"].map((key) => {
  const move = K.moveOf({key}, entries, "strategy", chord);
  const [along, across] = C.PANS[move];
  const moved = C.pan(start, along, across);
  return [key, {move, delta: [moved.target[0] - start.target[0], moved.target[1] - start.target[1]], height: [C.eye(start)[1], C.eye(moved)[1]]}];
}));
out.axes = C.axes(start);
out.edge = {left: C.edge({x: 5, y: 400}, size), right: C.edge({x: 1195, y: 400}, size), top: C.edge({x: 600, y: 4}, size), bottom: C.edge({x: 600, y: 797}, size),
  inside: C.edge({x: 13, y: 400}, size), middle: C.edge({x: 600, y: 400}, size), left_stage: C.edge(null, size), corner: C.edge({x: 3, y: 3}, size)};
out.zoom = [[300, 200], [900, 600], [600, 400], [100, 700]].flatMap(([x, y]) => [C.STEP, 1 / C.STEP].map((factor) => {
  const ground = C.groundAt(start, x, y, size);
  const moved = C.zoomAt(start, factor, ground, C.LIMITS.galaxy, bounds);
  const seen = C.project(moved, [ground[0], 0, ground[1]], size);
  return {x, y, factor, seen: [seen.x, seen.y], distance: moved.distance};
}));
out.rotate = {left: C.rotate(start, -1), right: C.rotate(start, 1), start};
out.home = [start, {target: [-900, 500], distance: 2000, yaw: -2, pitch: 0.4}, null].map((from) => {
  const cam = C.clampTo(C.home(from), C.LIMITS.galaxy, bounds);
  const seen = C.project(cam, [0, 0, 0], size);
  return [seen.x, seen.y];
});
out.extreme = [{target: [1e7, -1e7], distance: 1e9, yaw: 3, pitch: -3}, {target: [0, 0], distance: -5, yaw: 0, pitch: 9}, {target: [5000, 0], distance: 800, yaw: 1, pitch: 0.4}].map((cam) => {
  const kept = C.clampTo(cam, C.LIMITS.galaxy, bounds);
  return {eye: C.eye(kept), radius: bounds.radius};
});
out.zoomOut = (() => {
  let cam = start;
  for (let step = 0; step < 80; step += 1) {
    cam = C.zoomAt(cam, 1 / C.STEP, C.groundAt(cam, 1100, 100, size), C.LIMITS.galaxy, bounds);
  }
  return {eye: C.eye(cam), radius: bounds.radius};
})();
out.mix = {start: C.mix(start, C.home(start), 0), end: C.mix(start, C.home(start), 1), home: C.home(start)};
const near = (point, reach) => W.nearest(world, point, "sun", reach);
const sun = world.bodies.get("github.com/kevinveenbirkenbach");
out.levels = {sun: C.levelOf({...start, target: [sun.pos[0], sun.pos[2]], distance: 300}, near, O.extent()), far: C.levelOf({...start, target: [sun.pos[0], sun.pos[2]], distance: 1000}, near, O.extent()),
  citadel: C.levelOf(C.home(null), near, O.extent())};
out.landing = (() => {
  const cam = C.landing([0, 40], [0, -10]);
  return {cam, forward: C.axes(cam).forward};
})();
process.stdout.write(JSON.stringify(out));
"""


def node_probe(probe: str, *argv: str) -> dict:
    """
    Args:
        probe: The body of an async node program that writes one JSON document to stdout.
        argv: Its arguments, process.argv.slice(1) inside it.

    Returns:
        The document; a failing or throwing program raises with the end of its stderr.
    """
    program = f"(async () => {{\n{probe}\n}})().catch((error) => {{\n  process.stderr.write(String(error && error.stack ? error.stack : error));\n  process.exit(1);\n}});"
    done = subprocess.run(["node", "-e", program, *argv], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


@functools.cache
def probed() -> dict:
    sources = [GALAXY / name for name in ("world/orrery.js", "world/world.js", "camera.js", "keys.js")]
    return node_probe(PROBE, *map(str, sources), json.dumps(FEED), str(GALAXY.parent.parent / "shortcuts.js"))


def flat(point: list[float]) -> tuple[float, float]:
    return point[0], point[2]


@unittest.skipUnless(shutil.which("node"), "no node")
class TestOrrery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_zero_bytes_and_the_largest_size_map_to_the_documented_radii_monotonic_in_between(self):
        scale = self.data["scale"]
        self.assertEqual(scale["sizes"][0], scale["min"])
        self.assertEqual(scale["sizes"][-1], scale["max"])
        self.assertEqual(scale["sizes"], sorted(scale["sizes"]))
        self.assertEqual(len(set(scale["sizes"])), 5)
        self.assertEqual((scale["none"], scale["above"]), (scale["min"], scale["max"]))

    def test_the_largest_planet_is_the_biggest_and_an_unknown_size_the_smallest(self):
        radii = self.data["radii"]
        self.assertEqual(max(radii, key=radii.get), SKILLS)
        self.assertEqual(radii[f"{THEIRS}/core"], self.data["scale"]["min"])

    def test_no_activity_glows_step_zero_and_the_feeds_highest_glows_step_four(self):
        self.assertEqual(self.data["glow"][0], 0)
        self.assertEqual(self.data["glow"][-1], 4)
        self.assertEqual(self.data["glow"], sorted(self.data["glow"]))
        self.assertEqual(self.data["glows"][SKILLS], 4)

    def test_ci_green_red_pending_and_unknown_draw_green_red_amber_and_no_ring(self):
        self.assertEqual(self.data["ring"], ["green", "red", "amber", None, None])
        self.assertEqual((self.data["rings"][SKILLS], self.data["rings"][COSMOS], self.data["rings"][f"{THEIRS}/core"]), ("green", None, "red"))

    def test_a_moon_at_distance_zero_rides_the_innermost_orbit_and_one_past_the_clamp_the_outermost_with_its_number(self):
        moons, band = self.data["moons"], self.data["band"]
        main = moons[f"{SKILLS}@main"]
        self.assertAlmostEqual(main["away"], main["planet"] + band["gap"])
        far = moons[FAR]
        self.assertAlmostEqual(far["away"], far["planet"] + band["gap"] + band["band"])
        self.assertEqual(far["label"], "feature/far (200)")
        middle = moons[MOON]
        self.assertTrue(main["away"] < middle["away"] < far["away"])
        self.assertEqual(middle["label"], "feature/394-harbour-galaxy")

    def test_no_two_sun_systems_overlap_and_none_reaches_the_citadel(self):
        suns = self.data["suns"]
        closest = min(math.dist(flat(a), flat(b)) for index, a in enumerate(suns) for b in suns[index + 1:])
        self.assertGreaterEqual(closest, 2 * self.data["extent"])
        self.assertGreater(min(math.hypot(*flat(sun)) for sun in suns) - self.data["extent"], self.data["citadelRadius"])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestStableOrbits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_two_reads_of_the_same_feed_place_every_body_at_the_same_position(self):
        places, again = self.data["places"], self.data["again"]
        self.assertEqual(set(places), set(again))
        for key, point in places.items():
            with self.subTest(body=key):
                self.assertTrue(all(abs(a - b) <= 1e-6 for a, b in zip(point, again[key])))

    def test_removing_a_planet_moves_no_other_body(self):
        fewer = self.data["fewer"]
        self.assertNotIn(COSMOS, fewer)
        for key, point in fewer.items():
            with self.subTest(body=key):
                self.assertEqual(point, self.data["places"][key])

    def test_a_new_branch_never_moves_an_older_moon(self):
        more = self.data["more"]
        self.assertIn(f"{SKILLS}@fix/new", more)
        for key, point in self.data["places"].items():
            with self.subTest(body=key):
                self.assertEqual(more[key], point)

    def test_a_sun_stands_where_its_slot_puts_it_with_or_without_planets(self):
        self.assertEqual(self.data["bare"][MINE], self.data["places"][MINE])
        self.assertEqual(self.data["bare"][THEIRS], self.data["places"][THEIRS])

    def test_negative_control_an_object_without_a_slot_or_parent_is_left_out_and_named(self):
        self.assertEqual(self.data["skipped"], ["x/y/z", "x/y/w"])

    def test_over_sixty_seconds_a_planet_keeps_its_place_and_only_turns(self):
        poses = self.data["pose"]
        self.assertEqual({tuple(pose["pos"]) for pose in poses}, {tuple(self.data["places"][SKILLS])})
        self.assertGreater(len({round(pose["spin"], 6) for pose in poses}), 1)

    def test_negative_control_under_reduced_motion_nothing_turns_or_breathes(self):
        self.assertEqual([(pose["spin"], pose["scale"]) for pose in self.data["calm"]], [(0, 1), (0, 1)])

    def test_the_citadel_stands_at_the_origin_in_every_read(self):
        self.assertEqual(self.data["citadel"], [[0, 0, 0], [0, 0, 0]])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestLevelsAndShips(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_z0_spots_the_citadel_and_every_sun_and_z1_every_body_of_the_shown_sun(self):
        spots = self.data["spots"]
        self.assertEqual(spots["z0"], ["citadel", MINE, THEIRS])
        self.assertEqual(set(spots["z1"]), {MINE, SKILLS, COSMOS, MOON, f"{SKILLS}@main", FAR, f"{COSMOS}@main", "host:example", f"pr:{SKILLS}#1"})
        self.assertEqual(spots["z2"], 0)

    def test_every_spot_names_its_kind_and_label(self):
        names = self.data["names"]
        self.assertTrue(names[SKILLS].startswith("Planet skills · CI green"))
        self.assertTrue(names[MINE].startswith("Sun kevinveenbirkenbach"))
        self.assertTrue(names[THEIRS].endswith("not linked"))
        self.assertTrue(names[MOON].startswith("Moon feature/394-harbour-galaxy · 4 ahead, 0 behind"))
        self.assertTrue(names["host:example"].startswith("Station example"))

    def test_three_checks_show_three_sails_in_their_order(self):
        self.assertEqual(self.data["sails"]["three"], {"sails": ["green", "red", "amber"], "more": None})

    def test_a_check_state_the_map_does_not_know_shows_an_amber_sail(self):
        self.assertEqual(self.data["sails"]["unknown"]["sails"], ["amber", "amber", "green"])

    def test_twenty_checks_show_twelve_sails_and_a_more_sail_in_the_worst_state_of_the_other_eight(self):
        twenty = self.data["sails"]["twenty"]
        self.assertEqual(len(twenty["sails"]), 12)
        self.assertEqual(twenty["more"], "red")

    def test_negative_control_eight_green_checks_past_twelve_give_a_green_more_sail(self):
        self.assertEqual(self.data["sails"]["calm"]["more"], "green")
        self.assertIsNone(self.data["sails"]["few"]["more"])

    def test_the_four_review_states_fly_four_distinct_flags(self):
        self.assertEqual(self.data["flags"], ["approved", "changes-requested", "review-pending", "draft"])

    def test_a_ship_with_half_its_checks_done_stands_at_half_its_lane_and_a_merged_one_at_the_planet(self):
        lane = self.data["lane"]
        middle = [(a + b) / 2 for a, b in zip(lane["moon"], lane["planet"])]
        self.assertTrue(all(abs(a - b) < 1e-9 for a, b in zip(lane["half"], middle)))
        self.assertTrue(all(abs(a - b) < 1e-9 for a, b in zip(lane["merged"], lane["planet"])))
        self.assertEqual((lane["closed"]["pos"], lane["closed"]["fading"]), (lane["moon"], True))

    def test_a_failed_deploy_waits_outside_its_station_with_a_red_lantern(self):
        deploy = self.data["deploy"]
        self.assertIsNone(deploy["running"]["lantern"])
        self.assertEqual(deploy["failed"]["lantern"], "red")
        self.assertGreater(math.dist(deploy["failed"]["pos"], deploy["station"]), math.dist(deploy["running"]["pos"], deploy["station"]))

    def test_a_queue_job_is_never_a_travelling_ship(self):
        self.assertEqual(self.data["queue"], [f"pr:{SKILLS}#1"])

    def test_a_planet_and_its_moons_focus_its_pier_on_the_map_and_a_pier_focuses_its_planet_back(self):
        focus = self.data["focus"]
        self.assertEqual((focus["planet"], focus["moon"], focus["sun"]), (f"repo:{SKILLS}", f"repo:{SKILLS}", None))
        self.assertEqual((focus["back"], focus["station"], focus["unknown"]), (SKILLS, "citadel", "citadel"))


@unittest.skipUnless(shutil.which("node"), "no node")
class TestStrategyCamera(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_the_eight_pan_keys_move_the_target_along_the_view_and_keep_the_height(self):
        keys, axes = self.data["keys"], self.data["axes"]
        directions = {"w": axes["forward"], "ArrowUp": axes["forward"], "s": [-v for v in axes["forward"]], "ArrowDown": [-v for v in axes["forward"]],
                      "d": axes["right"], "ArrowRight": axes["right"], "a": [-v for v in axes["right"]], "ArrowLeft": [-v for v in axes["right"]]}
        for key, want in directions.items():
            with self.subTest(key=key):
                delta = keys[key]["delta"]
                length = math.hypot(*delta)
                self.assertGreater(length, 0)
                self.assertAlmostEqual(delta[0] / length, want[0])
                self.assertAlmostEqual(delta[1] / length, want[1])
                self.assertAlmostEqual(*keys[key]["height"])

    def test_the_pointer_within_twelve_pixels_of_an_edge_pans_toward_it_and_off_the_stage_nothing(self):
        edge = self.data["edge"]
        self.assertEqual((edge["left"], edge["right"], edge["top"], edge["bottom"], edge["corner"]), ([0, -1], [0, 1], [1, 0], [-1, 0], [1, -1]))
        self.assertEqual((edge["inside"], edge["middle"], edge["left_stage"]), ([0, 0], [0, 0], [0, 0]))

    def test_the_wheel_zooms_about_the_point_under_the_pointer(self):
        for step in self.data["zoom"]:
            with self.subTest(step=step):
                self.assertLess(math.dist(step["seen"], [step["x"], step["y"]]), 2)

    def test_q_and_e_turn_by_the_same_angle_in_opposite_directions_about_a_fixed_target(self):
        rotate = self.data["rotate"]
        start = rotate["start"]
        self.assertAlmostEqual(rotate["left"]["yaw"] - start["yaw"], -(rotate["right"]["yaw"] - start["yaw"]))
        self.assertNotAlmostEqual(rotate["left"]["yaw"], start["yaw"])
        self.assertEqual((rotate["left"]["target"], rotate["right"]["target"]), (start["target"], start["target"]))

    def test_home_ends_with_the_citadel_in_the_middle_of_the_stage_from_any_start(self):
        for seen in self.data["home"]:
            with self.subTest(seen=seen):
                self.assertAlmostEqual(seen[0], 600, places=6)
                self.assertAlmostEqual(seen[1], 400, places=6)

    def test_the_camera_never_leaves_the_galaxys_sphere_nor_dips_below_the_orbit_plane(self):
        for kept in [*self.data["extreme"], self.data["zoomOut"]]:
            with self.subTest(kept=kept):
                self.assertLessEqual(math.hypot(*kept["eye"]), kept["radius"] + 1e-6)
                self.assertGreater(kept["eye"][1], 0)

    def test_a_flight_starts_where_it_starts_and_ends_on_its_goal(self):
        mix = self.data["mix"]
        self.assertAlmostEqual(mix["start"]["distance"], 260)
        self.assertAlmostEqual(mix["end"]["distance"], mix["home"]["distance"])
        self.assertEqual(mix["end"]["target"], [0, 0])

    def test_close_to_a_sun_the_level_is_z1_far_away_and_at_the_citadel_z0(self):
        levels = self.data["levels"]
        self.assertEqual(levels["sun"], {"level": "z1", "sun": MINE})
        self.assertEqual((levels["far"], levels["citadel"]), ({"level": "z0", "sun": None}, {"level": "z0", "sun": None}))

    def test_landing_faces_the_town_from_the_quay(self):
        landing = self.data["landing"]
        self.assertEqual(landing["cam"]["target"], [0, 40])
        self.assertAlmostEqual(landing["forward"][0], 0)
        self.assertAlmostEqual(landing["forward"][1], -1)


if __name__ == "__main__":
    unittest.main()
