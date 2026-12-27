from __future__ import annotations

import functools
import json
import math
import subprocess
import unittest

from harbour_support import LAYOUT
from hub_support import HUB

TEMPLATES = HUB / "templates"
HARBOUR = TEMPLATES / "harbour"
SOURCES = [HARBOUR / "registry.js", HARBOUR / "view" / "camera.js", HARBOUR / "view" / "tint.js", HARBOUR / "view" / "atlas.js", HARBOUR / "view" / "weather.js",
           TEMPLATES / "queuetab.js", HARBOUR / "scene" / "model.js", HARBOUR / "scene" / "layout.js", HARBOUR / "scene" / "sprites.json"]
PROBE = LAYOUT + r"""
const fs = require("fs");
const [registryPath, cameraPath, tintPath, atlasPath, weatherPath, tabPath, modelPath, layoutPath, spritesPath] = process.argv.slice(1);
global.HarbourRegistry = require(registryPath);
global.HarbourCamera = require(cameraPath);
global.HarbourTint = require(tintPath);
const T = global.HarbourTint;
const A = require(atlasPath);
const W = require(weatherPath);
global.QueueTab = require(tabPath);
const M = require(modelPath);
const L = harbourLayout(layoutPath);
const table = JSON.parse(fs.readFileSync(spritesPath, "utf8"));
const entries = new Map(table.sprites.map((entry) => [entry.name, entry]));
const told = [];
HarbourRegistry.onError((title) => told.push(title));

(async () => {
  const out = {};
  const pick = ({key, night, lamps, glow, sky}) => ({key, night, lamps, glow, sky});
  const times = {midnight: 0, dawn: 390, noon: 720, afternoon: 725, dusk: 1170};
  out.tint = Object.fromEntries(["light", "dark"].map((mode) => [mode, Object.fromEntries(Object.entries(times).map(([name, minutes]) => [name, pick(T.at(minutes, mode))]))]));
  out.white = {noon: T.colour([255, 255, 255], T.at(720, "light")), night: T.colour([255, 255, 255], T.at(0, "dark"))};
  const lamp = [240, 160, 60, 255];
  const pixel = (tint, lit) => Array.from(T.pixels(new Uint8ClampedArray(lamp), lit ? new Uint8ClampedArray(lamp) : null, tint));
  out.lamp = {colour: lamp, night: {lit: pixel(T.at(0, "dark"), true), plain: pixel(T.at(0, "dark"), false)}, day: {lit: pixel(T.at(720, "light"), true), plain: pixel(T.at(720, "light"), false)}};
  out.haze = Array.from(T.pixels(new Uint8ClampedArray([0, 0, 0, 255]), null, T.at(720, "light"), 1, [10, 20, 30]));
  out.clear = Array.from(T.pixels(new Uint8ClampedArray([12, 34, 56, 0]), null, T.at(0, "dark")));
  out.change = {noon: T.change(new Date(2026, 0, 1, 12, 0, 30), "light"), before: T.change(new Date(2026, 0, 1, 18, 5, 0), "light")};

  const office = entries.get("harbour-office");
  const level = "Z1";
  const urls = {art: A.url(office, level, false, table.art.format), lamps: A.url(office, level, true, table.art.format), none: A.url(office, "Z9", false, table.art.format)};
  const box = (sprite, x) => ({sprite, x, y: 0, w: 4, h: 4});
  out.atlas = {urls, hash: office.art[level], parsed: [urls.art, urls.lamps, "/harbour/atlas/z1/harbour-office", "/api/state"].map((one) => A.parse(one)),
    tiles: A.tiles([box("harbour-office", 0), box("crate-stack", 5), box("pier", 500), box("harbour-office", 10)], {x0: -1, y0: -1, x1: 40, y1: 40}, 1, table)
      .map(({key, url, lamps}) => ({key, url: Boolean(url), lamps: Boolean(lamps)}))};

  const image = (rgba) => ({width: 2, height: 1, data: new Uint8ClampedArray([...rgba, ...rgba])});
  const canvasOf = (width, height) => {
    let buffer = new Uint8ClampedArray(width * height * 4);
    const canvas = {width, height, read: () => Array.from(buffer.slice(0, 4))};
    canvas.getContext = () => ({
      drawImage: (picture) => {
        buffer = new Uint8ClampedArray(picture.data);
      },
      getImageData: () => ({data: new Uint8ClampedArray(buffer)}),
      putImageData: (data) => {
        buffer = data.data;
      },
      clearRect: () => {
        buffer = new Uint8ClampedArray(width * height * 4);
      },
    });
    return canvas;
  };
  let clock = 0;
  const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
  const pictures = {"/a": image(lamp), "/a.lamps": image(lamp), "/b": image([100, 100, 100, 255])};
  const asked = [];
  const source = (url) => {
    asked.push(url);
    return pictures[url] ? Promise.resolve(pictures[url]) : Promise.reject(new Error(`${url}: 404`));
  };
  const store = A.store(source, canvasOf, () => {
    clock += A.BUDGET_MS + 1;
    return clock;
  });
  const loaded = [];
  store.want([{key: "Z1/a", url: "/a", lamps: "/a.lamps"}, {key: "Z1/b", url: "/b", lamps: null}, {key: "Z1/gone", url: "/gone", lamps: null}, {key: "Z1/unlisted", url: null, lamps: null},
    {key: "Z1/hidden", url: "/hidden", lamps: null}], (tile) => loaded.push(tile.key));
  store.want([{key: "Z1/gone", url: "/gone", lamps: null}], () => null);
  const offered = [...asked];
  const unloaded = ["Z1/a", "Z1/b", "Z1/gone", "Z1/unlisted", "Z1/gone"].map((key) => store.image(key));
  await tick();
  out.store = {offered, unloaded, asked: [...asked].sort(), loaded: [...loaded], raw: store.image("Z1/a") === pictures["/a"], missing: store.image("Z1/gone"),
    told: told.filter((title) => title.startsWith("Harbour picture")), failed: store.failed().sort()};
  const night = T.at(0, "dark");
  store.light(night);
  const first = store.image("Z1/a");
  const again = store.image("Z1/a");
  const other = store.image("Z1/b");
  const behind = store.behind();
  store.light(night);
  const later = store.image("Z1/b");
  const settled = store.behind();
  store.light(T.at(720, "light"));
  const day = store.image("Z1/b");
  const stale = store.image("Z1/a");
  store.light(T.at(720, "light"));
  const lampsOff = store.image("Z1/a");
  out.tinted = {night: first.read(), same: first === again, other, behind, later: Boolean(later), settled, day: Boolean(day), stale: stale === first, off: lampsOff.read()};
  store.light(T.at(720, "light"));
  const kept = store.image("Z1/a") === lampsOff;
  const loads = (url) => asked.filter((one) => one === url).length;
  const before = {a: loads("/a"), gone: loads("/gone")};
  store.image("Z1/gone");
  const retried = loads("/gone") - before.gone;
  store.release();
  const forgotten = store.failed();
  const gone = store.image("Z1/a");
  store.image("Z1/gone");
  await tick();
  store.light(T.at(720, "light"));
  const back = store.image("Z1/a");
  out.released = {kept, gone, refetched: loads("/a") - before.a, fresh: Boolean(back) && back !== lampsOff};
  out.forgot = {retried, forgotten, again: loads("/gone") - before.gone};
  const landed = async (twice) => {
    const from = loaded.filter((key) => key === "Z1/b").length;
    store.release();
    store.image("Z1/b");
    if (twice) {
      store.release();
    }
    await tick();
    return loaded.filter((key) => key === "Z1/b").length - from;
  };
  out.landed = {kept: await landed(false), dropped: await landed(true)};

  const decode = async (frames) => {
    const counts = {};
    const pool = A.store((url) => {
      counts[url] = (counts[url] || 0) + 1;
      return Promise.resolve({width: A.PIXELS / 2000, height: 1000});
    }, canvasOf, () => 0);
    pool.want(["a", "b", "c"].map((key) => ({key, url: `/${key}`, lamps: null})), () => null);
    for (const keys of frames) {
      pool.light(null);
      keys.forEach((key) => pool.image(key));
      await tick();
    }
    const fetched = {...counts};
    const kept = ["a", "b", "c"].filter((key) => pool.image(key) !== null);
    await tick();
    return {fetched, kept, again: counts};
  };
  out.decoded = {older: await decode([["a"], ["a", "b"], ["c"]]), drawn: await decode([["a"], ["a", "b"], ["a", "c"]])};

  const state = (direction, extra = {}) => ({condition: "rain", cloud: 1, rain: 4, snow: 0, wind: {speed: 15, gust: 20, direction}, fog: 0.5, thunder: false, cell: "52.5/13.4", credit: "Weather: e2e", ...extra});
  const hostile = {get wind() {
    throw new Error("hostile weather");
  }};
  out.weather = {none: [W.read(null), W.read(undefined), W.read({}), W.read({wind: {speed: "x", direction: 1}}), W.read(hostile)], east: W.read(state(90)), west: W.read(state(270)), south: W.read(state(90, {cell: "-33.9/18.4"}))};
  out.lean = {east: W.lean(W.read(state(90))), west: W.lean(W.read(state(270))), none: W.lean(null)};
  const rect = {x0: 0, y0: 20, x1: 40, y1: 48};
  const streaks = (weather) => W.streaks(weather, rect, 1234);
  out.streaks = {rain: streaks(W.read(state(90))).length, heavy: streaks(W.read(state(90, {rain: 16}))).length, dry: streaks(W.read(state(90, {rain: 0}))).length, none: streaks(null).length,
    inside: streaks(W.read(state(90))).every((one) => one.x0 >= rect.x0 && one.x0 <= rect.x1 && one.y0 >= rect.y0 && one.y0 <= rect.y1)};
  out.fog = [W.fog(W.read(state(90))), W.fog(null)];
  out.pennant = {calm: W.pennant(null, 0)[1], east: W.pennant(W.read(state(90)), 0)[1], west: W.pennant(W.read(state(270)), 0)[1]};
  const target = {handlers: [], addEventListener(name, run) {
    this.handlers.push([name, run]);
  }, removeEventListener(name, run) {
    this.handlers = this.handlers.filter((one) => one[1] !== run);
  }, fire(name, detail) {
    this.handlers.filter((one) => one[0] === name).forEach((one) => one[1]({detail}));
  }};
  const heard = [];
  const stop = W.listen(target, (weather) => heard.push(weather && Math.round(weather.x)));
  target.fire(W.EVENT, state(90));
  target.fire("weather:open", state(90));
  target.fire(W.EVENT, null);
  target.handlers.forEach((one) => one[1]({get detail() {
    throw new Error("hostile event");
  }}));
  stop();
  target.fire(W.EVENT, state(270));
  out.listened = heard;

  const job = (id, status, position, extra = {}) => ({id, kind: "gate", agent: "Ann", session: "s-ann", task: "t", status, position, reason: "", eta_s: null, override: false, class: "feature", ...extra});
  const nodes = [{id: "op", kind: "operator", label: "Operator"}, ...["ann", "bob", "cid", "dee", "ura", "fay"].map((name) => ({id: `s-${name}`, kind: "session", label: name})),
    {id: "sub-1", kind: "subagent", label: "Helper", parent: "s-ann"}, {id: "sub-2", kind: "subagent", label: "Idle helper", parent: "s-cid"}];
  const hub = {
    graph: {everyone: nodes},
    humans: {people: [{id: "kim", kind: "person", label: "Kim"}, {id: "eve", kind: "person", label: "Eve", scope: "external"}]},
    presence: {"s-ann": "working", "s-bob": "working", "s-cid": "alive", "s-dee": "sleeping", "s-ura": "unreachable", "s-fay": "working"},
    tasks: ["ann", "bob", "ura", "fay"].map((name) => ({task: `t-${name}`, worker: name, repo: "alpha"})),
    queue_jobs: [job("a1", "active", null), job("w1", "waiting", 1), job("w2", "waiting", 2, {barrier: true}), job("w3", "waiting", 3)],
  };
  const view = {repos: ["alpha", "beta", "gamma"], memory: "ok"};
  const lay = (stored) => {
    const built = L.place(M.build({state: hub, harbour: view}), table, stored);
    return {piers: built.piers, world: built.world, sprites: built.sprites.map(({id, sprite, state: bound, x, y, w, h, depth}) => ({id, sprite, state: bound, x, y, w, h, depth})),
      entities: built.entities.map(({id, kind, box, hall, avatar}) => ({id, kind, box, hall: hall || null, avatar: avatar || null}))};
  };
  out.rows = L.rows((name) => entries.get(name));
  out.home = lay({});
  out.moved = lay({piers: {beta: 1, gamma: 2}, halls: {forge: 4}});
  const far = {piers: {alpha: -45, gamma: 45}, halls: {bunkhouse: 45, lighthouse: -45}};
  out.far = lay(far);
  const quayRule = global.HarbourQuay;
  global.HarbourQuay = {EDGE: quayRule.EDGE, settle: (lots) => new Map(lots.map((lot) => [lot.id, {x: lot.x + (lot.by === null ? 0 : lot.by), displaced: 0}]))};
  out.unsettled = lay(far);
  global.HarbourQuay = quayRule;
  out.hulls = ["ship-keel", "ship-ribs", "ship-hull"].map((name) => entries.get(name).world[1]);
  out.ships = Math.min(...table.sprites.filter((entry) => entry.group === "ship").map((entry) => entry.depth));
  out.floor = 0.3;
  process.stdout.write(JSON.stringify(out));
})();
"""
FIGURES = ("robot-", "apprentice-", "human-")


