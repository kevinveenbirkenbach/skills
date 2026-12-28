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
import test_design_standard_e2e as design

OUT = Path(os.environ.get("E2E_OUT") or Path(tempfile.gettempdir()) / "hub-317-tours-shots")
REPO = "e2e/harbour"
TOURS = ("request-to-ship", "error", "who", "today")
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
    ],
}
INIT = """() => {
  const lens = @LENS@;
  const repo = @REPO@;
  const start = Date.now() / 1000;
  const hours = (count) => start - count * 3600;
  const pass = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = String(typeof input === "string" ? input : input.url);
    const response = await pass(input, init);
    const harbour = url.startsWith("/api/harbour") && !url.startsWith("/api/harbour/");
    if (!url.startsWith("/api/state") && !harbour) {
      return response;
    }
    const real = await response.json();
    const now = Date.now() / 1000;
    const graph = real.graph || {};
    const radio = [
      {ts: hours(22), class: "post", from: "Ann", source: "e2e-ann", to: ["Cid"], targets: ["e2e-cid"], text: "Morning post", readers: []},
      {ts: hours(21), class: "call", from: "Cid", source: "e2e-cid", to: ["Ann"], targets: ["e2e-ann"], text: "A call", readers: []},
    ];
    const merged = harbour ? {...real, releases: {[repo]: {merged: [], changelog: [], gates: [], ci: null, tags: [[hours(5), "1.2.3"]]}}}
      : {...real, graph: {...graph, everyone: [...(graph.everyone || graph.nodes || []), ...lens.nodes]}, presence: {...(real.presence || {}), ...lens.presence},
        tasks: [...(real.tasks || []), ...lens.tasks], queue_jobs: lens.jobs, radio, grants: [{ts: hours(13), to: "e2e-ann", kind: "gate", id: "e2e-a0"}], jobs: [],
        since: hours(24), until: now, now};
    return new Response(JSON.stringify(merged), {status: 200, headers: {"Content-Type": "application/json"}});
  };
  const spy = window.setInterval(() => {
    if (typeof HarbourRegistry === "object") {
      window.clearInterval(spy);
      HarbourRegistry.register("event", {id: "e2e-tour-scene", on: "scene", run: ({scene}) => {
        window.harbourSeen = scene;
      }});
    }
  }, 5);
}"""
KIT = kit.FRAME + """
  const TOURS_BUTTON = 'button[aria-label="Guided tours"]';
  const screen = () => document.querySelector("#main .harbour-screen");
  const stage = () => document.querySelector("#main .harbour-stage");
  const spotOf = (id) => document.querySelector(`#main .harbour-spot[data-entity="${CSS.escape(id)}"]`);
  const bar = () => document.querySelector("#main .harbour-tour");
  const touring = () => Boolean(bar() && !bar().hidden);
  const seen = (node) => Boolean(node) && node.getClientRects().length > 0 && node.checkVisibility({visibilityProperty: true});
  const frames = (count) => new Promise((resolve) => {
    let left = count;
    const tick = () => {
      left -= 1;
      if (left <= 0) {
        resolve();
      } else {
        requestAnimationFrame(tick);
      }
    };
    requestAnimationFrame(tick);
  });
  const settled = quiet;
  const ready = async () => {
    await screenShown(8000);
    const seeded = await until(() => spotOf("agent:e2e-ann") && spotOf("hold:e2e-w1") && document.querySelector(TOURS_BUTTON) && document.querySelector("#main .harbour-tour") && window.harbourSeen, 25000);
    await settled();
    return Boolean(seeded);
  };
  const press = (key, extra) => (document.activeElement || document.body).dispatchEvent(new KeyboardEvent("keydown", {key, bubbles: true, cancelable: true, ...(extra || {})}));
  const rect = () => HarbourCamera.view(painting().cam, painting().viewport);
  const near = (a, b) => ["x0", "y0", "x1", "y1"].every((key) => Math.abs(a[key] - b[key]) < 0.05);
  const resting = () => {
    let last = null;
    let since = 0;
    let still = 0;
    return e2eWaits.untilTurned(() => {
      const now = rect();
      if (!last || !near(now, last)) {
        [last, since, still] = [now, performance.now(), 0];
        return false;
      }
      still += 1;
      return still >= 5 && performance.now() - since >= 300 && "resting";
    }, 4000, () => painted(1));
  };
  const entity = (id) => window.harbourSeen.entities.find((one) => one.id === id) || null;
  const arrived = (target) => {
    const view = rect();
    const found = target ? entity(target) : null;
    return target ? Boolean(found && HarbourCamera.meets(found.box, view)) : (view.x1 - view.x0) / window.harbourSeen.world.w >= 0.9;
  };
  const openTour = async (id) => {
    stage().focus();
    press("t");
    const items = await until(() => {
      const found = all('.ctx-menu:not([hidden]) [role="menuitem"]');
      return found.length && document.activeElement && document.activeElement.closest(".ctx-menu") ? found : null;
    }, 4000);
    if (!items) {
      return false;
    }
    const title = HarbourTour.TOURS.find((tour) => tour.id === id).title;
    const at = items.findIndex((node) => text(node.querySelector(".ctx-label")) === title);
    for (let step = 0; step < at; step += 1) {
      press("ArrowDown");
    }
    press("Enter");
    return Boolean(await until(touring, 4000));
  };
  const targetOf = () => {
    const spot = document.querySelector('#main .harbour-spot[data-tour="on"]');
    return spot ? spot.dataset.entity : null;
  };
  const progress = () => text(bar().querySelector(".harbour-tour-count"));
  const tourOf = () => (HarbourTour.TOURS.find((one) => bar().getAttribute("aria-label") === `Guided tour: ${one.title}`) || {id: null}).id;
  const mode = () => HarbourEngine.page().clock.mode;
  const read = () => {
    const node = bar();
    const caption = node.querySelector(".harbour-tour-caption");
    const target = targetOf();
    const spot = target ? spotOf(target) : null;
    const described = spot && spot.getAttribute("aria-describedby") ? document.getElementById(spot.getAttribute("aria-describedby")) : null;
    const [step, count] = progress().split("/").map(Number);
    return {tour: tourOf(), at: step - 1, count, target, caption: text(caption), role: caption.getAttribute("role"), live: caption.getAttribute("aria-live"),
      arrived: arrived(target), level: HARBOUR_SPRITES.levels[painting().level].id, mode: mode(),
      note: described ? {text: text(described), shown: seen(described)} : null, notes: !document.querySelector("#main .harbour-captions").hidden};
  };
"""
TOUR = """(async () => {@HELPERS@@KIT@@DESIGN@
  if (!(await ready())) {
    return {error: "no harbour scene with the lens"};
  }
  const before = rect();
  if (!(await openTour(@TOUR@))) {
    return {error: "the tour did not start by keyboard"};
  }
  bar().querySelector('[aria-label="Pause the tour"]').click();
  const steps = [];
  let findings = null;
  for (let guard = 0; guard < 20 && touring(); guard += 1) {
    const target = targetOf();
    await until(() => arrived(target), 4000);
    await resting();
    steps.push(read());
    findings = findings || designFindings().filter((finding) => finding.area === "view");
    const at = progress();
    press("ArrowRight");
    await until(() => !touring() || progress() !== at, 4000);
  }
  const back = await until(() => near(rect(), before), 4000);
  await frames(3);
  const focused = document.activeElement;
  return {steps, findings, ended: !touring(), back: Boolean(back), mode: mode(), focus: Boolean(focused && (focused === stage() || focused.matches(TOURS_BUTTON)))};
})()"""
ESC = """(async () => {@HELPERS@@KIT@
  if (!(await ready())) {
    return {error: "no harbour scene with the lens"};
  }
  const before = rect();
  if (!(await openTour("request-to-ship"))) {
    return {error: "the tour did not start by keyboard"};
  }
  const paused = () => Boolean(bar().querySelector('[aria-label="Play the tour"]'));
  const first = progress();
  bar().querySelector('[aria-label="Next step"]').focus();
  press(" ");
  await frames(3);
  const button = {paused: paused(), same: progress() === first};
  stage().focus();
  press(" ");
  await frames(3);
  const space = {button, stage: paused()};
  press("ArrowRight");
  await until(() => progress().startsWith("2/"), 4000);
  const target = targetOf();
  await until(() => arrived(target), 4000);
  await frames(3);
  const away = rect();
  press("Escape");
  const left = await until(() => !touring(), 4000);
  const back = await until(() => near(rect(), before), 4000);
  return {left: Boolean(left), moved: !near(away, before), back: Boolean(back), before, away, after: rect(), space};
})()"""
CALM = """(async () => {@HELPERS@@KIT@
  if (!(await ready())) {
    return {error: "no harbour scene with the lens"};
  }
  const before = rect();
  if (!(await openTour("who"))) {
    return {error: "the tour did not start by keyboard"};
  }
  await frames(6);
  const first = read();
  const aimed = rect();
  await frames(10);
  const still = near(rect(), aimed);
  const play = bar().querySelector('[aria-label="Play the tour"]');
  await dwell(HarbourTour.MS + 1500, "a calm tour must not step on by itself, not even once the time of a step is over");
  const later = read();
  press("ArrowRight");
  await frames(6);
  const second = read();
  press("Escape");
  await frames(6);
  return {calm: matchMedia("(prefers-reduced-motion: reduce)").matches, first, still, held: Boolean(play && play.disabled), later, second, ended: !touring(), back: near(rect(), before)};
})()"""
PRESENT = """(async () => {@HELPERS@@KIT@@DESIGN@
  if (!(await ready())) {
    return {error: "no harbour scene with the lens"};
  }
  const SCENE_CONTROLS = 'button, input:not([type="hidden"]), select, textarea, summary, [role="button"], [role="tab"]';
  const OWN = ".harbour-spot, .harbour-carrier, .harbour-mail, .harbour-tour, .harbour-legend, #toasts";
  const shown = () => all(SCENE_CONTROLS).filter((node) => seen(node) && !node.closest(OWN) && !node.closest("[data-vanishing]"));
  const controls = () => shown().map((node) => `${node.tagName.toLowerCase()} ${node.id || node.className} ${node.getAttribute("aria-label") || ""}`.trim()).sort();
  const tag = () => document.querySelector('#main .harbour-spot[data-tagged="true"] .harbour-tag');
  const size = () => (tag() ? parseFloat(getComputedStyle(tag()).fontSize) : 0);
  const legend = () => document.querySelector("#main .harbour-legend");
  const look = () => ({controls: controls(), layered: shown().filter((node) => node.closest("#main .harbour-layer")).length, size: size(), legend: seen(legend()),
    frame: ["head", "dock"].map((id) => seen(document.getElementById(id)))});
  const G = HarbourLegend;
  const wanted = [G.KINDS.crate[0], G.KINDS.boom[0], G.SHIP["ship-keel"][0], G.SHIFTS.working[0], G.CARRIERS.card.label];
  const before = look();
  const sound = () => document.querySelector("#main .harbour-sound");
  sound().focus();
  press("V", {shiftKey: true});
  await until(() => screen().dataset.present === "on", 4000);
  await frames(3);
  const box = stage().getBoundingClientRect();
  const on = {...look(), fills: [box.width / innerWidth, box.height / innerHeight], sections: all("#main .harbour-legend-title").map(text), titles: G.SECTIONS.map(([, title]) => title),
    labels: all("#main .harbour-legend dt").map(text), wanted, findings: designFindings().filter((finding) => finding.area === "view")};
  const toured = await openTour("who");
  const touringOn = toured ? {caption: text(bar().querySelector(".harbour-tour-caption")), bar: seen(bar()), findings: designFindings().filter((finding) => finding.area === "view")} : null;
  press("Escape");
  await until(() => !touring(), 4000);
  const still = screen().dataset.present;
  stage().focus();
  press("V", {shiftKey: true});
  await until(() => screen().dataset.present !== "on", 4000);
  await frames(3);
  const off = look();
  const returned = {shift: document.activeElement === sound()};
  sound().focus();
  press("V", {shiftKey: true});
  await until(() => screen().dataset.present === "on", 4000);
  press("Escape");
  await until(() => screen().dataset.present !== "on", 4000);
  returned.escape = document.activeElement === sound();
  return {before, on, toured, touringOn, still, off, returned};
})()"""

