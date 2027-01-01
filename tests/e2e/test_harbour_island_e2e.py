from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import harbour_kit as kit
import hub_e2e_kit as base
import test_steady_marks_e2e as marks

OUT = Path(os.environ.get("E2E_OUT") or Path(tempfile.gettempdir()) / "hub-346-harbour-island-shots")
FRAMES = 120
FULL, HOT, STILL = 32, 11, 2
BUSY_MS = 60
LOADS = {"calm": None, "cool": None, "hot": {"cpu": 99, "upper": 10}}
REDUCED = [{"name": "prefers-reduced-motion", "value": "reduce"}]
JOB = {"kind": "gate", "agent": "Ann", "session": "e2e-ann", "task": "e2e-t1", "reason": "", "eta_s": None, "override": False, "class": "feature", "cmd": "make test"}
LENS = {
    "nodes": [{"id": "e2e-ann", "kind": "session", "label": "Ann"}, {"id": "e2e-bob", "kind": "session", "label": "Bob"}, {"id": "e2e-sub", "kind": "subagent", "label": "Helper", "parent": "e2e-ann"}],
    "presence": {"e2e-ann": "working", "e2e-bob": "alive"},
    "tasks": [{"task": "e2e-t1", "worker": "Ann", "repo": "e2e/island", "ended": None, "kind": "work"}],
    "jobs": [{**JOB, "id": "e2e-a1", "status": "active", "position": None}],
}
ISLAND = """(async () => {@HELPERS@
  const screen = () => document.querySelector("#main .harbour-island");
  const stage = () => document.querySelector("#main .harbour-island .harbour-stage");
  const spot = (id) => document.querySelector(`#main .island-spot[data-entity="${CSS.escape(id)}"]`);
  await screenShown(8000);
  const ready = await until(() => screen() && screen().dataset.ready !== "false" && screen().dataset.ready, 20000);
  if (ready !== "true") {
    return {error: `island not ready: ${ready}`};
  }
  await until(() => spot("agent:e2e-ann"), 15000);
  const drawn = await e2eWaits.until(() => Number(screen().dataset.drawn) >= 3 && Number(screen().dataset.drawn), 15000);
  const faced = Boolean(await until(() => document.querySelector("#main .island-face:not([hidden])"), 8000));
  await rest();
  const misplaced = [...document.querySelectorAll("#main .island-face:not([hidden])")].filter((face) => {
    const disc = face.getBoundingClientRect();
    const body = spot(face.dataset.entity).getBoundingClientRect();
    const [x, y] = [disc.left + disc.width / 2, disc.top + disc.height / 2];
    return x < body.left || x > body.right || y < body.top || y > body.top + body.height / 2;
  }).map((face) => face.dataset.entity);
  const sized = () => [...document.querySelectorAll("#main .island-face:not([hidden])")].map((node) => ({entity: node.dataset.entity, sprite: node.dataset.sprite,
    want: 2 * HARBOUR_POSES.discs[node.dataset.sprite].r * Number(node.dataset.px), got: node.querySelector(".avatar").getBoundingClientRect().width}));
  const overview = sized();
  const statuses = performance.getEntriesByType("resource").filter((entry) => entry.name.includes("/harbour/poses/")).map((entry) => entry.responseStatus);
  await rest();
  const box = (node) => {
    const rect = node.getBoundingClientRect();
    return {top: rect.top, bottom: rect.bottom, left: rect.left, right: rect.right};
  };
  const above = document.querySelector(".shell").previousElementSibling;
  const layout = {stage: box(stage()), top: {bottom: Math.max(box(document.querySelector("header.top")).bottom, above.getClientRects().length ? box(above).bottom : 0)},
    dock: box(document.getElementById("dock")), width: window.innerWidth};
  const cams = () => [...document.querySelectorAll("#page-hidden .island-cams [data-camera]")].map((node) => [node.dataset.camera, node.getAttribute("aria-pressed")]);
  const bar = {cams: cams(), inDock: Boolean(document.querySelector("#dock .island-cams"))};
  const keyed = [];
  for (const key of ["2", "3", "1"]) {
    stage().dispatchEvent(new KeyboardEvent("keydown", {key, bubbles: true, cancelable: true}));
    keyed.push(screen().dataset.camera);
  }
  document.querySelector('#page-hidden .island-cams [data-camera="side"]').click();
  const clicked = {camera: screen().dataset.camera, cams: cams()};
  const zoom = Number(screen().dataset.zoom);
  stage().dispatchEvent(new KeyboardEvent("keydown", {key: "+", bubbles: true, cancelable: true}));
  const zoomed = Number(screen().dataset.zoom);
  const pictures = performance.getEntriesByType("resource").map((entry) => entry.name).filter((name) => name.includes("/harbour/poses/"));
  const ann = spot("agent:e2e-ann").getBoundingClientRect();
  const spots = [...document.querySelectorAll("#main .island-spot")].map((node) => node.dataset.entity).sort();
  const press = async (key) => {
    stage().dispatchEvent(new KeyboardEvent("keydown", {key, bubbles: true, cancelable: true}));
    await painted(90, "the camera glides to its place frame by frame");
    await rest();
  };
  await press("-");
  await press("2");
  const close = sized();
  await press("1");
  return {layout, bar, keyed, clicked, zoom, zoomed, pictures: pictures.length, foreign: pictures.filter((name) => new URL(name).origin !== location.origin), ann: {w: ann.width, h: ann.height}, spots, drawn, faced, statuses, misplaced, overview, close};
})()"""
HOME = """(async () => {@HELPERS@
  location.hash = "#harbour/island";
  await screenShown(8000);
  await until(() => document.querySelector("#page-hidden .island-cams"), 8000);
  const island = document.querySelectorAll("#page-hidden .island-cams").length;
  location.hash = "#home";
  await screenShown(8000);
  await rest();
  return {island, cams: document.querySelectorAll(".island-cams").length, canvas: document.querySelectorAll(".island-canvas").length};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestHarbourIsland(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)

    def test_chromium_shows_the_island_full_bleed_with_cameras_in_the_top_bar_and_pose_figures(self):
        step = {"width": 1366, "height": 768, "url": f"{self.base}?346-island#harbour/island", "probe": ISLAND.replace("@HELPERS@", base.HELPERS),
                "shot": str(OUT / "chromium-island.png")}
        home = {"width": 1366, "height": 768, "url": f"{self.base}?346-home#home", "probe": HOME.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-home.png")}
        data = self.drive([step, home], None, init=kit.INIT.replace("@LENS@", json.dumps(LENS)).replace("@EXTRA@", ""))
        (OUT / "chromium-island.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found, left = data["results"]
        self.assertNotIn("error", found, found)
        self.assertEqual(left, {"island": 1, "cams": 0, "canvas": 0}, left)
        layout = found["layout"]
        self.assertLessEqual(abs(layout["stage"]["top"] - layout["top"]["bottom"]), 1, layout)
        self.assertLessEqual(abs(layout["stage"]["bottom"] - layout["dock"]["top"]), 1, layout)
        self.assertLessEqual(abs(layout["stage"]["left"]), 1, layout)
        self.assertLessEqual(abs(layout["stage"]["right"] - layout["width"]), 1, layout)
        self.assertEqual(found["bar"], {"cams": [["overview", "true"], ["close", "false"], ["side", "false"]], "inDock": False}, found)
        self.assertEqual(found["keyed"], ["close", "side", "overview"], found)
        self.assertEqual(found["clicked"], {"camera": "side", "cams": [["overview", "false"], ["close", "false"], ["side", "true"]]}, found)
        self.assertGreater(found["zoomed"], found["zoom"], found)
        self.assertGreater(found["pictures"], 0, found)
        self.assertEqual(set(found["statuses"]), {200}, found)
        self.assertGreaterEqual(found["drawn"], 3, found)
        self.assertTrue(found["faced"], found)
        self.assertEqual(found["misplaced"], [], found)
        for camera in ("overview", "close"):
            with self.subTest(camera=camera):
                faces = found[camera]
                self.assertTrue(faces, found)
                self.assertEqual([one for one in faces if abs(one["got"] - one["want"]) > 0.15 * one["want"]], [], faces)
        self.assertLess(max(one["got"] for one in found["overview"]), min(one["got"] for one in found["close"]), found)
        self.assertEqual(found["foreign"], [], found)
        self.assertGreater(found["ann"]["w"], 0, found)
        self.assertGreater(found["ann"]["h"], 0, found)
        self.assertTrue({"agent:e2e-ann", "agent:e2e-bob", "subagent:e2e-sub"} <= set(found["spots"]), found)

    def test_chromium_draws_the_island_at_its_own_pace_slower_on_a_hot_processor_and_not_at_all_without_motion(self):
        steps = [{"width": 640, "height": 480, "url": f"{self.base}?70-{name}#home", "probe": marks.flow("island_pace", {"cpu": cpu, "frames": FRAMES}), "shot": str(OUT / f"chromium-island-{name}.png"),
                  **({"media": REDUCED} if name == "calm" else {})} for name, cpu in LOADS.items()]
        found = dict(zip(LOADS, self.drive(steps, None, init=kit.INIT.replace("@LENS@", json.dumps(LENS)).replace("@EXTRA@", ""))["results"], strict=True))
        self.assertEqual([one["error"] for one in found.values() if "error" in one], [])
        rates = {name: one["drawn"] / one["seconds"] for name, one in found.items()}
        self.assertLessEqual(rates["calm"], STILL, found)
        self.assertLessEqual(rates["hot"], HOT, found)
        self.assertLessEqual(rates["cool"], FULL, found)
        self.assertGreater(rates["cool"], rates["hot"], found)

    def test_chromium_lowers_the_detail_of_the_island_and_lets_it_stand_while_its_frames_take_too_long(self):
        step = {"width": 640, "height": 480, "url": f"{self.base}?151-detail#home", "probe": marks.flow("island_detail", {"frames": FRAMES, "busy": BUSY_MS}), "shot": str(OUT / "chromium-island-detail.png")}
        found = self.drive([step], None, init=kit.INIT.replace("@LENS@", json.dumps(LENS)).replace("@EXTRA@", ""))["results"][0]
        self.assertNotIn("error", found, found)
        self.assertLessEqual(found["drawn"] / found["seconds"], STILL, found)
        self.assertEqual((found["detail"], found["share"]), ("0", 0.5), found)


if __name__ == "__main__":
    unittest.main()
