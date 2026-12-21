from __future__ import annotations

import functools
import json
import shutil
import unittest

from hub_support import HUB
from kvb_orchestrator.galaxy import citadel
from test_hub_galaxy_view import FEED, GALAXY, MINE, node_probe

TEMPLATES = HUB / "templates"
NOW = 1797540000
CASES = {"red": ["green", "red", "pending"], "amber": ["green", "pending", None], "green": ["green", "green"], "dark": [None, None]}
STAGES = ["night", "astronomical", "nautical", "civil", "golden", "day"]
ENGINE = {
    "furnaces": [{"core": 0, "load": 0.0, "flame": 0.1}, {"core": 2, "load": 100.0, "flame": 1.0}, {"core": 5, "load": 50.0, "flame": 0.55}],
    "tank": {"level": 0.63, "marks": [0.55, 0.8, 0.92]},
    "gauge": {"value": 0.0, "label": "no swap"},
    "dynamo": {"speed": None, "glow": None, "label": "no GPU reading"},
    "silos": [{"mount": "/", "fill": 0.5}, {"mount": "/home", "fill": 0.25}],
    "thermometer": {"temp": None, "label": "unknown", "tint": "neutral"},
    "machines": [{"id": "a", "name": "web", "turning": True}, {"id": "b", "name": "db", "turning": False}],
    "hidden": 0,
    "sign": None,
    "smoke": 0.42,
}
BUSY = {
    "tasks": [
        {"task": "build", "kind": "work", "status": "running", "start": 1, "end": None},
        {"task": "req-a", "kind": "requirement", "status": "queued", "start": None, "end": None},
        {"task": "req-b", "kind": "requirement", "status": "queued", "start": None, "end": None},
        {"task": "shipped", "kind": "work", "status": "done", "start": 1, "end": 2},
    ],
    "queue_jobs": [{"id": "gate-1", "status": "active"}, {"id": "gate-2", "status": "waiting"}, {"id": "gate-3", "status": "waiting"}],
    "graph": {"everyone": [{"id": "awake", "kind": "session"}, {"id": "asleep", "kind": "session"}, {"id": "visitor", "kind": "session", "scope": "external"}]},
    "presence": {"awake": "alive", "asleep": "sleeping"},
}
ROOM = {"engine": {"smoke": 0.42}, "archive": 120, "inbox": {"issues": 2, "requests": 1}}
INSPECTED = {"kanban-hall": "kanban board", "match-office": "card table", "queue-shipyard": "slipway winch", "radio-tower": "radio set", "archive": "shelves",
             "vault": "key stand", "ci-lighthouse": "lamp", "guest-pier": "guest book"}
THIRTEEN = ["match-office", "kanban-hall", "queue-shipyard", "radio-tower", "archive", "vault", "ci-lighthouse", "guest-pier", "engine-room", "break-room", "bunkhouse",
            "design-office", "goods-entrance"]
