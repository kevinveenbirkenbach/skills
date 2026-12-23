from __future__ import annotations

import functools
import shutil
import unittest

from test_hub_galaxy_view import GALAXY, node_probe

STEPS_PROBE = r"""
const [stepsPath] = process.argv.slice(1);
const S = require(stepsPath);
const out = {};
const fresh = () => S.create(S.PLAN, S.SLOW_MS);
const row = (state, now, id) => S.rows(state, now).find((one) => one.id === id);

const walk = fresh();
out.pending = S.rows(walk, 0).map((one) => [one.id, one.status, one.mark, one.text]);
S.start(walk, "three", 1000);
out.running = {at3: row(walk, 4000, "three"), at4: row(walk, 5000, "three")};
S.finish(walk, "three", 3500);
out.done = {row: row(walk, 99999, "three"), again: S.finish(walk, "three", 99999), restart: S.start(walk, "three", 99999)};
out.order = S.PLAN.map(([id]) => id);

const slow = fresh();
S.start(slow, "data", 0);
out.slow = {before: row(slow, 4999, "data").slow, edge: row(slow, 5000, "data").slow, other: row(slow, 9000, "build").slow};
S.finish(slow, "data", 7000);
out.slowDone = row(slow, 20000, "data");

const broken = fresh();
S.start(broken, "data", 0);
S.note(broken, "data", "/api/galaxy", 1200);
S.fail(broken, "data", new Error("feed answered 502"), 2000);
out.failed = {row: row(broken, 9000, "data"), build: row(broken, 9000, "build").status, noteAfter: S.note(broken, "data", "x", 1), retry: S.start(broken, "data", 9000),
  retried: row(broken, 9500, "data")};
out.plain = (() => {
  const state = fresh();
  S.start(state, "three", 0);
  S.fail(state, "three", "three.js did not load", 5);
  return row(state, 5, "three").error;
})();
out.complete = (() => {
  const state = fresh();
  const flags = [S.complete(state)];
  S.PLAN.forEach(([id]) => {
    S.start(state, id, 0);
    S.finish(state, id, 1);
  });
  flags.push(S.complete(state));
  return flags;
})();

const log = [];
let now = 0;
const clock = () => now;
const pause = () => {
  log.push("pause");
  now += 1000;
  return Promise.resolve();
};
function* work(names, thrower) {
  for (const name of names) {
    log.push(`work:${name}`);
    now += 300;
    if (name === thrower) {
      throw new Error(`${name} broke`);
    }
    yield name;
  }
}
const driven = fresh();
S.start(driven, "build", 0);
await S.drive(driven, "build", work(["Citadel", "Planets", "Ships"], null), clock, pause);
out.drive = {log: [...log], subs: row(driven, now, "build").subs};

log.length = 0;
const thrown = fresh();
S.start(thrown, "build", 0);
try {
  await S.drive(thrown, "build", work(["Citadel", "Planets", "Ships"], "Planets"), clock, pause);
  out.thrown = {caught: null};
} catch (error) {
  S.fail(thrown, "build", error, now);
  out.thrown = {caught: error.message, log: [...log], row: row(thrown, now, "build")};
}
process.stdout.write(JSON.stringify(out));
"""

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
let paperKits = 0;
let disposed = 0;
HarbourGalaxyPaper.kit = () => {
  paperKits += 1;
  return anything();
};
HarbourGalaxyPaper.dispose = () => {
  disposed += 1;
};
const Scene = require(scenePath);
const THREE = anything();
const models = {load: () => Promise.resolve(null), release: () => {}};
const body = (id, pos) => ({id, pos, radius: 1, sun: "s", to: "p"});
const sun = body("s", [0, 0, 0]);
const planet = body("p", [10, 0, 0]);
const world = {citadel: body("citadel", [0, 0, 0]), suns: [sun], planets: [planet], moons: [body("m", [12, 0, 0])], stations: [{...body("st", [20, 0, 0]), type: "server"}],
  ships: [body("sh", [5, 0, 0])], bodies: new Map([["s", sun], ["p", planet]])};
const tier = {edges: false};
const make = () => Scene.create(THREE, {}, () => "", models);
const out = {};

const one = make();
const seen = [];
for (const name of one.phases(world, tier)) {
  seen.push(name);
}
out.steps = seen;
out.again = [...one.phases(world, tier)];

const two = make();
const first = two.phases(world, tier);
const early = [first.next().value, first.next().value];
const moved = {...planet, pos: [11, 0, 0]};
const changed = {...world, planets: [moved], bodies: new Map([["s", sun], ["p", moved]])};
const second = [...two.phases(changed, tier)];
out.superseded = {early, restOfFirst: [...first], second};

const three = make();
const cut = three.phases(world, tier);
cut.next();
three.dispose();
out.disposed = [...cut];