MENU = """(async () => {@HELPERS@@KIT@
  if (!(await ready())) {
    return {error: "no harbour scene with the lens"};
  }
  const menu = () => document.querySelector(".ctx-menu:not([hidden]):not([data-vanishing])");
  const pick = async () => {
    const item = await until(() => all('.ctx-menu:not([hidden]) [role="menuitemcheckbox"]').find((node) => text(node).includes("Presentation mode")), 4000);
    if (!item) {
      return false;
    }
    item.focus();
    press("Enter");
    return true;
  };
  const tours = document.querySelector(TOURS_BUTTON);
  const fold = tours.closest("details");
  if (fold) {
    fold.open = true;
    await frames(2);
  }
  tours.focus();
  tours.click();
  const opened = await pick();
  const on = await until(() => screen().dataset.present === "on" && "on", 4000);
  await frames(3);
  const shown = {menu: Boolean(menu()), focus: document.activeElement === stage()};
  stage().focus();
  press("t");
  const reopened = await pick();
  const off = await until(() => screen().dataset.present !== "on" && "off", 4000);
  await frames(3);
  const shut = tours.closest("details:not([open])");
  const back = document.activeElement === (shut ? shut.querySelector(":scope > summary") : tours);
  const active = document.activeElement;
  return {opened, on, shown, reopened, off, menu: Boolean(menu()), back,
    ...(back ? {} : {active: active ? `${active.tagName}.${active.className}` : null, shut: Boolean(shut), toursShown: tours.checkVisibility(), fold: fold ? fold.open : null})};
})()"""