PROBE = r"""
const [dir, galaxy, inputText] = process.argv.slice(1);
const input = JSON.parse(inputText);
global.HarbourTint = require(`${dir}/harbour/view/tint.js`);
global.QueueTab = require(`${dir}/queuetab.js`);
global.HarbourModel = require(`${dir}/harbour/scene/model.js`);
global.Kanban = require(`${dir}/kanban.js`);
global.HarbourGalaxyOrrery = require(`${galaxy}/world/orrery.js`);
const W = require(`${galaxy}/world/world.js`);
const Z = require(`${galaxy}/world/citadel.js`);
const R = require(`${galaxy}/reads.js`);
const Nav = require(`${dir}/nav.js`);
const models = JSON.parse(require("fs").readFileSync(`${galaxy}/assets/models.json`, "utf8"));
const empty = W.build(null);
const look = (state, extra) => Z.island({state, world: empty, room: null, now: input.now, stage: "day", minutes: 720, mode: "light", ...extra});
const parts = (town, id, name) => town.buildings.find((one) => one.id === id).pieces.filter((part) => part.name === name);
const out = {};
out.windows = [0, 3, 14].map((cards) => parts(look({badges: {tasks: cards}}), "match-office", "sign-window").length);
out.officeNames = [3, 14].map((cards) => look({badges: {tasks: cards}}).buildings.find((one) => one.id === "match-office").name);
out.beams = Object.fromEntries(Object.entries(input.feeds).map(([key, feed]) => {
  const town = look({}, {world: W.build(feed)});
  const lighthouse = town.buildings.find((one) => one.id === "ci-lighthouse");
  return [key, {beam: lighthouse.beam, drawn: parts(town, "ci-lighthouse", "sign-beam").map((part) => part.signal)}];
}));
const radio = (rows) => {
  const tower = look({radio: rows}).buildings.find((one) => one.id === "radio-tower");
  return {beam: tower.beam, red: tower.pieces.filter((part) => part.name === "sign-light" && part.signal === "red").length};
};
out.radio = {
  mayday: radio([{ts: input.now - 30, class: "mayday", source: "a"}]),
  old: radio([{ts: input.now - 61, class: "mayday", source: "a"}]),
  post: radio([{ts: input.now - 5, class: "post", source: "a"}]),
  ahead: radio([{ts: input.now + 5, class: "mayday", source: "a"}]),
};
out.seals = [1, 0].map((open) => parts(look({leaks: {open}}), "vault", "sign-seal").map((part) => part.signal));
out.vaultBeam = [1, 0].map((open) => look({leaks: {open}}).buildings.find((one) => one.id === "vault").beam);
const lanterns = (extra) => look({}, extra).buildings.map((one) => one.pieces.filter((part) => part.name === "lantern").length);
out.stages = Object.fromEntries(input.stages.map((stage) => [stage, lanterns({stage})]));
out.unstaged = {midnight: lanterns({stage: "", minutes: 0, mode: "dark"}), noon: lanterns({stage: "", minutes: 720, mode: "light"})};
out.buildings = Z.BUILDINGS.map((spec) => spec.id);
out.island = look({}).buildings.map((one) => ({id: one.id, model: one.model, name: one.name, label: one.label}));
out.table = Z.TABLE;
out.interiors = Object.fromEntries(Z.BUILDINGS.map((spec) => {
  const room = Z.interior(spec.id, {state: {}, world: empty, room: null, now: input.now, stage: "day", minutes: 720, mode: "light"});
  return [spec.id, {objects: room.buildings.filter((one) => one.kind === "object").map((one) => one.label), spots: room.buildings.filter((one) => one.spot !== false).length,
    shell: room.buildings.filter((one) => one.spot === false).map((one) => one.model)}];
}));
const engine = Z.interior(Z.ENGINE, {state: {}, world: empty, room: {engine: input.engine}, now: input.now, stage: "day", minutes: 720, mode: "light"});
out.engine = {
  furnaces: engine.buildings.filter((one) => one.id.startsWith(`${Z.ENGINE}:furnace-`)).map((one) => one.pieces.find((part) => part.name === "sign-flame").size[1]),
  machines: engine.buildings.filter((one) => one.id.startsWith(`${Z.ENGINE}:machine-`)).map((one) => one.turning),
  silos: engine.buildings.filter((one) => one.id.startsWith(`${Z.ENGINE}:silo-`)).length,
  marks: engine.buildings.find((one) => one.id === `${Z.ENGINE}:tank`).pieces.filter((part) => part.name === "sign-mark").length,
  dynamo: engine.buildings.find((one) => one.id === `${Z.ENGINE}:dynamo`).turning,
};
const inside = (engine) => Z.interior(Z.ENGINE, {state: {}, world: empty, room: {engine}, now: input.now, stage: "day", minutes: 720, mode: "light"});
const thingOf = (town, id) => town.buildings.find((one) => one.id === `${Z.ENGINE}:${id}`) || null;
const floorOf = (town) => town.buildings.find((one) => one.kind === "room").pieces[0].paper;
const levelOf = (level) => thingOf(inside({...input.engine, tank: {level, marks: []}}), "tank").pieces.find((part) => part.name === "sign-level").size[1];
const bare = inside({});
out.drawnEngine = {
  furnaces: engine.buildings.filter((one) => one.id.startsWith(`${Z.ENGINE}:furnace-`)).map((one) => one.id),
  silos: engine.buildings.filter((one) => one.id.startsWith(`${Z.ENGINE}:silo-`)).map((one) => one.name),
  levels: [0.2, 0.5, 0.8].map(levelOf),
  floors: Object.fromEntries(Object.entries({missing: undefined, neutral: "neutral", cool: "cool", warm: "warm", hot: "hot"})
    .map(([key, tint]) => [key, floorOf(inside({...input.engine, thermometer: tint ? {temp: 50, label: "50 °C", tint} : undefined}))])),
  bare: ["gauge", "dynamo", "thermometer"].map((id) => thingOf(bare, id).name),
};
out.models = models.models.map((one) => one.name);
out.opens = Object.fromEntries(Z.BUILDINGS.map((spec) => [spec.id, Z.opens(spec.id)]));
out.screens = [...Nav.TABS.map(([id]) => id), ...Object.keys(Nav.PANES)];
out.views = Object.fromEntries(Object.values(out.opens).filter(Boolean).map(([screen]) => [screen, Nav.viewsOf(screen).map(([id]) => id)]));
const counted = (room) => {
  const sign = Z.signs({state: input.busy, world: empty, room, now: input.now});
  const drawn = Object.fromEntries(look(input.busy, {room}).buildings.map((one) => [one.id, one.pieces.filter((part) => part.name.startsWith("sign-")).length]));
  return {panels: sign["kanban-hall"].panels.map((panel) => [panel.id, panel.count]), hulls: sign["queue-shipyard"].hulls, anchored: sign["queue-shipyard"].anchored,
    shelves: sign.archive.shelves, guests: sign["guest-pier"].guests, smoke: sign["engine-room"].smoke, idle: sign["break-room"].figures, asleep: sign.bunkhouse.figures,
    sheets: sign["design-office"].sheets, crates: sign["goods-entrance"].crates, drawn};
};
out.counts = {read: counted(input.room), unread: counted(null)};
out.reads = {surface: R.surface(Z.ID).url, z2: R.plan("z2", Z.ID).map((one) => one.url), z3: R.plan("z3", Z.ID).map((one) => one.url), planet: R.surface(input.planet).url};
out.doors = Object.fromEntries(Z.BUILDINGS.map((spec) => [spec.id, {door: Z.door(spec.id), at: spec.offset}]));
process.stdout.write(JSON.stringify(out));
"""


