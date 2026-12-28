from __future__ import annotations

import itertools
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
import test_design_standard_e2e as design

OUT = Path(os.environ.get("E2E_OUT") or Path(tempfile.gettempdir()) / "hub-317-harbour-shots")
REPO = "e2e/harbour"
JOB = {"kind": "gate", "agent": "Ann", "session": "e2e-ann", "task": "e2e-t1", "reason": "", "eta_s": None, "override": False, "class": "feature", "cmd": "make test"}
LENS = {
    "nodes": [
        {"id": "e2e-ann", "kind": "session", "label": "Ann"},
        {"id": "e2e-cid", "kind": "session", "label": "Cid"},
        {"id": "e2e-dee", "kind": "session", "label": "Dee"},
        {"id": "e2e-sub", "kind": "subagent", "label": "Helper", "parent": "e2e-ann"},
        {"id": "e2e-ext", "kind": "session", "label": "Visitor", "scope": "external"},
    ],
    "presence": {"e2e-ann": "working", "e2e-cid": "alive", "e2e-dee": "sleeping"},
    "tasks": [{"task": "e2e-t1", "worker": "Ann", "repo": REPO, "ended": None, "kind": "work"}],
    "jobs": [
        {**JOB, "id": "e2e-a1", "status": "active", "position": None},
        {**JOB, "id": "e2e-w1", "status": "waiting", "position": 1, "barrier": True},
        {**JOB, "id": "e2e-w2", "status": "waiting", "position": 2},
        {**JOB, "id": "e2e-w3", "status": "waiting", "position": 3},
    ],
}
TASKS_BADGE = 7
OPENED = """(async () => {@HELPERS@@KIT@
  if (!(await ready())) {
    return {error: "no harbour scene with the lens"};
  }
  const harbour = await (await fetch("/api/harbour", {cache: "no-store"})).json();
  const canvas = document.querySelector("#main .harbour-canvas");
  const frame = stage().getBoundingClientRect();
  const main = document.getElementById("main").getBoundingClientRect();
  const pixels = canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height).data;
  let inked = 0;
  for (let at = 3; at < pixels.length; at += 4 * 97) {
    inked += pixels[at] > 0 ? 1 : 0;
  }
  const seen = window.harbourSeen;
  const shed = seen.piers.find((pier) => pier.repo === @REPO@);
  return {
    stage: {width: frame.width, height: frame.height, bottom: frame.bottom, canvas: [canvas.clientWidth, canvas.clientHeight], main: {width: main.width, height: main.height, bottom: main.bottom}, viewport: [innerWidth, innerHeight], painted: inked},
    repos: harbour.repos, memory: harbour.memory, hash: location.hash, level: levelId(), z0: asked(),
    spots: spots().map((node) => ({id: node.dataset.entity, kind: kindOf(node), label: node.getAttribute("aria-label"), actions: entity(node.dataset.entity).actions, problem: node.dataset.problem})),
    boxes: Object.fromEntries(["agent:e2e-ann", "agent:e2e-cid", "agent:e2e-dee", "subagent:e2e-sub", "guest:e2e-ext", "station:break-room", "station:bunkhouse", "station:guest-pier"].map((id) => [id, entity(id) && entity(id).box])),
    shed: shed ? shed.shed : null,
    crates: seen.entities.filter((one) => one.kind === "crate").map((one) => ({id: one.id, slot: one.slot === undefined ? null : one.slot, x: one.box.x, problem: one.problem})),
    booms: seen.entities.filter((one) => one.kind === "boom").map((one) => ({id: one.id, x: one.box.x})),
    signals: seen.sprites.filter((one) => one.state === "memory:stop").map((one) => one.entity),
    faces: all("#main .harbour-face").map((node) => ({id: node.dataset.entity, hidden: node.hidden, avatar: Boolean(node.querySelector(".avatar, img, svg"))})),
    drawnFaces: seen.sprites.filter((one) => one.face).map((one) => one.entity),
  };
})()"""
BELTED = """(async () => {@HELPERS@
  const belts = () => ['.harbour-face[data-entity="operator:Operator"]', '.harbour-spot[data-entity="operator:Operator"] .harbour-tag'].map((at) => {
    const ring = document.querySelector(`#main ${at} [data-belt]`);
    return ring ? ring.dataset.belt : "";
  });
  const before = belts();
  window.harbourLens.belts = {Operator: {belt: "Black", pool: "humans", score: null, override: false}};
  await until(() => belts().every((belt) => belt === "black"), 25000);
  return {before, after: belts()};
})()"""
TILES = """(async () => {@HELPERS@@KIT@
  if (!(await ready())) {
    return {error: "no harbour scene with the lens"};
  }
  const first = {level: levelId(), asked: asked()};
  const windows = [];
  for (let step = 1; step < levels().length; step += 1) {
    const [x, y] = local(spotOf("queue:railway"));
    performance.clearResourceTimings();
    zoomTo(levels()[step].home, x, y);
    await settled();
    const rect = viewAt();
    const visible = tileKeys(rect, levelAt(), 0.05);
    windows.push({want: levels()[step].id, level: levelId(), asked: asked(), visible, offscreen: tileKeys(world(), levelAt(), 0).filter((one) => !visible.includes(one))});
  }
  return {first, windows};
})()"""
ZOOM = """(async () => {@HELPERS@@KIT@
  if (!(await ready())) {
    return {error: "no harbour scene with the lens"};
  }
  const [x, y] = local(spotOf("queue:railway"));
  const ramp = [{scale: scaleAt(), level: levelId()}];
  for (let step = 0; step < 120 && levelAt() < levels().length - 1; step += 1) {
    await redrawn(() => wheel(-40, x, y));
    ramp.push({scale: scaleAt(), level: levelId()});
  }
  key("0");
  await settled();
  const jumps = [];
  for (const shift of [false, false, true]) {
    const before = levelAt();
    const seen = [scaleAt()];
    dblclick(...centre(), shift);
    const begin = performance.now();
    while (performance.now() - begin < 900) {
      await frames(1);
      seen.push(scaleAt());
    }
    await settled();
    jumps.push({before, after: levelAt(), distinct: new Set(seen).size});
  }
  return {ramp, jumps};
})()"""
FILTERS = """(async () => {@HELPERS@@KIT@
  if (!(await ready())) {
    return {error: "no harbour scene with the lens"};
  }
  const labels = {principal: "Spotlight one principal; the rest dims", repo: "Only one repository's pier, crew and crates", type: "Only one kind of thing", problems: "Problems only"};
  const control = (name) => document.querySelector(`.harbour-tools :is(select, button)[aria-label="${labels[name]}"]`);
  const lit = () => Object.fromEntries(spots().map((node) => [node.dataset.entity, node.dataset.lit]));
  const pick = async (name, value) => {
    const select = control(name);
    select.value = value;
    await redrawn(() => select.dispatchEvent(new Event("change", {bubbles: true})));
    return {value: select.value, lit: lit()};
  };
  const principal = await pick("principal", "e2e-ann");
  await pick("principal", "");
  const repo = await pick("repo", @REPO@);
  await pick("repo", "");
  const type = await pick("type", "crate");
  await pick("type", "");
  await redrawn(() => control("problems").click());
  const problems = {pressed: control("problems").getAttribute("aria-pressed"), lit: lit()};
  await redrawn(() => control("problems").click());
  const cleared = lit();
  const search = document.querySelector('.harbour-tools input[type="search"][aria-label="Find and fly to"]');
  search.value = "Ann";
  search.dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", bubbles: true, cancelable: true}));
  await settled();
  const found = spotOf("agent:e2e-ann");
  const [fx, fy] = local(found);
  return {principal, repo, type, problems, cleared,
    search: {focus: screen().dataset.focus, active: document.activeElement === found, at: [fx / stage().clientWidth, fy / stage().clientHeight], level: levelAt(), shown: found.dataset.shown}};
})()"""
CALM = """(async () => {@HELPERS@@KIT@
  if (!(await ready())) {
    return {error: "no harbour scene with the lens"};
  }
  const canvas = document.querySelector("#main .harbour-canvas");
  const digest = () => {
    const pixels = canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height).data;
    let sum = 0;
    for (let at = 0; at < pixels.length; at += 4093) {
      sum = (sum * 31 + pixels[at]) % 1000000007;
    }
    return sum;
  };
  const first = digest();
  await painted(72, "a sea that still moved would have changed");
  const still = digest() === first;
  const before = scaleAt();
  const from = painting().count;
  dblclick(...centre(), false);
  const seen = [];
  for (let count = 0; count < 20; count += 1) {
    await frames(1);
    seen.push({scale: scaleAt(), paints: painting().count - from});
  }
  const rested = Boolean(await quiet());
  const moving = await busy();
  return {calm: matchMedia("(prefers-reduced-motion: reduce)").matches, still, before, seen, rested, moving};
})()"""
FOCUS = """(async () => {@HELPERS@@KIT@
  if (!(await ready())) {
    return {error: "no harbour scene with the lens"};
  }
  stage().focus();
  window.harbourWalk = [];
  document.addEventListener("focusin", (event) => event.target.classList.contains("harbour-spot") && window.harbourWalk.push(event.target.dataset.entity));
  const walkable = ["station", "railway", "worker", "apprentice", "guest", "person", "operator", "crate", "boom"];
  const counted = (list) => Object.fromEntries(walkable.map((kind) => [kind, list.filter((one) => one.kind === kind).length]));
  return {focused: document.activeElement === stage(), order: spots().map((node) => node.dataset.entity), kinds: spots().map(kindOf),
    reachable: spots().every((node) => node.tagName === "BUTTON" && !node.disabled && node.tabIndex === 0 && (node.getAttribute("aria-label") || "").trim()),
    spots: counted(spots().map((node) => ({kind: kindOf(node)}))), entities: counted(window.harbourSeen.entities)};
})()"""
WALKED = """(async () => {@HELPERS@@KIT@
  await settled();
  const node = document.activeElement;
  const spot = Boolean(node && node.classList.contains("harbour-spot"));
  if (!spot) {
    return {spot};
  }
  const style = getComputedStyle(node);
  const inside = Boolean(await until(() => within(node), 4000));
  const words = node.querySelector(".harbour-tag-text");
  return {spot, id: node.dataset.entity, label: node.getAttribute("aria-label"), ring: node.matches(":focus-visible"), outline: [style.outlineStyle, parseFloat(style.outlineWidth)],
    tag: Boolean(words && words.checkVisibility() && text(words)), focus: screen().dataset.focus, walk: window.harbourWalk, inside};
})()"""
QUEUE = """(async () => {@HELPERS@@KIT@
  if (!(await ready())) {
    return {error: "no harbour scene with the lens"};
  }
  const fitted = {scale: scaleAt(), level: levelId()};
  const opened = [...(window.harbourClosed || [])];
  await redrawn(() => zoomTo(levels()[2].home, ...centre()));
  const zoomed = {scale: scaleAt(), level: levelId()};
  if (!(await queuePage())) {
    return {error: "no Tasks › Queue"};
  }
  const link = await until(() => document.querySelector('#main .queue-modes [data-mode="harbour"]'), 8000);
  const href = link ? link.getAttribute("href") : null;
  link.click();
  await until(() => screen() && screen().dataset.panel === "harbour/queue" && screen().dataset.focus === "queue:railway", 15000);
  await settled();
  const [x, y] = local(spotOf("queue:railway"));
  const operator = document.querySelector('#main .harbour-face[data-entity="operator:Operator"]');
  const aimed = {hash: location.hash, focus: screen().dataset.focus, level: levelAt(), at: [x / stage().clientWidth, y / stage().clientHeight],
    face: operator ? {hidden: operator.hidden, avatar: Boolean(operator.querySelector(".avatar, img, svg"))} : null};
  location.hash = "#home";
  await screenShown(8000);
  location.hash = "#harbour/bay";
  await ready();
  await settled();
  const again = {scale: scaleAt(), level: levelId(), fit: HarbourCamera.fitScale(window.harbourSeen.world, painting().viewport)};
  Object.defineProperty(document, "hidden", {configurable: true, get: () => true});
  document.dispatchEvent(new Event("visibilitychange"));
  delete document.hidden;
  return {fitted, zoomed, href, aimed, again, closes: {opened, after: window.harbourClosed || []}};
})()"""
BROKE = """(async () => {@HELPERS@@KIT@
  if (!(await ready())) {
    return {error: "no harbour scene with the lens"};
  }
  const badge = await until(() => {
    const node = document.querySelector("#tabs a.badge");
    return node && node.textContent === "@BADGE@" ? node : null;
  }, 15000);
  const broken = () => all(".notice.toast").filter((node) => text(node.querySelector(".notice-title")).includes(" e2e-"));
  await e2eWaits.until(() => broken().length >= @BROKEN@, 8000);
  await dwell(2500, "a notice told twice counts up only with the next frames and states");
  const notices = broken()
    .map((node) => ({title: text(node.querySelector(".notice-title")), repeated: !node.querySelector(".notice-count").hidden}));
  return {badge: Boolean(badge), notices, drawn: painting().count, spots: spots().length,
    sprites: window.harbourSeen.sprites.map((one) => one.id).filter((id) => id.startsWith("e2e/") || id.startsWith("station:")).length,
    unbound: window.harbourSeen.sprites.some((one) => one.id === "e2e/unbound")};
})()"""
DESIGNED = """(async () => {@HELPERS@@KIT@@DESIGN@
  if (!(await ready())) {
    return {error: "no harbour scene with the lens"};
  }
  await rest();
  return {findings: designFindings().filter((finding) => finding.area === "view")};
})()"""
WALK = 3


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS).replace("@KIT@", kit.KIT).replace("@DESIGN@", design.DESIGN).replace("@REPO@", json.dumps(REPO)).replace("@BADGE@", str(TASKS_BADGE)).replace("@BROKEN@", str(len(kit.BROKEN_IDS)))


