from __future__ import annotations

import json
import os
import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from test_harbour_galaxy_e2e import OUT, init
from test_hub_galaxy_model import bare
from test_hub_galaxy_view import MINE, MOON, SKILLS

REDUCED = [{"name": "prefers-reduced-motion", "value": "reduce"}]
SIZE = {"width": 1366, "height": 768}
TABS = 12
GALAXY = """
  const MINE = @MINE@;
  const SKILLS = @SKILLS@;
  const MOON = @MOON@;
  const screen = () => document.querySelector("#main .harbour-galaxy");
  const stage = () => document.querySelector("#main .galaxy-stage");
  const map = () => document.querySelector("#main .harbour-screen:not(.harbour-galaxy)");
  const mapStage = () => document.querySelector("#main .harbour-screen:not(.harbour-galaxy) .harbour-stage");
  const spot = (id) => document.querySelector(`#main .galaxy-spot[data-id="${CSS.escape(id)}"]`);
  const press = (target) => target.dispatchEvent(new KeyboardEvent("keydown", {key: "v", bubbles: true, cancelable: true}));
  const level = (wanted, ms) => until(() => screen() && screen().dataset.level === wanted && wanted, ms);
  const ready = async () => {
    await screenShown(8000);
    const state = await until(() => screen() && screen().dataset.ready !== "false" && screen().dataset.ready, 20000);
    return state === "true" && Boolean(await until(() => spot(MINE), 15000));
  };
  const centre = (node) => {
    const box = node.getBoundingClientRect();
    return {clientX: box.left + box.width / 2, clientY: box.top + box.height / 2};
  };
  const landed = () => need("the end of the flight", async () => {
    const places = () => all("#main .galaxy-spot").map((node) => node.style.transform).join();
    const before = places();
    await painted(6);
    return before && places() === before;
  });
"""
LEVELS = """(async () => {@HELPERS@@GALAXY@
  if (!(await ready())) {
    return {error: "galaxy not ready"};
  }
  const wheel = async (deltaY, wanted, at) => {
    for (let turn = 0; turn < 60 && screen().dataset.level !== wanted; turn += 1) {
      stage().dispatchEvent(new WheelEvent("wheel", {deltaY, ...centre(at()), bubbles: true, cancelable: true}));
      await painted(2);
    }
    return {level: screen().dataset.level, sun: screen().dataset.sun};
  };
  for (let turn = 0; turn < 20 && spot(MINE).hidden; turn += 1) {
    stage().dispatchEvent(new WheelEvent("wheel", {deltaY: 100, ...centre(stage()), bubbles: true, cancelable: true}));
    await painted(2);
  }
  const zoomedIn = await wheel(-100, "z1", () => spot(MINE));
  const zoomedOut = await wheel(100, "z0", stage);
  spot(MINE).dispatchEvent(new MouseEvent("dblclick", {bubbles: true, cancelable: true}));
  const doubled = await until(() => screen().dataset.level === "z1" && screen().dataset.sun, 10000);
  await landed();
  const frame = stage().getBoundingClientRect();
  stage().dispatchEvent(new MouseEvent("dblclick", {bubbles: true, cancelable: true, shiftKey: true, clientX: frame.left + 4, clientY: frame.top + 4}));
  return {zoomedIn, zoomedOut, doubled, shifted: await level("z0", 10000)};
})()"""
TOGGLE = """(async () => {@HELPERS@@GALAXY@
  if (!(await ready())) {
    return {error: "galaxy not ready"};
  }
  spot(MINE).click();
  if (!(await until(() => screen().dataset.level === "z1" && spot(SKILLS), 10000))) {
    return {error: "no planet at z1"};
  }
  await rest();
  const toMap = async (id) => {
    spot(id).click();
    await rest();
    press(stage());
    return until(() => location.hash === "#harbour/bay" && map() && map().dataset.focus, 15000);
  };
  const planet = await toMap(SKILLS);
  press(mapStage());
  const back = (await ready()) ? await until(() => location.hash === "#harbour/galaxy" && screen().dataset.focus, 10000) : null;
  await until(() => spot(MOON), 10000);
  await rest();
  return {planet, back, moon: spot(MOON) ? await toMap(MOON) : null};
})()"""
LANDED = """(async () => {@HELPERS@@GALAXY@
  await screenShown(8000);
  await until(() => location.hash === "#harbour/bay" || (screen() && screen().dataset.ready === "true"), 20000);
  await rest();
  const titles = all(".notice.toast .notice-title").map(text);
  return {hash: location.hash, notices: titles.filter((title) => title.includes("3D galaxy"))};
})()"""
CALM = """(async () => {@HELPERS@@GALAXY@
  if (location.hash !== "#harbour/bay") {
    location.hash = "#harbour/bay";
  }
  if (!(await until(mapStage, 10000))) {
    return {error: "no map"};
  }
  const seen = new Map();
  let mixed = 0;
  const pose = HarbourGalaxyWorld.pose;
  HarbourGalaxyWorld.pose = (body, now, calmed) => {
    const found = pose(body, now, calmed);
    if (!seen.has(body.id)) {
      seen.set(body.id, new Set());
    }
    seen.get(body.id).add(`${found.spin.toFixed(6)}/${found.scale.toFixed(6)}`);
    return found;
  };
  const mix = HarbourGalaxyCamera.mix;
  HarbourGalaxyCamera.mix = (...args) => {
    mixed += 1;
    return mix(...args);
  };
  let built = false;
  let release = null;
  const clicked = new Promise((resolve) => {
    release = resolve;
  });
  const attach = HarbourGalaxySteps.attach;
  HarbourGalaxySteps.attach = (...args) => {
    const steps = attach(...args);
    const build = steps.build;
    steps.build = async (...parts) => {
      if (screen().dataset.ready === "true") {
        document.dispatchEvent(new Event("visibilitychange"));
        await clicked;
      }
      built = await build(...parts);
      return built;
    };
    return steps;
  };
  await rest();
  press(mapStage());
  if (!(await ready())) {
    return {error: "galaxy not ready after V", hash: location.hash};
  }
  spot(MINE).click();
  const early = !built;
  const reached = await level("z1", 10000);
  release();
  await until(() => built, 20000);
  await painted(30, "a late scene would draw itself over the level now");
  await rest();
  return {hash: location.hash, early, reached, kept: screen().dataset.level, mixed, posed: seen.size, turning: [...seen].filter(([, poses]) => poses.size > 1).map(([id]) => id)};
})()"""
SHOWN = """(async () => {@HELPERS@@GALAXY@
  if (!(await ready())) {
    return {error: "galaxy not ready"};
  }
  spot(MINE).click();
  await level("z1", 10000);
  await until(() => spot(SKILLS), 10000);
  await landed();
  await rest();
  window.tabbed = [];
  document.addEventListener("focusin", (event) => window.tabbed.push(event.target.getAttribute("data-id")));
  stage().focus();
  return {level: screen().dataset.level, spots: all("#main .galaxy-spot").map((node) => [node.dataset.id, node.dataset.kind, node.getAttribute("aria-label")])};
})()"""


