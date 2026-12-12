from __future__ import annotations

import functools
import json
import subprocess
import unittest

from harbour_support import LAYOUT
from hub_support import HUB

TEMPLATES = HUB / "templates"
HARBOUR = TEMPLATES / "harbour"
SOURCES = [HARBOUR / "registry.js", HARBOUR / "view" / "camera.js", HARBOUR / "view" / "tint.js", HARBOUR / "view" / "atlas.js", HARBOUR / "view" / "weather.js",
           HARBOUR / "view" / "render.js", TEMPLATES / "queuetab.js", HARBOUR / "scene" / "model.js", HARBOUR / "scene" / "layout.js", HARBOUR / "motion" / "feed.js",
           HARBOUR / "sound" / "cues.js", HARBOUR / "sound" / "synth.js", HARBOUR / "art" / "page.js", HARBOUR / "scene" / "sprites.json"]
PROBE = LAYOUT + r"""
const fs = require("fs");
const [registryPath, cameraPath, tintPath, atlasPath, weatherPath, renderPath, tabPath, modelPath, layoutPath, feedPath, cuesPath, synthPath, pagePath, spritesPath] = process.argv.slice(1);
const made = [];
const contexts = [];
class Param {
  constructor(value) {
    this.value = value;
    this.calls = [];
  }
  setValueAtTime(value) {
    this.calls.push(value);
  }
  linearRampToValueAtTime(value) {
    this.calls.push(value);
  }
  exponentialRampToValueAtTime(value) {
    this.calls.push(value);
  }
  setTargetAtTime(value) {
    this.calls.push(value);
  }
}
class Node {
  constructor(kind) {
    this.kind = kind;
    made.push(this);
  }
  connect(to) {
    return to;
  }
  start() {}
  stop() {}
}
const param = (node, name, value) => Object.assign(node, {[name]: new Param(value)});
class FakeContext {
  constructor() {
    contexts.push(this);
    this.state = "running";
    this.currentTime = 0;
    this.destination = {kind: "destination"};
  }
  createGain() {
    return param(new Node("gain"), "gain", 1);
  }
  createOscillator() {
    return param(new Node("oscillator"), "frequency", 440);
  }
  createBiquadFilter() {
    return param(param(new Node("filter"), "frequency", 350), "Q", 1);
  }
  createBufferSource() {
    return new Node("source");
  }
  createStereoPanner() {
    return param(new Node("panner"), "pan", 0);
  }
  createBuffer(channels, length, rate) {
    const data = new Float32Array(length);
    return {length, sampleRate: rate, getChannelData: () => data};
  }
  resume() {
    this.state = "running";
  }
  suspend() {
    this.state = "suspended";
  }
}
const timers = [];
const cleared = [];
let painted = 0;
global.window = {AudioContext: FakeContext, setTimeout: (run, wait) => timers.push({run, wait}), clearTimeout: (id) => cleared.push(id)};
const element = () => ({style: {}, attrs: {}, append() {}, addEventListener() {}, setAttribute(name, value) {
  this.attrs[name] = value;
}, querySelector: () => element(), getContext: () => canvasContext([])});
global.document = {documentElement: {dataset: {mode: "light"}}, addEventListener() {}, createElement: element};
global.HarbourRegistry = require(registryPath);
global.HarbourCamera = require(cameraPath);
global.HarbourTint = require(tintPath);
global.HarbourAtlas = require(atlasPath);
global.HarbourWeather = require(weatherPath);
global.HarbourRender = require(renderPath);
global.QueueTab = require(tabPath);
global.HarbourModel = require(modelPath);
global.HarbourLayout = harbourLayout(layoutPath);
global.RadioSet = {toAll: () => false};
global.HarbourFeed = require(feedPath);
global.HarbourCues = require(cuesPath);
global.HarbourSynth = require(synthPath);
const stored = {};
global.ViewStore = {get: (path) => stored[path] === true, set: (path, value) => {
  stored[path] = value;
}};
global.FullText = {tip() {}};
const told = [];
HarbourRegistry.onError((title) => told.push(title));
const table = JSON.parse(fs.readFileSync(spritesPath, "utf8"));
const lights = [];
let released = 0;
const harbourView = {scene: null, cam: {x: 20, y: 20, scale: 10}, size: {w: 400, h: 400}, dom: {stage: element()},
  store: {light: (tint) => lights.push(tint ? tint.key : null), behind: () => false, release: () => {
    released += 1;
  }}};
const toggles = [];
const iconBtn = (icon, label, cls, run) => {
  toggles.push(run);
  return element();
};
const h = () => element();
const names = ["HARBOUR_SPRITES", "RADIO_CLASSES", "harbourView", "harbourPaint", "calm", "iconBtn", "h"];
new Function(...names, fs.readFileSync(pagePath, "utf8"))(table, {call: {carrier: "telephone"}, post: {carrier: "letter"}}, harbourView, () => {
  painted += 1;
}, {matches: true}, iconBtn, h);

function canvasContext(events) {
  const ctx = {fillStyle: "", globalAlpha: 1, globalCompositeOperation: "", lineWidth: 1, strokeStyle: ""};
  ["save", "restore", "setTransform", "clearRect", "beginPath", "arc", "fill", "moveTo", "lineTo", "closePath", "stroke"].forEach((name) => {
    ctx[name] = () => null;
  });
  const gradient = () => ({addColorStop() {}});
  ctx.createLinearGradient = () => {
    events.push(["gradient"]);
    return gradient();
  };
  ctx.createRadialGradient = gradient;
  ctx.fillRect = () => events.push(["fill", typeof ctx.fillStyle]);
  ctx.transform = (...matrix) => events.push(["transform", ...matrix]);
  ctx.moveTo = (x, y) => events.push(["move", x, y]);
  ctx.drawImage =(image) => image && image.key && events.push(["draw", image.key.split("/")[1]]);
  return ctx;
}
const layer = (id) => HarbourRegistry.entries("layer").find((one) => one.id === id);
const wind = HarbourRegistry.entries("tween").find((one) => one.id === "art-wind");
const frame = {viewport: harbourView.size, cam: harbourView.cam};
const sky = (weather) => {
  Object.defineProperty(window, "weather", {configurable: true, get: weather});
  const events = [];
  const from = lights.length;
  let threw = false;
  try {
    layer("art-sky").draw(canvasContext(events), frame);
  } catch {
    threw = true;
  }
  return {threw, gradient: events.some((one) => one[0] === "gradient"), filled: events.some((one) => one[0] === "fill" && one[1] === "object"),
    lit: lights.length > from && !lights.slice(from).includes(null), sails: wind.at({sprite: "ship-sails"}), hull: wind.at({sprite: "ship-hull"})};
};
const state = {wind: {speed: 15, gust: 20, direction: 90}, fog: 0, rain: 0, snow: 0, cell: "52.5/13.4", credit: "Weather: probe"};
const out = {};
sky(() => ({state}));
sky(() => ({state}));
const pending = [...timers];
pending.forEach((one) => one.run());
const fired = painted;
sky(() => ({state}));
document.documentElement.dataset.mode = "dark";
sky(() => ({state}));
out.turn = {pending: pending.length, wait: pending.map((one) => one.wait), fired, rearmed: timers.length - pending.length, cleared: cleared.length};

out.weather = {
  hostile: sky(() => {
    throw new Error("hostile layer");
  }),
  state: sky(() => ({get state() {
    throw new Error("hostile state");
  }})),
  malformed: sky(() => ({state: {wind: "east"}})),
  good: sky(() => ({state})),
};

const sprites = ["ship-hull", "ship-sails", "ship-keel"].map((name, at) => ({id: name, sprite: name, x: 2 + 12 * at, y: 10, w: 8, h: 8, depth: table.sprites.find((one) => one.name === name).depth}));
let keel = 0;
HarbourRegistry.register("tween", {id: "probe-keel", at: (sprite) => (sprite.sprite === "ship-keel" ? {alpha: keel, still: true} : null)});
const render = (weather) => {
  sky(weather);
  const events = [];
  const asked = [];
  HarbourRender.draw({ctx: canvasContext(events), cam: harbourView.cam, viewport: harbourView.size, dpr: 1, level: 1, table, sprites, lit: null, colors: {bg: "#000", bad: "#f00"}, now: 0,
    image: (key) => {
      asked.push(key.split("/")[1]);
      return {key};
    }});
  const shown = events.filter((one) => one[0] === "draw" || one[0] === "transform");
  return {asked, shown, pennant: events.find((one) => one[0] === "move") || null};
};
out.render = {wind: render(() => ({state}))};
keel = 0.5;
out.render.calm = render(() => undefined);
out.render.still = render(() => ({state: {...state, wind: {speed: 0, gust: 0, direction: 90}}}));
out.leaned = {lean: HarbourRender.leaned(0.1, 100, 50, 40), upright: HarbourRender.leaned(0, 100, 50, 40), foot: HarbourRender.leaned(0.1, 100, 50, 100)};

const row = (ts, source, targets) => ({ts, class: "call", from: source, to: targets, source, targets, text: "", readers: null});
const hear = (radio, until) => HarbourRegistry.emit("state", {state: {radio, until, since: until - 600}, harbour: null});
harbourView.scene = {piers: [{repo: "alpha", slipway: {x: 20, y: 20, w: 4, h: 2}}], entities: [{id: "agent:s-bob", kind: "worker", shift: "working", box: {x: 10, y: 10, w: 2, h: 2}}]};
const overlay = HarbourRegistry.entries("overlay").find((one) => one.id === "art");
const marks = () => overlay.update(element(), {scene: harbourView.scene, cam: harbourView.cam, viewport: harbourView.size});
const panners = () => made.filter((node) => node.kind === "panner").length;
const count = (run) => {
  const from = panners();
  run();
  return panners() - from;
};
const soundFrom = timers.length;
const due = () => timers.forEach((job, at) => {
  if (at >= soundFrom && !job.done && !cleared.includes(at + 1)) {
    job.done = true;
    job.run();
  }
});
marks();
hear([], 1000);
hear([row(1001, "s-ann", ["s-bob"])], 1010);
HarbourRegistry.emit("sailed", {repository: "alpha", version: "1.0"});
out.muted = {contexts: contexts.length, panners: panners()};
toggles.at(-1)();
out.heard = {call: count(() => hear([row(1001, "s-ann", ["s-bob"]), row(1020, "s-ann", ["s-bob"])], 1030)), sailed: count(() => HarbourRegistry.emit("sailed", {repository: "alpha", version: "1.1"})),
  green: count(() => HarbourRegistry.emit("ci", {repository: "alpha", state: "green", before: "red"})), red: count(() => HarbourRegistry.emit("ci", {repository: "alpha", state: "red", before: "green"})),
  contexts: contexts.length, stored: stored["harbour.sound"]};
const engine = contexts[0];
const master = () => made.find((node) => node.kind === "gain").gain.calls.at(-1);
HarbourRegistry.emit("close", {hidden: true});
const during = engine.state;
const faded = master();
due();
out.closed = {during, master: faded, after: engine.state, released};
marks();
out.reopened = {state: engine.state, master: master()};
const calls = (...stamps) => stamps.map((ts) => row(ts, "s-ann", ["s-bob"]));
out.reopened.calls = {missed: count(() => hear(calls(1001, 1020, 1040), 1050)), next: count(() => hear(calls(1040, 1060), 1070))};
toggles.at(-1)();
HarbourRegistry.emit("close", {hidden: false});
marks();
due();
out.off = {state: engine.state, stored: stored["harbour.sound"], released};
out.told = told;
process.stdout.write(JSON.stringify(out));
"""
DAY_MS = 86_400_000