PAGE = r"""
const [dir, galaxy, feedText] = process.argv.slice(1);
const fs = require("fs");
global.HarbourTint = require(`${dir}/harbour/view/tint.js`);
global.QueueTab = require(`${dir}/queuetab.js`);
global.HarbourModel = require(`${dir}/harbour/scene/model.js`);
global.Kanban = require(`${dir}/kanban.js`);
global.HarbourGalaxyOrrery = require(`${galaxy}/world/orrery.js`);
Object.assign(global, {HarbourGalaxyWorld: require(`${galaxy}/world/world.js`), HarbourGalaxySurface: require(`${galaxy}/world/surface.js`), HarbourGalaxyReads: require(`${galaxy}/reads.js`),
  HarbourGalaxyTiers: require(`${galaxy}/tiers.js`), HarbourGalaxyCamera: require(`${galaxy}/camera.js`), HarbourGalaxyCitadel: require(`${galaxy}/world/citadel.js`), HARBOUR_READ_MS: 15000});
global.document = {hidden: false, documentElement: {dataset: {cosmosStage: "night", mode: "dark"}}};
global.window = {requestAnimationFrame: () => 1};
const body = ["page.js", "input.js", "world/visit.js"].map((name) => fs.readFileSync(`${galaxy}/${name}`, "utf8")).join("\n");
const state = {badges: {tasks: 2}};
const page = new Function("state", `${body}\nreturn {galaxyView, galaxyLevel, galaxyTake, galaxyDraw};`)(state);
const writes = [];
const dataset = new Proxy({}, {set: (target, key, value) => {
  writes.push(key);
  target[key] = value;
  return true;
}});
const lands = [];
const windows = () => lands.map((town) => town.buildings.find((one) => one.id === "match-office").pieces.filter((part) => part.name === "sign-window").length);
Object.assign(page.galaxyView, {dom: {screen: {dataset}, stage: {isConnected: true}}, scene: {sync: () => null, land: (town) => lands.push(town)}, surface: {id: "citadel", inside: null, town: null},
  level: "z2", sun: null});
[1, 2, 3].forEach(() => page.galaxyLevel());
const out = {buildingWrites: writes.filter((key) => key === "building").length};
page.galaxyTake({kind: "galaxy", url: "/api/galaxy"}, {ok: true, status: 200, data: JSON.parse(feedText)});
out.afterFeed = windows();
state.badges.tasks = 5;
page.galaxyDraw();
out.afterState = windows();
process.stdout.write(JSON.stringify(out));
"""