def probe(template: str) -> str:
    shared = GALAXY.replace("@MINE@", json.dumps(MINE)).replace("@SKILLS@", json.dumps(SKILLS)).replace("@MOON@", json.dumps(MOON))
    return template.replace("@HELPERS@", base.HELPERS).replace("@GALAXY@", shared)


@unittest.skipUnless(shutil.which("chromium") or "CHROMIUM" in os.environ, "no Chromium")
class TestHarbourGalaxyToggle(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)

    def step(self, name: str, script: str, **extra) -> dict:
        return {**SIZE, "probe": script, "shot": str(OUT / f"chromium-galaxy-{name}.png"), **extra}

    def results(self, name: str, steps: list[dict]) -> list:
        data = self.drive(steps, None, init=init(""))
        (OUT / f"chromium-galaxy-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        return data["results"]

    def test_the_wheel_and_a_double_click_go_one_level_in_and_with_shift_one_out(self):
        (found,) = self.results("levels", [self.step("levels", probe(LEVELS), url=f"{self.base}?395-levels#harbour/galaxy")])
        self.assertNotIn("error", found, found)
        self.assertEqual((found["zoomedIn"], found["zoomedOut"]["level"]), ({"level": "z1", "sun": MINE}, "z0"), found)
        self.assertEqual((found["doubled"], found["shifted"]), (MINE, "z0"), found)

    def test_v_keeps_a_planet_in_focus_both_ways_and_a_moon_focuses_its_planets_pier(self):
        tree = json.loads(self.tree_file.read_text(encoding="utf-8"))
        self.tree_file.write_text(json.dumps({**tree, "repos": [*tree["repos"], bare(self.root / SKILLS, ["main"])]}), encoding="utf-8")
        (found,) = self.results("toggle", [self.step("toggle", probe(TOGGLE), url=f"{self.base}?395-toggle#harbour/galaxy")])
        self.assertEqual(found, {"planet": f"repo:{SKILLS}", "back": SKILLS, "moon": f"repo:{SKILLS}"})

    def test_reduced_motion_opens_the_map_and_v_draws_the_galaxy_without_flights_or_idle_turns(self):
        steps = [self.step("reduced-map", probe(LANDED), url=f"{self.base}?395-reduced#harbour/galaxy", media=REDUCED), self.step("reduced-galaxy", probe(CALM), media=REDUCED)]
        landed, calmed = self.results("reduced", steps)
        self.assertEqual((landed["hash"], len(landed["notices"])), ("#harbour/bay", 1), landed)
        self.assertNotIn("error", calmed, calmed)
        self.assertEqual((calmed["hash"], calmed["reached"], calmed["mixed"], calmed["turning"]), ("#harbour/galaxy", "z1", 0, []), calmed)
        self.assertEqual((calmed["early"], calmed["kept"]), (True, "z1"), calmed)
        self.assertGreater(calmed["posed"], 0, calmed)

    def test_negative_control_without_reduced_motion_the_galaxy_opens_flies_and_turns(self):
        steps = [self.step("motion-galaxy", probe(LANDED), url=f"{self.base}?395-motion#harbour/galaxy"), self.step("motion-flight", probe(CALM))]
        landed, moving = self.results("motion", steps)
        self.assertEqual((landed["hash"], landed["notices"]), ("#harbour/galaxy", []), landed)
        self.assertNotIn("error", moving, moving)
        self.assertGreater(moving["mixed"], 0, moving)
        self.assertNotEqual(moving["turning"], [], moving)

    def test_tab_reaches_every_spot_of_the_shown_level_and_each_names_its_kind_and_label(self):
        steps = [self.step("tab", probe(SHOWN), url=f"{self.base}?395-tab#harbour/galaxy"), self.step("tab-walk", "window.tabbed", keys=["Tab"] * TABS)]
        shown, tabbed = self.results("tab", steps)
        self.assertNotIn("error", shown, shown)
        self.assertEqual(shown["level"], "z1", shown)
        spots = {spot for spot, _, _ in shown["spots"]}
        self.assertEqual(spots - set(tabbed), set(), (shown, tabbed))
        named = [spot for spot, kind, name in shown["spots"] if isinstance(name, str) and name.split(" ", 1)[0].lower() == kind and len(name) > len(kind) + 1]
        self.assertEqual(named, [spot for spot, _, _ in shown["spots"]], shown)


if __name__ == "__main__":
    unittest.main()