def inside(box: dict, other: dict, slack: float = 1e-6) -> bool:
    """Args:
        box: the outer world box {x, y, w, h}.
        other: the inner world box.
        slack: the float rounding a sum of world units may carry.

    Returns:
        Whether other lies within box.
    """
    return (other["x"] >= box["x"] - slack and other["y"] >= box["y"] - slack and other["x"] + other["w"] <= box["x"] + box["w"] + slack
            and other["y"] + other["h"] <= box["y"] + box["h"] + slack)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestHarbourMap(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.write_council({"watch.json": {"memory_stage": "stop"}})

    def step(self, name: str, template: str, **extra: object) -> dict:
        """Args:
            name: the step's slug in its URL and screenshot.
            template: the probe, before probe() fills it.
            extra: driver keys that replace the defaults of a 1366 x 768 step on #harbour.

        Returns:
            One step of the CDP driver.
        """
        return {"width": 1366, "height": 768, "url": f"{self.base}?317-{name}#harbour", "probe": probe(template), "shot": str(OUT / f"chromium-{name}.png"), **extra}

    def results(self, name: str, steps: list[dict], lens: dict = LENS, extra: str = "") -> list[dict]:
        """Args:
            name: the slug of the run's JSON and screenshots.
            steps: the CDP driver's steps.
            lens: what the wrapped fetch merges into every /api/state answer.
            extra: script run once the registry is loaded, beside the scene spy.

        Returns:
            Every step's probe result, each a dict without an error, the page without an uncaught exception.
        """
        data = self.drive(steps, None, init=kit.INIT.replace("@LENS@", json.dumps(lens)).replace("@EXTRA@", extra))
        (OUT / f"chromium-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for result in data["results"]:
            self.assertIsInstance(result, dict, data["results"])
            self.assertNotIn("error", result, result)
        return data["results"]

    def test_chromium_opens_the_harbour_full_size_with_every_station_a_pier_per_repo_and_the_yard_in_place(self):
        belted = {"width": 1366, "height": 768, "probe": probe(BELTED), "shot": str(OUT / "chromium-belted.png")}
        found, belts = self.results("open", [self.step("open", OPENED), belted])
        stage = found["stage"]
        self.assertEqual(found["hash"], "#harbour")
        self.assertGreaterEqual(stage["width"], stage["main"]["width"] * 0.9, stage)
        self.assertGreaterEqual(stage["main"]["width"], stage["viewport"][0] * 0.8, stage)
        self.assertGreaterEqual(stage["height"], stage["main"]["height"] * 0.7, stage)
        self.assertLessEqual(abs(stage["bottom"] - stage["main"]["bottom"]), 32, stage)
        self.assertEqual(stage["canvas"], [round(stage["width"]), round(stage["height"])], stage)
        self.assertGreater(stage["painted"], 0, stage)
        ids = {spot["id"]: spot for spot in found["spots"]}
        for station in ("lighthouse", "harbour-office", "forge", "warehouse", "guest-pier"):
            self.assertIn(f"station:{station}", ids)
        self.assertIn("queue:railway", ids)
        for repo in [*found["repos"], REPO]:
            self.assertEqual(ids[f"repo:{repo}"]["kind"], "pier")
        boxes = found["boxes"]
        self.assertTrue(inside(found["shed"], boxes["agent:e2e-ann"]), found)
        self.assertTrue(inside(found["shed"], boxes["subagent:e2e-sub"]), found)
        self.assertTrue(inside(boxes["station:break-room"], boxes["agent:e2e-cid"]), found)
        self.assertTrue(inside(boxes["station:bunkhouse"], boxes["agent:e2e-dee"]), found)
        dock = boxes["station:guest-pier"]
        guest = boxes["guest:e2e-ext"]
        self.assertTrue(dock["x"] <= guest["x"] and guest["x"] + guest["w"] <= dock["x"] + dock["w"], found)
        self.assertNotIn("assign", ids["guest:e2e-ext"]["actions"])
        self.assertIn("assign", ids["agent:e2e-ann"]["actions"])
        waiting = sorted((job for job in LENS["jobs"] if job["status"] == "waiting"), key=lambda job: job["position"])
        slotted = sorted((crate for crate in found["crates"] if crate["slot"] is not None), key=lambda crate: crate["slot"])
        self.assertEqual([crate["id"] for crate in slotted], [f"job:{job['id']}" for job in waiting])
        self.assertEqual([boom["id"] for boom in found["booms"]], [f"hold:{job['id']}" for job in waiting if job.get("barrier")])
        self.assertEqual(found["memory"], "stop")
        self.assertIn("station:signal-mast", found["signals"])
        self.assertEqual((ids["queue:railway"]["problem"], ids["station:signal-mast"]["problem"]), ("true", "true"))
        self.assertTrue(all(crate["problem"] for crate in slotted), slotted)
        faces = {face["id"]: face for face in found["faces"]}
        self.assertTrue(faces["operator:Operator"]["avatar"], faces)
        self.assertTrue(faces["operator:Operator"]["hidden"], faces)
        self.assertNotIn("operator:Operator", found["drawnFaces"])
        self.assertIn("agent:e2e-ann", found["drawnFaces"])
        self.assertNotIn("black", belts["before"], belts)
        self.assertEqual(belts["after"], ["black", "black"], belts)

    def test_chromium_asks_only_for_the_atlas_tiles_of_the_visible_area_at_each_level(self):
        (found,) = self.results("tiles", [self.step("tiles", TILES)])
        first = found["first"]
        self.assertEqual(first["level"], "Z0")
        self.assertTrue(first["asked"], first)
        self.assertTrue(all(tile.startswith("Z0/") for tile in first["asked"]), first)
        for window in found["windows"]:
            with self.subTest(level=window["want"]):
                self.assertEqual(window["level"], window["want"], window)
                self.assertLessEqual(set(window["asked"]), set(window["visible"]), window)
                self.assertFalse(set(window["asked"]) & set(window["offscreen"]), window)
        self.assertTrue(found["windows"][0]["asked"], found["windows"][0])
        self.assertTrue(found["windows"][-1]["offscreen"], found["windows"][-1])

    def test_chromium_zooms_smoothly_through_every_level_and_a_double_click_jumps_one_level(self):
        (found,) = self.results("zoom", [self.step("zoom", ZOOM)])
        ramp = found["ramp"]
        levels = [entry["level"] for entry in ramp]
        self.assertEqual(sorted(set(levels)), ["Z0", "Z1", "Z2", "Z3"], levels)
        self.assertEqual(levels, sorted(levels), levels)
        ratios = [after["scale"] / before["scale"] for before, after in itertools.pairwise(ramp) if before["scale"]]
        self.assertTrue(all(1 <= ratio <= 1.2 for ratio in ratios), ratios)
        first, second, back = found["jumps"]
        self.assertEqual((first["after"], second["after"], back["after"]), (first["before"] + 1, second["before"] + 1, back["before"] - 1), found["jumps"])
        self.assertTrue(all(jump["distinct"] > 2 for jump in found["jumps"]), found["jumps"])

    def test_chromium_filters_dim_the_rest_and_the_search_flies_to_the_found_worker(self):
        (found,) = self.results("filters", [self.step("filters", FILTERS)])
        principal = found["principal"]
        self.assertEqual(principal["value"], "e2e-ann")
        self.assertEqual([principal["lit"][key] for key in ("agent:e2e-ann", "subagent:e2e-sub", "agent:e2e-cid", "station:lighthouse")], ["true", "true", "false", "false"])
        self.assertEqual([found["repo"]["lit"][key] for key in (f"repo:{REPO}", "agent:e2e-ann", "agent:e2e-cid")], ["true", "true", "false"])
        crates = [f"job:{job['id']}" for job in LENS["jobs"]]
        self.assertTrue(all(found["type"]["lit"][key] == "true" for key in crates), found["type"])
        self.assertEqual(found["type"]["lit"]["station:lighthouse"], "false")
        self.assertEqual(found["problems"]["pressed"], "true")
        self.assertEqual([found["problems"]["lit"][key] for key in ("queue:railway", "station:lighthouse")], ["true", "false"])
        self.assertEqual(set(found["cleared"].values()), {"true"})
        search = found["search"]
        self.assertEqual((search["focus"], search["active"], search["shown"]), ("agent:e2e-ann", True, "true"), search)
        self.assertGreaterEqual(search["level"], 1, search)
        self.assertTrue(all(0.3 <= share <= 0.7 for share in search["at"]), search)

    def test_chromium_shows_a_static_picture_under_reduced_motion(self):
        (found,) = self.results("calm", [self.step("calm", CALM, media=[{"name": "prefers-reduced-motion", "value": "reduce"}])])
        self.assertTrue(found["calm"], found)
        self.assertTrue(found["still"], found)
        scales = {frame["scale"] for frame in found["seen"]}
        self.assertEqual(len(scales), 1, found["seen"])
        self.assertNotEqual(scales.pop(), found["before"])
        self.assertEqual((found["rested"], found["moving"]), (True, False), found["seen"])

    def test_chromium_walks_every_station_worker_and_crate_by_tab_with_a_visible_focus_and_label(self):
        def tab(name: str, presses: int) -> dict:
            return {"width": 1366, "height": 768, "keys": ["Tab"] * presses, "probe": probe(WALKED), "shot": str(OUT / f"chromium-walk-{name}.png")}

        (known,) = self.results("order", [self.step("order", FOCUS)])
        to_worker, to_crate = known["kinds"].index("worker"), known["kinds"].index("crate")
        self.assertTrue(WALK <= to_worker < to_crate, known["kinds"])
        raced = {"width": 1366, "height": 768, "wait": 0, "probe": probe(kit.RACED), "shot": str(OUT / "chromium-walk-raced.png")}
        steps = [self.step("focus", FOCUS), *(tab(str(at), 1) for at in range(WALK)), tab("worker", to_worker + 1 - WALK), tab("crate", to_crate - to_worker), raced]
        start, *results, race = self.results("walk", steps)
        stations, (worker, crate) = results[:WALK], results[WALK:]
        self.assertEqual((race["before"], race["inside"], race["focus"]), (True, True, "agent:e2e-cid"), race)
        self.assertTrue(start["focused"], start)
        self.assertTrue(start["reachable"], start)
        self.assertEqual(start["spots"], start["entities"])
        self.assertEqual(start["order"], known["order"])
        self.assertEqual(stations[0]["walk"], start["order"][:1])
        self.assertEqual([step.get("id") for step in stations], start["order"][:WALK])
        self.assertEqual((worker.get("id"), crate.get("id")), (start["order"][to_worker], start["order"][to_crate]))
        self.assertEqual([spot for spot, _ in itertools.groupby(crate["walk"])], start["order"][: to_crate + 1])
        self.assertTrue(worker["id"].startswith("agent:") and crate["id"].startswith("job:"), (worker, crate))
        for step in [*stations, worker, crate]:
            with self.subTest(spot=step.get("id")):
                self.assertTrue(step["spot"] and step["label"] and step["ring"] and step["tag"] and step["inside"], step)
                self.assertNotEqual(step["outline"][0], "none")
                self.assertGreaterEqual(step["outline"][1], 2)
                self.assertEqual(step["focus"], step["id"])

    def test_chromium_opens_the_harbour_on_the_crane_queue_from_tasks_queue_and_on_the_bay_after_another_screen(self):
        (found,) = self.results("queue", [self.step("queue", QUEUE, url=f"{self.base}?317-queue#harbour/bay")], extra=kit.CLOSES)
        self.assertEqual(found["closes"], {"opened": [], "after": [False, False, True]}, found)
        self.assertEqual(found["fitted"]["level"], "Z0", found)
        self.assertEqual(found["zoomed"]["level"], "Z2", found)
        self.assertEqual(found["href"], "#harbour/queue")
        aimed = found["aimed"]
        self.assertEqual((aimed["hash"], aimed["focus"]), ("#harbour/queue", "queue:railway"), aimed)
        self.assertGreaterEqual(aimed["level"], 1, aimed)
        self.assertTrue(all(0.2 <= share <= 0.8 for share in aimed["at"]), aimed)
        self.assertEqual(aimed["face"], {"hidden": False, "avatar": True}, aimed)
        again = found["again"]
        self.assertEqual(again["level"], "Z0", found)
        self.assertAlmostEqual(again["scale"], again["fit"], delta=0.02)
        self.assertGreater(found["zoomed"]["scale"], again["fit"] * 2)

    def test_chromium_keeps_the_hub_and_the_harbour_running_when_registered_entries_throw(self):
        (found,) = self.results("broken", [self.step("broken", BROKE)], lens={**LENS, "badges": {"tasks": TASKS_BADGE}}, extra=kit.BROKEN)
        self.assertTrue(found["badge"], found)
        self.assertGreater(found["drawn"], 0, found)
        self.assertGreater(found["spots"], 0, found)
        self.assertGreater(found["sprites"], 0, found)
        self.assertFalse(found["unbound"], found)
        self.assertEqual(sorted(notice["title"] for notice in found["notices"]), sorted(f"Harbour {name} failed" for name in kit.BROKEN_IDS))
        self.assertFalse(any(notice["repeated"] for notice in found["notices"]), found["notices"])

    def test_chromium_keeps_the_harbour_inside_its_frame_with_symbols_and_tooltips_at_900_and_1440(self):
        for found in self.results("design", [self.step(f"design-{width}", DESIGNED, width=width, height=height) for width, height in design.WIDTHS]):
            self.assertEqual(found["findings"], [], found)


if __name__ == "__main__":
    unittest.main()