def feed_of(cis: list) -> dict:
    """
    Args:
        cis: The CI state of each planet: green, red, pending or None.

    Returns:
        A galaxy feed of FEED's suns with one planet per state and nothing else.
    """
    planet = FEED["planets"][0]
    planets = [{**planet, "id": f"{MINE}/repo-{index}", "ci": ci, "orbit": {"ring": 1, "slot": index}} for index, ci in enumerate(cis)]
    return {**FEED, "planets": planets, "moons": [], "ships": [], "stations": []}


@functools.cache
def probed() -> dict:
    payload = {"now": NOW, "feeds": {key: feed_of(cis) for key, cis in CASES.items()}, "stages": STAGES, "engine": ENGINE, "planet": FEED["planets"][0]["id"], "busy": BUSY,
               "room": ROOM}
    return node_probe(PROBE, str(TEMPLATES), str(GALAXY), json.dumps(payload))


@unittest.skipUnless(shutil.which("node"), "no node")
class TestCitadelPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node_probe(PAGE, str(TEMPLATES), str(GALAXY), json.dumps(FEED))

    def test_the_building_mark_is_written_once_not_every_frame(self):
        self.assertEqual(self.data["buildingWrites"], 1)

    def test_the_feed_read_and_a_new_hub_state_redraw_the_signs_of_the_citadel(self):
        self.assertEqual(self.data["afterFeed"][-1:], [2])
        self.assertEqual(self.data["afterState"][-1:], [5])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestBuildingSigns(unittest.TestCase):
    def setUp(self):
        self.data = probed()

    def test_three_open_match_cards_light_three_windows_and_fourteen_light_twelve(self):
        self.assertEqual(self.data["windows"], [0, 3, 12])

    def test_the_match_office_spot_names_the_count_it_reads(self):
        three, fourteen = self.data["officeNames"]
        self.assertIn("3", three)
        self.assertIn("14", fourteen)
        self.assertNotEqual(three, fourteen)

    def test_the_beam_is_red_amber_green_or_dark_by_the_worst_planet_ci(self):
        beams = self.data["beams"]
        self.assertEqual({key: beams[key]["beam"] for key in CASES}, {"red": "red", "amber": "amber", "green": "green", "dark": None})
        self.assertEqual({key: beams[key]["drawn"] for key in CASES}, {"red": ["red"], "amber": ["amber"], "green": ["green"], "dark": []})

    def test_a_mayday_within_the_last_minute_turns_the_radio_tower_red(self):
        self.assertEqual(self.data["radio"]["mayday"], {"beam": "red", "red": 1})

    def test_a_mayday_older_than_a_minute_a_plain_post_or_one_ahead_of_the_clock_leaves_it_unlit(self):
        radio = self.data["radio"]
        self.assertEqual([radio[key]["beam"] for key in ("old", "post", "ahead")], [None, None, None])
        self.assertEqual([radio[key]["red"] for key in ("old", "post", "ahead")], [0, 0, 0])

    def test_one_open_leak_shows_one_red_seal_and_none_shows_none(self):
        self.assertEqual(self.data["seals"], [["red"], []])
        self.assertEqual(self.data["vaultBeam"], ["red", None])

    def test_every_other_sign_counts_what_the_state_and_the_citadel_read_carry_and_draws_that_many_parts(self):
        read = self.data["counts"]["read"]
        self.assertEqual(read["panels"], [["queued", 2], ["running", 1], ["done", 1]])
        self.assertEqual((read["hulls"], read["anchored"]), (1, 2))
        self.assertEqual((read["guests"], read["idle"], read["asleep"], read["sheets"]), (1, 1, 1, 2))
        self.assertEqual((read["shelves"], read["crates"], read["smoke"]), (3, 3, ROOM["engine"]["smoke"]))
        drawn = read["drawn"]
        self.assertEqual(drawn["queue-shipyard"], read["hulls"] + read["anchored"])
        self.assertEqual(drawn["kanban-hall"], len(read["panels"]))
        self.assertEqual([drawn[key] for key in ("archive", "guest-pier", "break-room", "bunkhouse", "design-office", "goods-entrance")],
                         [read[key] for key in ("shelves", "guests", "idle", "asleep", "sheets", "crates")])

    def test_an_unread_citadel_shows_no_shelves_crates_or_smoke(self):
        unread = self.data["counts"]["unread"]
        self.assertEqual((unread["shelves"], unread["crates"], unread["smoke"]), (0, 0, None))
        self.assertLess(unread["drawn"]["engine-room"], self.data["counts"]["read"]["drawn"]["engine-room"])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestLightLayer(unittest.TestCase):
    def setUp(self):
        self.data = probed()

    def test_night_and_the_twilights_light_every_lantern_and_golden_hour_and_day_none(self):
        count = len(self.data["buildings"])
        lit = {stage: [1] * count for stage in ("night", "astronomical", "nautical", "civil")}
        dark = {stage: [0] * count for stage in ("golden", "day")}
        self.assertEqual(self.data["stages"], {**lit, **dark})

    def test_without_a_cosmos_stage_the_tint_of_the_hour_decides(self):
        count = len(self.data["buildings"])
        self.assertEqual(self.data["unstaged"], {"midnight": [1] * count, "noon": [0] * count})


