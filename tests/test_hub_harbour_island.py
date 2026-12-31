from __future__ import annotations

import functools
import importlib.util
import json
import math
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import HUB, REPO_ROOT
from kvb_orchestrator import bundles, harbour
from test_hub_sso import SUBJECT, SsoCase

TEMPLATES = HUB / "templates"
ISLAND = TEMPLATES / "harbour" / "island"
POSES = TEMPLATES / harbour.POSES
FOLDER = HUB / harbour.POSE_FOLDER
SOURCES = [ISLAND / "figure.js", ISLAND / "stage.js", TEMPLATES / "queuetab.js", TEMPLATES / "harbour" / "scene" / "model.js", POSES]
PROBE = r"""
const fs = require("fs");
const [figurePath, stagePath, tabPath, modelPath, posesPath] = process.argv.slice(1);
const F = require(figurePath);
const S = require(stagePath);
global.QueueTab = require(tabPath);
const M = require(modelPath);
const table = JSON.parse(fs.readFileSync(posesPath, "utf8"));
const out = {};

const apply = (matrix, point) => [0, 1, 2].map((row) => matrix[row] * point[0] + matrix[4 + row] * point[1] + matrix[8 + row] * point[2] + matrix[12 + row]);
out.cameras = S.CAMERAS.map((spec) => {
  const cam = S.camera(spec.id, 1);
  const matrix = S.viewMatrix(cam.position, cam.target);
  return {id: spec.id, key: spec.key, position: cam.position, matrix, eye: apply(matrix, cam.position), target: apply(matrix, cam.target)};
});
out.again = S.viewMatrix(S.camera("close", 1).position, S.camera("close", 1).target);
out.zoom = {near: S.camera("overview", 2), far: S.camera("overview", 0.01), wild: S.camera("overview", 99), unknown: S.camera("nope", 1).id};

const actor = (extra) => ({figure: "agent", shift: "idle", activity: null, talking: false, walking: false, cheer: false, mayday: false, wave: false, seed: 0, ...extra});
const cases = {
  suspended: actor({shift: "suspended"}), drained: actor({shift: "drained"}), phone: actor({shift: "working", activity: "phone"}), talking: actor({talking: true}),
  carry: actor({shift: "working", activity: "carry"}), read: actor({shift: "working", activity: "read"}), cheer: actor({cheer: true}), unreachable: actor({shift: "unreachable"}),
  work0: actor({shift: "working", seed: 0}), work1: actor({shift: "working", seed: 1}), work2: actor({shift: "working", seed: 2}), wave: actor({figure: "human", wave: true}),
  idle: actor({}), mayday: actor({shift: "working", mayday: true}), sleepTalk: actor({shift: "suspended", talking: true}),
};
out.poses = Object.fromEntries(Object.entries(cases).map(([name, one]) => [name, F.poseOf(one, 0)]));
out.walk = [0, F.WALK_MS, 2 * F.WALK_MS].map((now) => F.poseOf(actor({walking: true}), now));
out.fx = Object.fromEntries(Object.entries(cases).map(([name, one]) => [name, F.fxOf(one, F.poseOf(one, 0))]));
out.views = Object.fromEntries(S.CAMERAS.map((spec) => [spec.id, [F.viewOf(spec.id, 1), F.viewOf(spec.id, -1)]]));
const allPoses = new Set();
const allFx = new Set();
for (const one of [...Object.values(cases), actor({walking: true}), actor({figure: "human", shift: "working", seed: 1})]) {
  for (const now of [0, F.WALK_MS]) {
    for (const spec of S.CAMERAS) {
      const pose = F.poseOf(one, now);
      allPoses.add(F.spriteOf(one.figure, pose, F.viewOf(spec.id, 1).view));
      const effect = F.fxOf(one, pose);
      if (effect) {
        allFx.add(`fx-${effect}`);
      }
    }
  }
}
out.names = [...allPoses, ...allFx].sort();
out.url = F.url(table, "robot-stand-front");
out.faces = {front: F.faceOf(table, "agent", "stand", "front"), side: F.faceOf(table, "agent", "walk-a", "side"), human: F.faceOf(table, "human", "sleep", "top"),
  none: F.faceOf({...table, discs: {}}, "agent", "stand", "front")};
const spritePx = (id) => {
  const cam = S.camera(id, 1);
  const forward = cam.target.map((value, at) => value - cam.position[at]);
  const length = Math.hypot(...forward);
  const depth = [0, S.GRASS, 6.5].reduce((sum, value, at) => sum + (value - cam.position[at]) * forward[at] / length, 0);
  return S.FIGURE_H * 300 / (depth * Math.tan((cam.fov * Math.PI) / 360));
};
out.scale = Object.fromEntries(["overview", "close"].map((id) => [id, {px: spritePx(id), size: F.faceSize(0.11, spritePx(id)), double: F.faceSize(0.11, 2 * spritePx(id))}]));
out.bob = {calm: F.bob(500, 3, false, true), values: [0, 200, 400, 700, 1000, 1300].map((now) => F.bob(now, 3, false, false)), walking: F.bob(350, 3, true, false)};

const radio = (source, ts) => ({source, ts, class: "post"});
out.talkers = [...F.talkers({now: 1000, radio: [radio("s-ann", 990), radio("s-bob", 969), radio("s-cid", 1001), {ts: 995}]})].sort();

out.cargo = {now: S.cargo(["a", "b", "c", "d"], 0, false), later: S.cargo(["a", "b", "c", "d"], 5000, false), calm: S.cargo(["a", "b", "c", "d"], 5000, true), none: S.cargo([], 0, false)};
const job = (id, kind) => ({id, job: {id, kind}});
out.ships = {fleet: S.ships([job("1", "gate"), job("2", "deploy"), job("3", "gate"), {id: "4", job: {id: "4"}}], 0, true), none: S.ships([], 0, false)};

const nodes = [{id: "op", kind: "operator", label: "Operator"}, ...["ann", "bob", "cid", "dee", "eve"].map((name) => ({id: `s-${name}`, kind: "session", label: name})),
  {id: "sub-1", kind: "subagent", label: "Helper", parent: "s-ann"}, {id: "kim", kind: "person", label: "Kim"}];
const state = {graph: {everyone: nodes}, presence: {"s-ann": "working", "s-bob": "alive", "s-cid": "sleeping", "s-dee": "sleeping", "s-eve": "unreachable"}, night_parts: {"s-cid": "suspend"},
  now: 2000, radio: [radio("s-bob", 1990)], tasks: [], queue_jobs: []};
const model = M.build({state, harbour: {repos: ["alpha", "beta"]}});
const actors = F.actorsOf(model, state);
out.actors = actors.map(({id, role, shift, walking, talking, wave}) => ({id, role, shift, walking, talking, wave}));
out.island = Object.fromEntries(actors.map((one) => [one.id, {pose: F.poseOf(one, 0), fx: F.fxOf(one, F.poseOf(one, 0))}]));
const placed = S.places(actors, 1234, false);
out.places = placed.map(({actor: one, x, z, dx, dz}) => ({id: one.id, walking: one.walking, r: Math.hypot(x, z), moving: Math.hypot(dx, dz)}));
out.spread = new Set(placed.map(({x, z}) => `${x.toFixed(2)}/${z.toFixed(2)}`)).size;
out.stroll = {now: S.places(actors, 0, false).find((one) => one.actor.walking), later: S.places(actors, 5000, false).find((one) => one.actor.walking), calm: S.places(actors, 5000, true).find((one) => one.actor.walking)};
out.limits = {island: S.ISLAND, belt: S.BELT, lane: S.LANE, sea: S.SEA};
out.ground = {hill: S.HILL, grass: S.GRASS, walker: S.groundAt(out.stroll.now.x, out.stroll.now.z), bench: S.groundAt(0, 6.5)};
process.stdout.write(JSON.stringify(out));
"""