def probe(template: str, **marks: object) -> str:
    """Args:
        template: a probe holding @HELPERS@, @KIT@ and @DESIGN@.
        marks: further marks by name, each replaced by its JSON, such as tour for @TOUR@.

    Returns:
        The probe the driver runs.
    """
    text = template.replace("@HELPERS@", base.HELPERS).replace("@KIT@", KIT).replace("@DESIGN@", design.DESIGN)
    for name, value in marks.items():
        text = text.replace(f"@{name.upper()}@", json.dumps(value))
    return text


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestHarbourTours(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.write_council({"watch.json": {"memory_stage": "stop"}})

    def step(self, name: str, script: str, **extra: object) -> dict:
        """Args:
            name: the step's slug in its URL and screenshot.
            script: the filled probe.
            extra: driver keys that replace the defaults of a 1366 x 768 step on #harbour.

        Returns:
            One step of the CDP driver.
        """
        return {"width": 1366, "height": 768, "url": f"{self.base}?317-tours-{name}#harbour", "probe": script, "shot": str(OUT / f"chromium-{name}.png"), **extra}

    def results(self, name: str, steps: list[dict]) -> list[dict]:
        data = self.drive(steps, None, init=INIT.replace("@LENS@", json.dumps(LENS)).replace("@REPO@", json.dumps(REPO)))
        (OUT / f"chromium-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for result in data["results"]:
            self.assertIsInstance(result, dict, data["results"])
            self.assertNotIn("error", result, result)
        return data["results"]

    def test_chromium_runs_each_tour_end_to_end_by_keyboard_with_its_own_caption_per_step(self):
        steps = [*(self.step(tour, probe(TOUR, tour=tour)) for tour in TOURS), self.step("narrow", probe(TOUR, tour=TOURS[0]), width=design.WIDTHS[0][0], height=design.WIDTHS[0][1])]
        found = self.results("tours", steps)
        for tour, run in zip([*TOURS, TOURS[0]], found, strict=True):
            with self.subTest(tour=tour):
                walked = run["steps"]
                count = walked[0]["count"]
                self.assertGreater(count, 1)
                self.assertEqual([step["tour"] for step in walked], [tour] * count)
                self.assertEqual([(step["at"], step["count"]) for step in walked], [(at, count) for at in range(count)])
                captions = [step["caption"] for step in walked]
                self.assertTrue(all(captions), captions)
                self.assertEqual(len(set(captions)), count, captions)
                self.assertEqual({(step["role"], step["live"]) for step in walked}, {("status", "polite")})
                for step in walked:
                    self.assertTrue(step["arrived"], step)
                    if not step["target"]:
                        self.assertEqual((step["level"], step["notes"]), ("Z0", False), step)
                    if (step["target"] or "").startswith("station:"):
                        self.assertEqual(step["level"], "Z1", step)
                        self.assertTrue(step["note"] and step["note"]["shown"] and step["note"]["text"], step)
                self.assertEqual(run["findings"], [], run["findings"])
                self.assertTrue(run["ended"], run)
                self.assertTrue(run["back"], run)
                self.assertTrue(run["focus"], run)
                if tour == "today":
                    self.assertEqual([step["mode"] for step in walked], ["replay"] * (count - 1) + ["live"])
                    self.assertLessEqual({f"repo:{REPO}", "queue:railway"}, {step["target"] for step in walked})
                    self.assertEqual(run["mode"], "live")

    def test_chromium_esc_leaves_a_tour_and_flies_the_camera_back(self):
        (found,) = self.results("esc", [self.step("esc", probe(ESC))])
        self.assertTrue(found["left"], found)
        self.assertTrue(found["moved"], found)
        self.assertTrue(found["back"], found)
        self.assertEqual(found["space"], {"button": {"paused": False, "same": True}, "stage": True})

    def test_chromium_under_reduced_motion_a_tour_jumps_and_waits_for_a_key(self):
        (found,) = self.results("calm", [self.step("calm", probe(CALM), media=[{"name": "prefers-reduced-motion", "value": "reduce"}])])
        self.assertTrue(found["calm"], found)
        self.assertTrue(found["first"]["arrived"], found["first"])
        self.assertTrue(found["still"], found)
        self.assertTrue(found["held"], found)
        self.assertEqual(found["later"]["at"], 0, found["later"])
        self.assertEqual(found["second"]["at"], 1, found["second"])
        self.assertTrue(found["second"]["arrived"], found["second"])
        self.assertTrue(found["ended"], found)
        self.assertTrue(found["back"], found)

    def test_chromium_presentation_mode_hides_every_control_enlarges_the_labels_shows_the_legend_and_the_same_key_restores_all(self):
        for found in self.results("present", [self.step(f"present-{width}", probe(PRESENT), width=width, height=height) for width, height in design.WIDTHS]):
            before, on, off = found["before"], found["on"], found["off"]
            self.assertTrue(before["controls"], before)
            self.assertGreater(before["layered"], 0, before)
            self.assertEqual(before["frame"], [True, True])
            self.assertFalse(before["legend"])
            self.assertEqual((on["controls"], on["layered"]), ([], 0), on["controls"])
            self.assertEqual(on["frame"], [False, False])
            self.assertTrue(on["legend"])
            self.assertGreater(on["size"], before["size"])
            self.assertTrue(all(share >= 0.99 for share in on["fills"]), on["fills"])
            self.assertEqual(on["sections"], on["titles"])
            self.assertLessEqual(set(on["wanted"]), set(on["labels"]))
            self.assertEqual(on["findings"], [], on["findings"])
            self.assertTrue(found["toured"], found)
            self.assertTrue(found["touringOn"]["bar"] and found["touringOn"]["caption"], found["touringOn"])
            self.assertEqual(found["touringOn"]["findings"], [], found["touringOn"])
            self.assertEqual(found["still"], "on")
            self.assertEqual(off["controls"], before["controls"])
            self.assertEqual(off["frame"], [True, True])
            self.assertFalse(off["legend"])
            self.assertEqual(off["size"], before["size"])
            self.assertEqual(found["returned"], {"shift": True, "escape": True})

    def test_chromium_presentation_mode_from_the_tours_menu_closes_the_menu_both_ways_and_returns_the_focus(self):
        (found,) = self.results("present-menu", [self.step("present-menu", probe(MENU))])
        self.assertEqual(found, {"opened": True, "on": "on", "shown": {"menu": False, "focus": True}, "reopened": True, "off": "off", "menu": False, "back": True})


if __name__ == "__main__":
    unittest.main()