@functools.cache
def probed() -> dict:
    done = subprocess.run(["node", "-e", PROBE, *map(str, SOURCES)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


def crosses(box: dict, other: dict) -> bool:
    """Returns:
        Whether the two world boxes {x, y, w, h} share an area, touching edges
        not counted.
    """
    gap = 1e-6
    return box["x"] + gap < other["x"] + other["w"] and other["x"] + gap < box["x"] + box["w"] and box["y"] + gap < other["y"] + other["h"] and other["y"] + gap < box["y"] + box["h"]


class TestHarbourTint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_the_tint_follows_the_local_time_from_day_to_night(self):
        light, dark = self.data["tint"]["light"], self.data["tint"]["dark"]
        self.assertEqual((light["noon"]["night"], light["noon"]["lamps"], light["noon"]["glow"]), (0, 0, 0))
        self.assertEqual((dark["midnight"]["night"], dark["midnight"]["lamps"]), (1, 1))
        self.assertGreater(dark["midnight"]["glow"], 0)
        self.assertTrue(0 < light["dusk"]["night"] < light["midnight"]["night"])
        self.assertTrue(0 < light["dawn"]["night"] < light["midnight"]["night"])
        self.assertGreater(sum(light["noon"]["sky"][0]), sum(dark["midnight"]["sky"][0]))

    def test_the_theme_shifts_the_tint_the_dark_one_never_full_day_the_light_one_never_full_night(self):
        light, dark = self.data["tint"]["light"], self.data["tint"]["dark"]
        self.assertGreater(dark["noon"]["night"], light["noon"]["night"])
        self.assertLess(light["midnight"]["night"], dark["midnight"]["night"])

    def test_moments_of_one_step_share_a_tint_and_a_later_step_changes_it(self):
        light = self.data["tint"]["light"]
        self.assertEqual(light["noon"]["key"], light["afternoon"]["key"])
        self.assertNotEqual(light["noon"]["key"], light["dusk"]["key"])

    def test_the_night_darkens_and_blues_white(self):
        noon, night = self.data["white"]["noon"], self.data["white"]["night"]
        self.assertGreater(sum(noon), 2 * sum(night))
        self.assertGreater(night[2], night[0])

    def test_lamps_keep_their_colour_by_night_and_are_off_by_day(self):
        lamp, night, day = self.data["lamp"]["colour"], self.data["lamp"]["night"], self.data["lamp"]["day"]
        self.assertTrue(all(abs(a - b) <= 1 for a, b in zip(night["lit"], lamp, strict=True)), night)
        self.assertLess(sum(day["lit"][:3]), sum(day["plain"][:3]))
        self.assertLess(max(day["lit"][:3]) - min(day["lit"][:3]), max(day["plain"][:3]) - min(day["plain"][:3]))

    def test_negative_control_without_a_mask_the_night_darkens_the_same_pixel(self):
        night = self.data["lamp"]["night"]
        self.assertLess(sum(night["plain"][:3]), sum(self.data["lamp"]["colour"][:3]) / 2)

    def test_haze_fades_to_its_colour_and_a_clear_pixel_stays_clear(self):
        self.assertEqual(self.data["haze"], [10, 20, 30, 255])
        self.assertEqual(self.data["clear"], [12, 34, 56, 0])

    def test_the_next_tint_step_is_due_at_the_first_minute_whose_tint_differs(self):
        dusk, span, steps = 18 * 60, 3 * 60, 16
        turn = dusk + math.ceil(span / (2 * steps))
        self.assertEqual(self.data["change"], {"noon": (turn - 12 * 60) * 60_000 - 30_000, "before": 60_000})


class TestHarbourAtlasStore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_picture_urls_carry_the_listed_hash_and_parse_back_to_their_tile_key(self):
        atlas = self.data["atlas"]
        self.assertIn(f".{atlas['hash']['hash']}.", atlas["urls"]["art"])
        self.assertIn(f".lamps.{atlas['hash']['lamps']}.", atlas["urls"]["lamps"])
        self.assertIsNone(atlas["urls"]["none"])
        self.assertEqual(atlas["parsed"], [{"level": "Z1", "name": "harbour-office"}] * 2 + [None, None])

    def test_only_the_visible_pictures_are_asked_for_each_once_with_its_lamp_layer_where_it_has_one(self):
        self.assertEqual(self.data["atlas"]["tiles"], [{"key": "Z1/harbour-office", "url": True, "lamps": True}, {"key": "Z1/crate-stack", "url": True, "lamps": False}])

    def test_an_offered_picture_is_fetched_only_once_a_frame_draws_it(self):
        store = self.data["store"]
        self.assertEqual(store["offered"], [])
        self.assertEqual(store["unloaded"], [None] * 5)
        self.assertEqual(store["asked"], ["/a", "/a.lamps", "/b", "/gone"])

    def test_decoded_pictures_over_the_cap_let_the_least_recently_drawn_go_and_load_it_again_when_drawn(self):
        older = self.data["decoded"]["older"]
        self.assertEqual(older["fetched"], {"/a": 1, "/b": 1, "/c": 1})
        self.assertEqual(older["kept"], ["b", "c"])
        self.assertEqual(older["again"]["/a"], 2)

    def test_negative_control_a_picture_drawn_in_the_current_frame_is_never_let_go(self):
        drawn = self.data["decoded"]["drawn"]
        self.assertEqual(drawn["kept"], ["a", "c"])
        self.assertEqual(drawn["again"], {"/a": 1, "/b": 2, "/c": 1})

    def test_a_picture_missing_from_the_list_or_the_hub_is_told_once_and_the_others_load(self):
        store = self.data["store"]
        self.assertEqual(sorted(store["loaded"]), ["Z1/a", "Z1/b"])
        self.assertTrue(store["raw"])
        self.assertIsNone(store["missing"])
        self.assertEqual(sorted(store["told"]), ["Harbour picture Z1/gone failed", "Harbour picture Z1/unlisted failed"])
        self.assertEqual(store["failed"], ["Z1/gone", "Z1/unlisted"])

    def test_tinted_pictures_are_cached_and_a_frame_over_its_budget_waits_for_the_next(self):
        tinted = self.data["tinted"]
        self.assertTrue(all(abs(a - b) <= 1 for a, b in zip(tinted["night"], self.data["lamp"]["colour"], strict=True)), tinted)
        self.assertTrue(tinted["same"])
        self.assertIsNone(tinted["other"])
        self.assertTrue(tinted["behind"])
        self.assertTrue(tinted["later"])
        self.assertFalse(tinted["settled"])
        self.assertTrue(tinted["day"])
        self.assertTrue(tinted["stale"])
        self.assertLess(sum(tinted["off"][:3]), sum(self.data["lamp"]["colour"][:3]))

    def test_a_release_lets_the_cached_pictures_go_and_the_next_draw_loads_and_tints_them_again(self):
        self.assertEqual(self.data["released"], {"kept": True, "gone": None, "refetched": 1, "fresh": True})

    def test_a_release_forgets_failed_pictures_which_before_it_are_not_asked_for_again(self):
        self.assertEqual(self.data["forgot"], {"retried": 0, "forgotten": [], "again": 1})

    def test_a_load_under_way_at_a_release_is_dropped_and_without_one_it_lands(self):
        self.assertEqual(self.data["landed"], {"kept": 1, "dropped": 0})


class TestHarbourWeather(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_without_a_weather_layer_or_with_a_malformed_or_throwing_state_there_is_no_weather(self):
        self.assertEqual(self.data["weather"]["none"], [None] * 5)
        self.assertEqual((self.data["lean"]["none"], self.data["fog"][1], self.data["streaks"]["none"]), (0, 0, 0))

    def test_the_wind_blows_to_the_side_the_view_faces_from_its_hemisphere(self):
        weather = self.data["weather"]
        self.assertAlmostEqual(weather["east"]["x"], 1)
        self.assertAlmostEqual(weather["west"]["x"], -1)
        self.assertAlmostEqual(weather["south"]["x"], -1)
        self.assertEqual((weather["east"]["strength"], weather["east"]["rain"], weather["east"]["fog"], weather["east"]["credit"]), (1, 0.5, 0.5, "Weather: e2e"))

    def test_sails_lean_and_pennants_stand_out_downwind_and_hang_in_a_calm(self):
        lean, pennant = self.data["lean"], self.data["pennant"]
        self.assertGreater(lean["east"], 0)
        self.assertLess(lean["west"], 0)
        self.assertGreater(pennant["calm"][1], abs(pennant["calm"][0]))
        self.assertGreater(pennant["east"][0], abs(pennant["east"][1]))
        self.assertLess(pennant["west"][0], -abs(pennant["west"][1]))

    def test_rain_falls_inside_the_bay_as_heavy_as_the_layer_says(self):
        streaks = self.data["streaks"]
        self.assertGreater(streaks["heavy"], streaks["rain"])
        self.assertGreater(streaks["rain"], 0)
        self.assertEqual(streaks["dry"], 0)
        self.assertTrue(streaks["inside"])
        self.assertGreater(self.data["fog"][0], 0)

    def test_the_hook_hears_each_weather_change_a_throwing_one_as_none_and_nothing_after_it_stops(self):
        self.assertEqual(self.data["listened"], [1, None, None])


class TestHarbourGround(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def boxes(self, key: str, *names: str) -> list[dict]:
        return [one for one in self.data[key]["sprites"] if one["sprite"] in names]

    def figure(self, entity: str) -> str:
        return next(one["sprite"] for one in self.data["home"]["sprites"] if one["state"] == entity and one["sprite"] and one["sprite"].startswith(FIGURES))

    def test_the_rows_run_from_the_horizon_over_the_quay_and_the_rail_to_the_piers_and_the_near_water(self):
        rows = self.data["rows"]
        order = ["horizon", "deck", "railFoot", "crest", "pierDeck", "pierWater", "boats", "near"]
        self.assertEqual(sorted(order, key=rows.get), order)
        self.assertLess(rows["rail"], rows["railFoot"])
        self.assertGreaterEqual(self.data["home"]["world"]["h"], rows["near"])

    def test_sheds_stand_on_the_quay_clear_of_the_rail_its_wagons_the_slipways_and_the_halls(self):
        rows = self.data["rows"]
        for key in ("home", "moved", "far"):
            scene = self.data[key]
            queue = self.boxes(key, "rail-track", "wagon", "boom", "crane")
            slips = [pier["slipway"] for pier in scene["piers"]]
            halls = [one["box"] for one in scene["entities"] if one["hall"]]
            for pier in scene["piers"]:
                with self.subTest(scene=key, repo=pier["repo"]):
                    shed = pier["shed"]
                    self.assertAlmostEqual(shed["y"] + shed["h"], rows["deck"] + self.data["floor"])
                    self.assertFalse([one["id"] for one in queue if crosses(shed, one)])
                    self.assertFalse([slip for slip in slips if crosses(shed, slip)])
                    self.assertFalse([hall for hall in halls if crosses(shed, hall)])

    def test_slipways_keep_their_hulls_on_the_pier_deck_below_the_rail_away_from_the_halls(self):
        rows = self.data["rows"]
        for key in ("home", "moved", "far"):
            halls = [one["box"] for one in self.data[key]["entities"] if one["hall"]]
            for pier in self.data[key]["piers"]:
                with self.subTest(scene=key, repo=pier["repo"]):
                    slip = pier["slipway"]
                    self.assertAlmostEqual(slip["y"] + slip["h"], rows["pierDeck"])
                    self.assertGreaterEqual(rows["pierDeck"] - max(self.data["hulls"]), rows["railFoot"])
                    self.assertFalse([hall for hall in halls if crosses(slip, hall)])

    def test_an_offset_moves_a_pier_or_a_hall_sideways_only(self):
        home = {pier["repo"]: pier for pier in self.data["home"]["piers"]}
        moved = {"beta": 1, "gamma": 2, "alpha": 0}
        for key in ("moved", "far"):
            for pier in self.data[key]["piers"]:
                with self.subTest(scene=key, repo=pier["repo"]):
                    before = home[pier["repo"]]
                    self.assertAlmostEqual(pier["shed"]["x"] - pier["x"], before["shed"]["x"] - before["x"])
                    self.assertEqual((pier["shed"]["y"], pier["slipway"]["y"]), (before["shed"]["y"], before["slipway"]["y"]))
                    if key == "moved":
                        self.assertAlmostEqual(pier["x"] - before["x"], moved[pier["repo"]])

    def problems(self, key: str) -> list:
        scene = self.data[key]
        halls = [one["box"] for one in scene["entities"] if one["hall"]]
        boxes = [*halls, *(box for pier in scene["piers"] for box in (pier["slipway"], pier["shed"]))]
        return [box for box in boxes if box["x"] < 0 or box["x"] + box["w"] > scene["world"]["w"]] + [(a, b) for at, a in enumerate(boxes) for b in boxes[at + 1 :] if crosses(a, b)]

    def test_a_far_move_lands_where_wanted_inside_the_world_and_moves_only_what_it_covers(self):
        home, far = self.data["home"], self.data["far"]
        self.assertEqual(self.problems("far"), [])
        halls = [{one["hall"]: one["box"]["x"] for one in scene["entities"] if one["hall"]} for scene in (home, far)]
        self.assertEqual(halls[1]["lighthouse"], halls[0]["lighthouse"])
        self.assertAlmostEqual(halls[1]["bunkhouse"] - halls[0]["bunkhouse"], 45)
        before = {pier["repo"]: pier["x"] for pier in home["piers"]}
        after = {pier["repo"]: pier["x"] for pier in far["piers"]}
        self.assertAlmostEqual(after["alpha"] - before["alpha"], -45)
        self.assertAlmostEqual(after["gamma"] - before["gamma"], 45)
        moved = [one["box"] for one in far["entities"] if one["hall"] in ("bunkhouse", "lighthouse")]
        moved += [{"x": pier["x"], "w": pier["shed"]["x"] + pier["shed"]["w"] - pier["x"]} for pier in far["piers"] if pier["repo"] in ("alpha", "gamma")]
        boxes = {one["hall"]: one["box"] for one in home["entities"] if one["hall"] not in (None, "bunkhouse", "lighthouse")}
        free = [hall for hall, box in boxes.items() if not any(box["x"] < one["x"] + one["w"] and one["x"] < box["x"] + box["w"] for one in moved)]
        self.assertTrue(free)
        self.assertEqual({hall: halls[1][hall] for hall in free}, {hall: halls[0][hall] for hall in free})

    def test_negative_control_without_the_quay_rule_the_same_far_move_leaves_the_world_or_lands_on_a_hall(self):
        self.assertTrue(self.problems("unsettled"))

    def test_negative_control_the_crossing_check_finds_the_old_shed_on_the_rail(self):
        rail = self.boxes("home", "rail-track")[0]
        planted = {"x": rail["x"], "y": 29.5, "w": 8.9, "h": 6.5}
        self.assertFalse(crosses({**planted, "y": rail["y"] - planted["h"]}, rail))
        self.assertTrue(crosses({**planted, "y": rail["y"] + rail["h"] / 2}, rail))

    def test_the_water_rows_cover_the_piers_posts_and_the_boats_hulls_and_stay_behind_the_ships(self):
        depth = {one["sprite"]: one["depth"] for one in self.data["home"]["sprites"] if one["sprite"] in ("pier", "rowboat", "quay-wall", "rail-track", "water-near")}
        waters = sorted({one["depth"] for one in self.boxes("home", "water-far")})
        self.assertTrue([one for one in waters if depth["quay-wall"] < one < depth["rail-track"]], waters)
        self.assertTrue([one for one in waters if depth["pier"] < one], waters)
        self.assertLess(max(waters), self.data["ships"])
        self.assertGreater(depth["water-near"], depth["rowboat"])

    def test_each_figure_takes_the_pose_of_its_state_from_the_sprite_table(self):
        poses = {entity: self.figure(entity) for entity in ("agent:s-ann", "agent:s-bob", "agent:s-ura", "agent:s-cid", "agent:s-dee", "subagent:sub-1", "subagent:sub-2", "person:kim")}
        self.assertEqual(poses, {"agent:s-ann": "robot-hammer", "agent:s-bob": "robot-saw", "agent:s-ura": "robot-wait", "agent:s-cid": "robot-stand", "agent:s-dee": "robot-sleep",
                                 "subagent:sub-1": "apprentice-work", "subagent:sub-2": "apprentice-stand", "person:kim": "human-worker"})

    def test_an_internal_person_wears_an_avatar_and_an_external_one_stays_a_guest(self):
        found = {one["id"]: one for one in self.data["home"]["entities"]}
        kim = found["person:kim"]
        self.assertEqual(kim["kind"], "person")
        self.assertTrue(kim["box"]["x"] <= kim["avatar"]["x"] <= kim["box"]["x"] + kim["box"]["w"])
        self.assertEqual(found["guest:eve"]["kind"], "guest")
        self.assertNotIn("person:eve", found)


if __name__ == "__main__":
    unittest.main()