@functools.cache
def probed() -> dict:
    done = subprocess.run(["node", "-e", PROBE, *map(str, SOURCES)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


def table() -> dict:
    return json.loads(POSES.read_text(encoding="utf-8"))


TOLERANCE = 0.15
CLAMP_PX = 24


def within(size: float, disc: float) -> bool:
    """Returns:
        Whether a face of size pixels is within TOLERANCE of the disc's
        diameter on screen.
    """
    return abs(size - disc) <= TOLERANCE * disc


def disc_of(name: str) -> list[float]:
    """Returns:
        [x, y, r] of the picture's measured face disc in the pose table.
    """
    entry = table()["discs"][name]
    return [entry["x"], entry["y"], entry["r"]]


def gaps(data: dict, folder: Path) -> dict[str, list[str]]:
    """Args:
        data: the pose table.
        folder: a pose folder.

    Returns:
        {unlisted, missing}: pictures in the folder the table does not list
        and listed ones the folder lacks; both empty for a matching set.
    """
    files = {path.stem for path in folder.glob(f"*.{data['format']}")}
    wanted = harbour.pose_names(data)
    return {"unlisted": sorted(files - wanted), "missing": sorted(wanted - files)}


class TestIslandCameras(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_keys_one_two_three_pick_three_distinct_camera_matrices(self):
        cameras = self.data["cameras"]
        self.assertEqual([one["key"] for one in cameras], ["1", "2", "3"])
        matrices = [tuple(round(value, 6) for value in one["matrix"]) for one in cameras]
        self.assertEqual(len(set(matrices)), 3)

    def test_each_matrix_puts_its_eye_at_the_origin_and_looks_down_minus_z_at_its_target(self):
        for one in self.data["cameras"]:
            with self.subTest(camera=one["id"]):
                self.assertTrue(all(abs(value) < 1e-9 for value in one["eye"]), one["eye"])
                self.assertAlmostEqual(one["target"][0], 0)
                self.assertAlmostEqual(one["target"][1], 0)
                self.assertLess(one["target"][2], 0)

    def test_negative_control_the_same_camera_twice_gives_the_same_matrix(self):
        close = next(one for one in self.data["cameras"] if one["id"] == "close")
        self.assertEqual([round(value, 9) for value in close["matrix"]], [round(value, 9) for value in self.data["again"]])

    def test_the_overview_looks_down_from_above_and_the_side_view_from_low(self):
        by = {one["id"]: one["position"] for one in self.data["cameras"]}
        self.assertGreater(by["overview"][1], by["close"][1])
        self.assertGreater(by["close"][1], by["side"][1])

    def test_zoom_two_halves_the_distance_and_the_zoom_is_clamped(self):
        base = next(one for one in self.data["cameras"] if one["id"] == "overview")["position"]
        zoom = self.data["zoom"]
        self.assertAlmostEqual(math.dist(zoom["near"]["position"], zoom["near"]["target"]) * 2, math.dist(base, zoom["near"]["target"]))
        self.assertAlmostEqual(math.dist(zoom["far"]["position"], zoom["far"]["target"]), 2 * math.dist(base, zoom["far"]["target"]))
        self.assertAlmostEqual(math.dist(zoom["wild"]["position"], zoom["wild"]["target"]) * 3, math.dist(base, zoom["wild"]["target"]))
        self.assertEqual(zoom["unknown"], "overview")


class TestIslandFigures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_every_state_takes_its_pose(self):
        self.assertEqual(self.data["poses"], {"suspended": "sleep", "drained": "sleep", "phone": "talk", "talking": "talk", "carry": "carry", "read": "type", "cheer": "cheer",
                                              "unreachable": "think", "work0": "hammer", "work1": "push", "work2": "type", "wave": "wave", "idle": "stand", "mayday": "hammer",
                                              "sleepTalk": "sleep"})

    def test_a_walker_steps_walk_a_and_walk_b_in_turn(self):
        self.assertEqual(self.data["walk"], ["walk-a", "walk-b", "walk-a"])

    def test_a_suspended_agent_dreams_a_talker_gets_a_speech_bubble_and_a_mayday_sweats(self):
        fx = self.data["fx"]
        self.assertEqual((fx["suspended"], fx["talking"], fx["phone"], fx["mayday"], fx["cheer"], fx["unreachable"]), ("dream-cloud", "speech-bubble", "speech-bubble", "sweat", "sparkles", "thought-cloud"))

    def test_negative_control_a_drained_or_standing_figure_has_no_overlay(self):
        self.assertEqual((self.data["fx"]["drained"], self.data["fx"]["idle"]), (None, None))

    def test_each_camera_sees_its_angle_and_a_figure_walking_left_is_mirrored(self):
        self.assertEqual(self.data["views"], {"overview": [{"view": "top", "mirror": False}, {"view": "top", "mirror": True}],
                                              "close": [{"view": "front", "mirror": False}, {"view": "front", "mirror": True}],
                                              "side": [{"view": "side", "mirror": False}, {"view": "side", "mirror": True}]})

    def test_every_sprite_and_overlay_the_rules_pick_is_in_the_pose_table(self):
        self.assertFalse(set(self.data["names"]) - harbour.pose_names(table()))

    def test_the_url_carries_the_set_version_and_matches_the_route(self):
        self.assertTrue(harbour.POSE_ROUTE.fullmatch(self.data["url"]), self.data["url"])
        self.assertIn(f"/{table()['version']}/", self.data["url"])

    def test_the_face_lies_on_the_disc_measured_in_the_picture_drawn(self):
        faces = self.data["faces"]
        self.assertEqual(faces["front"], disc_of("robot-stand-front"))
        self.assertEqual(faces["side"], disc_of("robot-walk-a-side"))
        self.assertEqual(faces["human"], disc_of("human-sleep-top"))

    def test_the_face_is_exactly_as_big_as_the_disc_and_scales_with_the_figure_at_every_distance(self):
        for camera, scale in self.data["scale"].items():
            with self.subTest(camera=camera):
                self.assertAlmostEqual(scale["size"], 2 * 0.11 * scale["px"])
                self.assertAlmostEqual(scale["double"], 2 * scale["size"])
                self.assertTrue(within(scale["size"], 2 * 0.11 * scale["px"]))
        self.assertLess(self.data["scale"]["overview"]["size"], self.data["scale"]["close"]["size"])

    def test_negative_control_a_clamp_at_a_minimum_pixel_size_fails_at_the_overview_distance(self):
        overview = self.data["scale"]["overview"]
        self.assertFalse(within(max(CLAMP_PX, overview["size"]), 2 * 0.11 * overview["px"]))

    def test_negative_control_a_picture_without_a_measured_disc_gets_no_face(self):
        self.assertIsNone(self.data["faces"]["none"])

    def test_figures_bob_within_their_height_and_stand_still_under_reduced_motion(self):
        bob = self.data["bob"]
        self.assertEqual(bob["calm"], 0)
        self.assertTrue(all(0 <= value <= 0.035 + 1e-9 for value in bob["values"]))
        self.assertGreater(len({round(value, 6) for value in bob["values"]}), 2)
        self.assertGreater(bob["walking"], 0)

    def test_a_radio_post_shows_a_bubble_for_thirty_seconds_only(self):
        self.assertEqual(self.data["talkers"], ["s-ann"])

    def test_the_model_turns_into_actors_with_the_operator_waving_and_the_suspended_one_dreaming(self):
        actors = {one["id"]: one for one in self.data["actors"]}
        self.assertTrue(actors["operator:op"]["wave"])
        self.assertTrue(actors["agent:s-bob"]["talking"])
        self.assertEqual(actors["subagent:sub-1"]["role"], "apprentice")
        self.assertEqual(actors["person:kim"]["role"], "person")
        island = self.data["island"]
        self.assertEqual(island["agent:s-cid"], {"pose": "sleep", "fx": "dream-cloud"})
        self.assertEqual(island["agent:s-dee"], {"pose": "sleep", "fx": None})
        self.assertEqual(island["agent:s-bob"], {"pose": "talk", "fx": "speech-bubble"})
        self.assertEqual(island["agent:s-eve"]["pose"], "think")


class TestIslandStage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_the_conveyor_carries_every_repository_evenly_round_the_island_and_turns(self):
        cargo, limits = self.data["cargo"], self.data["limits"]
        self.assertEqual([one["repo"] for one in cargo["now"]], ["a", "b", "c", "d"])
        for one in cargo["now"]:
            self.assertAlmostEqual(math.hypot(one["x"], one["z"]), limits["belt"])
        self.assertGreater(limits["belt"], limits["island"])
        self.assertAlmostEqual(cargo["now"][1]["angle"] - cargo["now"][0]["angle"], math.pi / 2)
        self.assertNotAlmostEqual(cargo["later"][0]["angle"], cargo["now"][0]["angle"])
        self.assertEqual(cargo["none"], [])

    def test_negative_control_under_reduced_motion_the_belt_stands_still(self):
        self.assertEqual(self.data["cargo"]["calm"], self.data["cargo"]["now"])

    def test_one_ship_sails_per_running_process_kind_outside_the_belt(self):
        fleet = self.data["ships"]["fleet"]
        self.assertEqual([(one["kind"], one["count"]) for one in fleet], [("deploy", 1), ("gate", 2), ("job", 1)])
        for one in fleet:
            self.assertAlmostEqual(math.hypot(one["x"], one["z"]), self.data["limits"]["lane"])
        self.assertGreater(self.data["limits"]["lane"], self.data["limits"]["belt"])
        self.assertLess(self.data["limits"]["lane"], self.data["limits"]["sea"])
        self.assertEqual(self.data["ships"]["none"], [])

    def test_every_actor_stands_on_the_island_each_on_its_own_spot_and_only_walkers_move(self):
        places = self.data["places"]
        self.assertEqual(len(places), len(self.data["actors"]))
        self.assertEqual(self.data["spread"], len(places))
        for one in places:
            with self.subTest(actor=one["id"]):
                self.assertLess(one["r"], self.data["limits"]["island"])
                self.assertEqual(one["moving"] > 0, one["walking"])

    def test_figures_stand_on_the_hill_inside_its_radius_and_on_the_grass_outside(self):
        ground = self.data["ground"]
        self.assertEqual(ground["walker"], ground["hill"]["top"])
        self.assertEqual(ground["bench"], ground["grass"])
        self.assertGreater(ground["hill"]["top"], ground["grass"])

    def test_walkers_stroll_on_with_time_and_stand_under_reduced_motion(self):
        stroll = self.data["stroll"]
        self.assertNotAlmostEqual(stroll["now"]["x"], stroll["later"]["x"])
        self.assertAlmostEqual(stroll["calm"]["x"], stroll["now"]["x"])


class TestPoseAssets(unittest.TestCase):
    def test_every_listed_picture_exists_none_is_unlisted_and_the_version_matches_the_files(self):
        self.assertEqual(gaps(table(), FOLDER), {"unlisted": [], "missing": []})
        self.assertEqual(table()["version"], harbour.pose_version(FOLDER))

    def test_negative_control_a_dropped_and_a_stray_picture_and_a_changed_byte_are_found(self):
        with tempfile.TemporaryDirectory() as scratch:
            copy = Path(scratch) / "poses"
            shutil.copytree(FOLDER, copy)
            (copy / "robot-stand-front.webp").unlink()
            (copy / "robot-extra-front.webp").write_bytes(b"x")
            self.assertEqual(gaps(table(), copy), {"unlisted": ["robot-extra-front"], "missing": ["robot-stand-front"]})
            self.assertNotEqual(harbour.pose_version(copy), table()["version"])

    def test_the_pictures_are_downscaled_never_the_originals(self):
        self.assertTrue(all(path.stat().st_size < 64_000 for path in FOLDER.glob("*.webp")))


SPEC = importlib.util.spec_from_file_location("harbour_poses", REPO_ROOT / "scripts" / "harbour" / "poses.py")
TOOL = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(TOOL)
LISTING = """Objects (id: bounding-box centroid area mean-color):
  0: 170x256+0+0 85.1,134.2 39396 gray(0)
  1: 57x59+54+10 82.4,39.0 2637 gray(255)
  2: 36x45+36+73 55.2,95.4 819 gray(255)
  4: 14x30+104+76 111.0,91.8 113 gray(255)
"""
SMEAR = """Objects (id: bounding-box centroid area mean-color):
  0: 170x256+0+0 85.1,134.2 39396 gray(0)
  1: 120x30+20+10 80.0,25.0 900 gray(255)
  2: 8x8+30+200 34.0,204.0 50 gray(255)
"""


class TestFaceDiscs(unittest.TestCase):
    def test_the_largest_round_cream_blob_is_the_disc_in_fractions_of_the_picture(self):
        self.assertEqual(TOOL.disc(LISTING), {"x": round(82.5 / 170, 4), "y": round(39.5 / 256, 4), "r": round(29 / 256, 4), "aspect": round(170 / 256, 4)})

    def test_negative_control_a_smear_or_a_speck_is_no_disc(self):
        self.assertIsNone(TOOL.disc(SMEAR))
        self.assertIsNone(TOOL.disc(""))

    def test_every_figure_picture_has_a_disc_with_centre_and_radius_inside_the_picture(self):
        data = table()
        figures = {name for name in harbour.pose_names(data) if not name.startswith(f"{harbour.FX}-")}
        self.assertEqual(set(data["discs"]), figures)
        outside = [name for name, entry in data["discs"].items() if not TOOL.inside(entry)]
        self.assertEqual(outside, [])

    def test_negative_control_a_disc_moved_off_the_picture_is_outside(self):
        entry = table()["discs"]["robot-stand-front"]
        for moved in ({**entry, "x": 1.02}, {**entry, "y": -0.01}, {**entry, "x": entry["r"] / entry["aspect"] / 2}, {**entry, "r": 0}):
            with self.subTest(moved=moved):
                self.assertFalse(TOOL.inside(moved))

    @unittest.skipUnless(shutil.which("magick"), "no ImageMagick")
    def test_measuring_a_picture_again_gives_the_disc_the_table_holds(self):
        for name in ("robot-stand-front", "human-walk-b-side", "robot-sleep-top"):
            with self.subTest(name=name):
                listing = subprocess.run(TOOL.mask_command(FOLDER / f"{name}.webp"), capture_output=True, text=True, timeout=60, check=True).stdout
                self.assertEqual(TOOL.disc(listing), table()["discs"][name])


def pose_url(version: str, name: str) -> str:
    return f"/harbour/poses/{version}/{name}.webp"


class TestPoseRoute(HubCase):
    def test_a_listed_picture_comes_from_the_hubs_own_files_immutable(self):
        status, headers, body = self.get(pose_url(table()["version"], "robot-stand-front"))
        self.assertEqual(status, 200, body)
        self.assertEqual(headers["content-type"], harbour.TYPES["webp"])
        self.assertEqual(headers["cache-control"], bundles.CACHE)
        self.assertEqual(body, (FOLDER / "robot-stand-front.webp").read_bytes())

    def test_negative_control_a_wrong_version_an_unlisted_name_or_a_path_is_404(self):
        version = table()["version"]
        flipped = ("0" if version[0] != "0" else "1") + version[1:]
        for path in (pose_url(flipped, "robot-stand-front"), pose_url(version, "robot-fly-front"), pose_url(version, "../templates/app"), f"/harbour/poses/{version}/robot-stand-front.png"):
            with self.subTest(path=path):
                self.assertEqual(self.get(path)[0], 404)

    def test_a_listed_picture_missing_on_disk_is_404_and_breaks_nothing_else(self):
        with tempfile.TemporaryDirectory() as scratch, mock.patch.object(harbour, "pose_folder", lambda templates: Path(scratch)):
            self.assertEqual(self.get(pose_url(table()["version"], "fx-heart"))[0], 404)
            self.assertEqual(self.get("/api/state")[0], 200)


class TestPoseGate(SsoCase):
    def test_poses_hold_no_data_so_they_answer_without_a_session_while_the_api_stays_shut(self):
        self.configure()
        self.principal("Kevin", "internal", ["operator"], SUBJECT)
        self.assertEqual(self.read(pose_url(table()["version"], "human-wave-top"), None), 200)
        self.assertEqual(self.read(pose_url("0" * harbour.DIGEST, "human-wave-top"), None), 404)
        self.assertEqual(self.read("/api/state", None), 401)


if __name__ == "__main__":
    unittest.main()
