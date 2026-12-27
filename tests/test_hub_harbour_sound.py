from __future__ import annotations

import functools
import json
import math
import subprocess
import unittest

from hub_support import HUB

HARBOUR = HUB / "templates" / "harbour"
SOURCES = [HARBOUR / "view" / "camera.js", HARBOUR / "scene" / "model.js", HARBOUR / "sound" / "cues.js", HARBOUR / "sound" / "synth.js"]
PROBE = r"""
const [cameraPath, modelPath, cuesPath, synthPath] = process.argv.slice(1);
global.HarbourCamera = require(cameraPath);
global.HarbourModel = require(modelPath);
const C = require(cuesPath);
const S = require(synthPath);
const made = [];
let contexts = 0;
class Param {
  constructor(value) {
    this.value = value;
    this.calls = [];
  }
  setValueAtTime(value, at) {
    this.calls.push(["set", value, at]);
  }
  linearRampToValueAtTime(value, at) {
    this.calls.push(["linear", value, at]);
  }
  exponentialRampToValueAtTime(value, at) {
    this.calls.push(["exponential", value, at]);
  }
  setTargetAtTime(value, at, constant) {
    this.calls.push(["target", value, at, constant]);
  }
}
class Node {
  constructor(kind) {
    this.kind = kind;
    this.links = [];
    made.push(this);
  }
  connect(to) {
    this.links.push(to);
    return to;
  }
  start() {
    this.started = true;
  }
  stop() {
    this.stopped = true;
  }
}
const param = (node, name, value) => Object.assign(node, {[name]: new Param(value)});
class FakeContext {
  constructor() {
    contexts += 1;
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
const kinds = (from) => made.slice(from).map((node) => node.kind);
const out = {};
const jobs = [];
const later = (run, ms) => {
  const job = {run, ms, cancelled: false};
  jobs.push(job);
  return () => {
    job.cancelled = true;
  };
};

const muted = S.create(() => new FakeContext());
const before = made.length;
out.muted = {played: S.play(muted, "bell", {pan: 0, gain: 1}), contexts, nodes: kinds(before)};
S.ambience(muted, {waves: 1, gulls: 1, hammer: 1, rain: 1, wind: 1});
out.muted.after = {contexts, nodes: kinds(before)};

const engine = S.create(() => new FakeContext(), later);
S.on(engine, true);
const rect = {x0: 0, y0: 0, x1: 100, y1: 50};
const outside = C.audible({x: 150, y: 10}, rect);
const quiet = made.length;
out.outside = {place: outside, played: S.play(engine, "siren", outside), nodes: kinds(quiet)};
const right = C.audible({x: 90, y: 10}, rect);
const sounded = made.length;
out.bell = {place: right, played: S.play(engine, "bell", right), nodes: kinds(sounded), pan: made.slice(sounded).find((node) => node.kind === "panner").pan.value};
out.cues = Object.fromEntries(Object.keys(S.RECIPES).map((cue) => {
  const from = made.length;
  return [cue, {played: S.play(engine, cue, {pan: 0, gain: 1}), started: made.slice(from).filter((node) => node.started).length}];
}));
const loops = made.length;
S.ambience(engine, {waves: 0.4, gulls: 0, hammer: 0.6, rain: 0, wind: 0});
const first = kinds(loops);
S.ambience(engine, {waves: 0.2, gulls: 0, hammer: 0, rain: 0, wind: 0});
out.ambience = {first, again: kinds(loops).length - first.length, loops: [...engine.loops.keys()].sort(),
  gains: Object.fromEntries([...engine.loops].map(([name, loop]) => [name, loop.gain.gain.calls.at(-1)[1]]))};
const buffers = [S.looped(new FakeContext(), "waves"), S.looped(new FakeContext(), "waves")].map((buffer) => Array.from(buffer.getChannelData(0).slice(1000, 1010)));
out.loop = {same: JSON.stringify(buffers[0]) === JSON.stringify(buffers[1]), sound: buffers[0].some((value) => value !== 0)};
engine.ctx.currentTime = 10;
S.on(engine, false);
const fade = engine.master.gain.calls.at(-1);
const hush = jobs.at(-1);
const during = {state: engine.ctx.state, played: S.play(engine, "bell", right)};
hush.run();
out.off = {fade, delay: hush.ms, during, after: engine.ctx.state};
const again = S.create(() => new FakeContext(), later);
S.on(again, true);
S.on(again, false);
const pending = jobs.at(-1);
S.on(again, true);
out.resumed = {cancelled: pending.cancelled, state: again.ctx.state, master: again.master.gain.calls.at(-1)[1]};

const event = (key, cls, extra) => ({key, kind: "radio", cls, ts: 100, ...extra});
const base = C.facts([event("radio:a", "post")], 100);
const next = C.facts([event("radio:a", "post"), event("radio:b", "call", {ts: 121, source: "s-ann", targets: ["s-bob"]}), event("radio:c", "mayday", {ts: 122, source: "s-ann", targets: []}),
  event("radio:d", "post", {ts: 123}), event("radio:old", "call", {ts: 10})], 130);
out.triggers = {first: C.triggers(null, base), next: C.triggers(base, next).map(({cue, key}) => ({cue, key})), same: C.triggers(next, next)};
out.rung = {sailed: C.rung("sailed", {repository: "alpha", version: "1.0"}), red: C.rung("ci", {repository: "alpha", state: "red", before: "green"}),
  green: C.rung("ci", {repository: "alpha", state: "green", before: "red"}), nameless: C.rung("sailed", {version: "1.0"}), other: C.rung("tag", {repository: "alpha"}), none: C.rung("ci", null)};
const box = (x, y) => ({x, y, w: 2, h: 2});
const scene = {piers: [{repo: "alpha", slipway: {x: 40, y: 20, w: 18, h: 10}}],
  entities: [{id: "agent:s-ann", kind: "worker", shift: "working", box: box(10, 10)}, {id: "agent:s-bob", kind: "worker", shift: "working", box: box(70, 10)},
    {id: "station:lighthouse", kind: "station", box: box(0, 0)}, {id: "job:a1", kind: "crate", box: box(20, 20)}, {id: "job:w1", kind: "crate", slot: 0, box: box(22, 20)},
    {id: "agent:s-far", kind: "worker", shift: "working", box: box(500, 10)}]};
const placed = [...C.triggers(base, next), out.rung.sailed, out.rung.red].map((trigger) => [trigger.key, C.place(trigger, scene)]);
out.placed = Object.fromEntries(placed);
out.ambienceLevels = {all: C.ambience(scene, rect, null), none: C.ambience(scene, {x0: 200, y0: 0, x1: 300, y1: 50}, null),
  weather: C.ambience(scene, rect, {x: 1, strength: 0.5, rain: 0.4, snow: 0, fog: 0})};
process.stdout.write(JSON.stringify(out));
"""