const four = make();
four.sync(world, tier);
out.sync = {kits: paperKits, again: (four.sync(world, tier), paperKits)};
process.stdout.write(JSON.stringify(out));
"""


@functools.cache
def steps() -> dict:
    return node_probe(STEPS_PROBE, str(GALAXY / "steps.js"))


@functools.cache
def scene() -> dict:
    return node_probe(SCENE_PROBE, str(GALAXY / "draw" / "scene.js"))


@unittest.skipUnless(shutil.which("node"), "no node")
class TestStepStateMachine(unittest.TestCase):
    def test_every_step_is_pending_and_unticked_until_it_starts(self):
        self.assertEqual(
            steps()["pending"],
            [["three", "pending", "\u25cb", ""], ["renderer", "pending", "\u25cb", ""], ["data", "pending", "\u25cb", ""], ["build", "pending", "\u25cb", ""],
             ["frame", "pending", "\u25cb", ""]],
        )

    def test_a_running_step_ticks_its_seconds_with_the_clock(self):
        running = steps()["running"]
        self.assertEqual((running["at3"]["status"], running["at3"]["mark"], running["at3"]["text"]), ("running", "\u25b6", "3.0 s"))
        self.assertEqual(running["at4"]["text"], "4.0 s")

    def test_a_finished_step_keeps_its_seconds_and_cannot_finish_or_restart(self):
        done = steps()["done"]
        self.assertEqual((done["row"]["status"], done["row"]["mark"], done["row"]["text"]), ("done", "\u2714", "2.5 s"))
        self.assertEqual((done["again"], done["restart"]), (False, False))

    def test_the_steps_run_in_the_documented_order(self):
        self.assertEqual(steps()["order"], ["three", "renderer", "data", "build", "frame"])

    def test_a_step_is_slow_from_the_threshold_on_while_running_and_after_it_finished(self):
        slow = steps()["slow"]
        self.assertEqual((slow["before"], slow["edge"], slow["other"]), (False, True, False))
        self.assertTrue(steps()["slowDone"]["slow"])
        self.assertEqual(steps()["slowDone"]["text"], "7.0 s")

    def test_a_failing_step_shows_its_error_and_leaves_the_next_steps_pending(self):
        failed = steps()["failed"]
        self.assertEqual((failed["row"]["status"], failed["row"]["mark"], failed["row"]["error"]), ("failed", "\u2716", "feed answered 502"))
        self.assertEqual(failed["row"]["subs"], [{"label": "/api/galaxy", "text": "1.2 s", "slow": False}])
        self.assertEqual(failed["build"], "pending")
        self.assertFalse(failed["noteAfter"])
        self.assertTrue(failed["retry"])
        self.assertEqual((failed["retried"]["status"], failed["retried"]["error"], failed["retried"]["subs"]), ("running", "", []))
        self.assertEqual(steps()["plain"], "three.js did not load")

    def test_the_overlay_is_complete_only_when_every_step_is_done(self):
        self.assertEqual(steps()["complete"], [False, True])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestBuildYields(unittest.TestCase):
    def test_the_browser_gets_a_frame_after_every_build_sub_step_and_each_is_timed(self):
        drive = steps()["drive"]
        self.assertEqual(drive["log"], ["work:Citadel", "pause", "work:Planets", "pause", "work:Ships", "pause"])
        self.assertEqual([(sub["label"], sub["text"]) for sub in drive["subs"]], [("Citadel", "0.3 s"), ("Planets", "0.3 s"), ("Ships", "0.3 s")])

    def test_a_sub_step_that_throws_stops_the_build_and_reaches_the_step_as_its_error(self):
        thrown = steps()["thrown"]
        self.assertEqual(thrown["caught"], "Planets broke")
        self.assertEqual(thrown["log"], ["work:Citadel", "pause", "work:Planets"])
        self.assertEqual((thrown["row"]["status"], thrown["row"]["error"], [sub["label"] for sub in thrown["row"]["subs"]]), ("failed", "Planets broke", ["Citadel"]))


@unittest.skipUnless(shutil.which("node"), "no node")
class TestSceneBuildSteps(unittest.TestCase):
    def test_the_scene_builds_in_the_real_sub_steps_one_yield_each(self):
        self.assertEqual(scene()["steps"], ["Citadel", "Suns", "Planets", "Moons", "Orbit lines", "Stations", "Ships"])

    def test_an_unchanged_galaxy_yields_no_step_and_builds_nothing_again(self):
        self.assertEqual(scene()["again"], [])
        self.assertEqual(scene()["sync"]["again"], scene()["sync"]["kits"])

    def test_a_newer_build_stops_the_older_one_at_its_next_step(self):
        superseded = scene()["superseded"]
        self.assertEqual(superseded["early"], ["Citadel", "Suns"])
        self.assertEqual(superseded["restOfFirst"], [])
        self.assertEqual(superseded["second"][0], "Citadel")

    def test_a_disposed_scene_builds_no_further_step(self):
        self.assertEqual(scene()["disposed"], [])


if __name__ == "__main__":
    unittest.main()