@unittest.skipUnless(shutil.which("node"), "no node")
class TestIsland(unittest.TestCase):
    def setUp(self):
        self.data = probed()

    def test_thirteen_buildings_each_with_a_model_of_the_registry_and_a_spot_name_with_its_label(self):
        island = self.data["island"]
        self.assertEqual(len(island), 13)
        self.assertEqual(len({one["id"] for one in island}), 13)
        for one in island:
            with self.subTest(building=one["id"]):
                self.assertIn(one["model"], self.data["models"])
                self.assertTrue(one["name"].startswith(f"{one['label']} · "))

    def test_every_building_but_the_engine_room_opens_a_known_hub_page(self):
        for building, page in self.data["opens"].items():
            with self.subTest(building=building):
                if building == "engine-room":
                    self.assertIsNone(page)
                    continue
                screen, view = page
                self.assertIn(screen, self.data["screens"])
                self.assertTrue(view is None or view in self.data["views"][screen])

    def test_the_citadel_reads_its_own_route_in_the_two_request_cycle_and_planets_keep_theirs(self):
        reads = self.data["reads"]
        self.assertEqual(reads["surface"], citadel.ROUTE)
        self.assertEqual(reads["z2"], ["/api/galaxy", citadel.ROUTE])
        self.assertEqual(reads["z3"], reads["z2"])
        self.assertNotEqual(reads["planet"], citadel.ROUTE)

    def test_every_door_stands_in_front_of_its_building(self):
        for building, place in self.data["doors"].items():
            with self.subTest(building=building):
                self.assertEqual(place["door"][0], place["at"][0])
                self.assertGreater(place["door"][1], place["at"][1])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestInteriors(unittest.TestCase):
    def setUp(self):
        self.data = probed()

    def test_each_of_the_thirteen_buildings_has_an_interior_with_an_inspectable_object_of_the_table(self):
        table = self.data["table"]
        self.assertEqual(sorted(table), sorted(THIRTEEN))
        self.assertEqual(sorted(self.data["interiors"]), sorted(THIRTEEN))
        for building, room in self.data["interiors"].items():
            with self.subTest(building=building):
                self.assertTrue(room["objects"])
                self.assertEqual(room["objects"], table[building]["objects"])
                self.assertEqual(room["shell"], [table[building]["interior"]])
                self.assertIn(table[building]["interior"], self.data["models"])
                self.assertEqual(room["spots"], len(room["objects"]))

    def test_the_inspectable_objects_of_decision_6_stand_in_their_rooms(self):
        for building, inspected in INSPECTED.items():
            with self.subTest(building=building):
                self.assertIn(inspected, [label.lower() for label in self.data["interiors"][building]["objects"]])

    def test_the_read_engine_room_draws_a_furnace_per_core_a_silo_per_disk_and_turning_machines(self):
        engine = self.data["engine"]
        heights = dict(zip((furnace["flame"] for furnace in ENGINE["furnaces"]), engine["furnaces"], strict=True))
        self.assertEqual(len(set(heights.values())), len(ENGINE["furnaces"]))
        self.assertEqual([heights[flame] for flame in sorted(heights)], sorted(heights.values()))
        self.assertEqual(self.data["drawnEngine"]["furnaces"], [f"engine-room:furnace-{furnace['core']}" for furnace in ENGINE["furnaces"]])
        self.assertEqual(engine["machines"], [True, False])
        self.assertEqual(engine["silos"], len(ENGINE["silos"]))
        self.assertEqual(engine["marks"], len(ENGINE["tank"]["marks"]))
        self.assertFalse(engine["dynamo"])

    def test_the_tank_level_follows_the_ram_share(self):
        low, middle, high = self.data["drawnEngine"]["levels"]
        self.assertLess(low, middle)
        self.assertAlmostEqual(middle - low, high - middle)

    def test_each_silo_names_its_own_fill(self):
        for name, disk in zip(self.data["drawnEngine"]["silos"], ENGINE["silos"], strict=True):
            with self.subTest(mount=disk["mount"]):
                self.assertIn(disk["mount"], name)
                self.assertIn(f"{round(disk['fill'] * 100)} %", name)

    def test_an_unknown_heat_floors_the_room_in_the_neutral_tint_and_a_reading_changes_it(self):
        floors = self.data["drawnEngine"]["floors"]
        self.assertEqual(floors["missing"], floors["neutral"])
        self.assertEqual(len({floors[key] for key in ("neutral", "cool", "warm", "hot")}), 4)

    def test_an_engine_room_without_readings_says_so_never_undefined(self):
        gauge, dynamo, thermometer = self.data["drawnEngine"]["bare"]
        self.assertTrue(gauge.endswith("· unknown"), gauge)
        self.assertTrue(dynamo.endswith("· no GPU reading"), dynamo)
        self.assertTrue(thermometer.endswith("· unknown"), thermometer)


if __name__ == "__main__":
    unittest.main()