@functools.cache
def probed() -> dict:
    done = subprocess.run(["node", "-e", PROBE, *map(str, SOURCES)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


class TestHarbourArtWeather(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_a_throwing_or_malformed_weather_layer_still_leaves_tint_and_sky_drawn_and_no_wind(self):
        weather = self.data["weather"]
        for case in ("hostile", "state", "malformed"):
            with self.subTest(case=case):
                self.assertEqual((weather[case]["threw"], weather[case]["gradient"], weather[case]["filled"], weather[case]["lit"]), (False, True, True, True))
                self.assertIsNone(weather[case]["sails"])

    def test_negative_control_a_sound_weather_layer_turns_the_sails_and_never_the_hull(self):
        good = self.data["weather"]["good"]
        self.assertEqual((good["threw"], good["gradient"]), (False, True))
        self.assertNotEqual(good["sails"]["skew"], 0)
        self.assertIsNone(good["hull"])

    def test_a_quiet_page_repaints_when_the_next_tint_step_begins_and_a_theme_change_rearms_it(self):
        turn = self.data["turn"]
        self.assertEqual(turn["pending"], 1)
        self.assertTrue(0 < turn["wait"][0] <= DAY_MS, turn)
        self.assertEqual(turn["fired"], 1)
        self.assertEqual(turn["rearmed"], 2)
        self.assertEqual(turn["cleared"], 1)


class TestHarbourArtRender(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_the_wind_leans_the_sails_about_their_foot_and_draws_the_hull_upright(self):
        shown = self.data["render"]["wind"]["shown"]
        self.assertEqual([one[0] for one in shown], ["draw", "transform", "draw"])
        self.assertEqual((shown[0][1], shown[2][1]), ("ship-hull", "ship-sails"))
        self.assertNotEqual(shown[1][3], 0)

    def test_a_hidden_stage_is_neither_asked_for_nor_drawn(self):
        wind = self.data["render"]["wind"]
        self.assertEqual(sorted(wind["asked"]), ["ship-hull", "ship-sails"])

    def test_negative_control_without_wind_nothing_leans_and_a_half_faded_stage_is_asked_for_and_drawn(self):
        calm = self.data["render"]["calm"]
        self.assertEqual(calm["shown"], [["draw", "ship-hull"], ["draw", "ship-sails"], ["draw", "ship-keel"]])
        self.assertEqual(sorted(calm["asked"]), ["ship-hull", "ship-keel", "ship-sails"])

    def test_a_lean_moves_a_point_by_the_skew_times_its_height_above_the_foot(self):
        leaned = self.data["leaned"]
        for case, expected in (("lean", [56, 40]), ("upright", [50, 40]), ("foot", [50, 100])):
            with self.subTest(case=case):
                self.assertEqual([round(value, 9) for value in leaned[case]], expected)

    def masthead(self) -> tuple[float, float]:
        """Returns:
            The sails' mast top on the probe's screen: the sprite stands at x 140 to 220 and y 100 to 180, its mast at
            its anchor.
        """
        anchor = next(entry["anchor"][0] for entry in json.loads(SOURCES[-1].read_text(encoding="utf-8"))["sprites"] if entry["name"] == "ship-sails")
        return 140 + anchor * 80, 100

    def test_the_pennant_stays_on_the_masthead_the_wind_leans_the_sails_to(self):
        wind = self.data["render"]["wind"]
        a, b, c, d, e, f = next(one[1:] for one in wind["shown"] if one[0] == "transform")
        x, y = self.masthead()
        self.assertAlmostEqual(wind["pennant"][1], a * x + c * y + e)
        self.assertAlmostEqual(wind["pennant"][2], b * x + d * y + f)
        self.assertNotAlmostEqual(wind["pennant"][1], x)

    def test_negative_control_in_a_calm_nothing_leans_and_the_pennant_sits_on_the_upright_masthead(self):
        still = self.data["render"]["still"]
        self.assertNotIn("transform", [one[0] for one in still["shown"]])
        x, y = self.masthead()
        self.assertAlmostEqual(still["pennant"][1], x)
        self.assertAlmostEqual(still["pennant"][2], y)


class TestHarbourArtSound(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_a_call_or_a_departure_while_muted_makes_no_audio_context(self):
        self.assertEqual(self.data["muted"], {"contexts": 0, "panners": 0})

    def test_switched_on_a_call_a_departure_and_red_ci_each_reach_the_synth_and_the_choice_is_stored(self):
        heard = self.data["heard"]
        self.assertEqual((heard["call"], heard["sailed"], heard["red"]), (1, 1, 1))
        self.assertEqual((heard["contexts"], heard["stored"]), (1, True))

    def test_negative_control_ci_turning_green_stays_silent(self):
        self.assertEqual(self.data["heard"]["green"], 0)

    def test_a_hidden_tab_fades_the_sound_out_suspends_it_after_the_fade_and_keeps_the_pictures(self):
        self.assertEqual(self.data["closed"], {"during": "running", "master": 0, "after": "suspended", "released": 0})

    def test_the_next_frame_shown_resumes_the_sound_while_the_switch_is_on(self):
        self.assertEqual(self.data["reopened"]["state"], "running")
        self.assertGreater(self.data["reopened"]["master"], 0)

    def test_calls_that_came_while_the_harbour_was_closed_stay_silent_after_reopening(self):
        self.assertEqual(self.data["reopened"]["calls"]["missed"], 0)

    def test_negative_control_without_a_close_between_two_states_the_new_call_sounds(self):
        self.assertEqual(self.data["reopened"]["calls"]["next"], 1)

    def test_negative_control_leaving_with_the_switch_off_stays_suspended_and_releases_the_pictures(self):
        self.assertEqual(self.data["off"], {"state": "suspended", "stored": False, "released": 1})

    def test_no_art_entry_failed_on_the_way(self):
        self.assertEqual(self.data["told"], [])


if __name__ == "__main__":
    unittest.main()