@functools.cache
def probed() -> dict:
    done = subprocess.run(["node", "-e", PROBE, *map(str, SOURCES)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


class TestHarbourSynth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_a_muted_harbour_makes_no_audio_context_and_no_node(self):
        muted = self.data["muted"]
        self.assertEqual((muted["played"], muted["contexts"], muted["nodes"]), (False, 0, []))
        self.assertEqual(muted["after"], {"contexts": 0, "nodes": []})

    def test_a_sound_outside_the_view_is_silent_and_makes_no_node(self):
        outside = self.data["outside"]
        self.assertEqual((outside["place"], outside["played"], outside["nodes"]), (None, False, []))

    def test_negative_control_the_same_sound_inside_the_view_sounds_panned_where_it_lies(self):
        bell = self.data["bell"]
        self.assertTrue(bell["played"])
        self.assertEqual(bell["nodes"].count("panner"), 1)
        self.assertGreater(bell["nodes"].count("oscillator"), 0)
        self.assertAlmostEqual(bell["pan"], 0.8)

    def test_every_event_sound_is_synthesised_and_starts(self):
        self.assertEqual(set(self.data["cues"]), {"bell", "foghorn", "crackle", "siren"})
        for cue, found in self.data["cues"].items():
            with self.subTest(cue=cue):
                self.assertTrue(found["played"])
                self.assertGreater(found["started"], 0)

    def test_the_ambience_starts_a_loop_once_its_gain_rises_and_glides_every_loop_to_its_gain(self):
        ambience = self.data["ambience"]
        self.assertEqual(ambience["loops"], ["hammer", "waves"])
        self.assertEqual(ambience["again"], 0)
        self.assertEqual(ambience["gains"], {"waves": 0.2, "hammer": 0})
        self.assertIn("source", ambience["first"])

    def test_the_loops_are_computed_in_code_the_same_each_time(self):
        self.assertEqual(self.data["loop"], {"same": True, "sound": True})

    def test_turning_the_sound_off_fades_out_first_and_suspends_only_once_the_fade_has_run(self):
        off = self.data["off"]
        kind, target, start, constant = off["fade"]
        self.assertEqual((kind, target, start), ("target", 0, 10))
        self.assertEqual(off["during"], {"state": "running", "played": False})
        self.assertLess(math.exp(-(off["delay"] / 1000) / constant), 0.02)
        self.assertEqual(off["after"], "suspended")

    def test_negative_control_turned_on_again_during_the_fade_the_suspend_is_cancelled(self):
        resumed = self.data["resumed"]
        self.assertEqual((resumed["cancelled"], resumed["state"]), (True, "running"))
        self.assertGreater(resumed["master"], 0)


class TestHarbourCues(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_the_first_state_sounds_nothing(self):
        self.assertEqual(self.data["triggers"]["first"], [])

    def test_each_new_call_and_mayday_since_the_last_state_has_its_sound(self):
        self.assertEqual(sorted(self.data["triggers"]["next"], key=lambda one: one["key"]), [{"cue": "crackle", "key": "radio:b"}, {"cue": "siren", "key": "radio:c"}])

    def test_negative_control_an_old_call_entering_the_window_a_post_and_a_repeat_stay_silent(self):
        keys = [one["key"] for one in self.data["triggers"]["next"]]
        for silent in ("radio:old", "radio:d"):
            self.assertNotIn(silent, keys)
        self.assertEqual(self.data["triggers"]["same"], [])

    def test_a_departure_rings_the_bell_and_ci_turning_red_the_foghorn(self):
        rung = self.data["rung"]
        self.assertEqual(rung["sailed"], {"cue": "bell", "key": "sailed:alpha", "repo": "alpha"})
        self.assertEqual(rung["red"], {"cue": "foghorn", "key": "ci:alpha", "repo": "alpha"})

    def test_negative_control_ci_turning_green_a_payload_without_repository_and_other_events_stay_silent(self):
        rung = self.data["rung"]
        self.assertEqual([rung[case] for case in ("green", "nameless", "other", "none")], [None] * 4)

    def test_each_sound_comes_from_where_its_event_happens(self):
        placed = self.data["placed"]
        self.assertEqual(placed["sailed:alpha"], {"x": 49, "y": 25})
        self.assertEqual(placed["ci:alpha"], {"x": 49, "y": 25})
        self.assertEqual(placed["radio:b"], {"x": 71, "y": 11})
        self.assertEqual(placed["radio:c"], {"x": 11, "y": 11})

    def test_the_ambience_follows_the_load_in_view_and_the_weather(self):
        levels = self.data["ambienceLevels"]
        self.assertGreater(levels["all"]["hammer"], 0)
        self.assertGreater(levels["all"]["waves"], levels["none"]["waves"])
        self.assertEqual((levels["none"]["hammer"], levels["all"]["rain"], levels["all"]["wind"]), (0, 0, 0))
        self.assertEqual((levels["weather"]["rain"], levels["weather"]["wind"]), (0.2, 0.2))


if __name__ == "__main__":
    unittest.main()
