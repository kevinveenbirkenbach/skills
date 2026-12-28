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

import hub_e2e_kit as base
from kvb_orchestrator.galaxy import citadel
from test_hub_galaxy_citadel_view import ENGINE, NOW
from test_hub_galaxy_view import FEED

OUT = Path(os.environ.get("E2E_OUT") or Path(tempfile.gettempdir()) / "hub-396-citadel-shots")
ROOM = {"citadel": citadel.CITADEL, "engine": ENGINE, "archive": 120, "inbox": {"issues": 2, "requests": 1}, "read_at": NOW}
WINDOW_S = 60
CYCLE_S = 15
INIT = """() => {
  window.localStorage.clear();
  window.localStorage.setItem("kvb-orchestrator.galaxy-quality", JSON.stringify("low"));
  const feed = @FEED@;
  const room = @ROOM@;
  window.galaxyRequests = [];
  const pass = window.fetch.bind(window);
  const answer = (body, status) => new Response(JSON.stringify(body), {status, headers: {"Content-Type": "application/json"}});
  window.fetch = async (input, init) => {
    const url = String(typeof input === "string" ? input : input.url);
    if (!url.startsWith("/api/galaxy")) {
      return pass(input, init);
    }
    window.galaxyRequests.push(url);
    if (url === "/api/galaxy") {
      return answer(feed, 200);
    }
    return url === @ROUTE@ ? answer(room, 200) : answer({error: "not served"}, 404);
  };
}"""
WALK = """
  const screen = () => document.querySelector("#main .harbour-galaxy");
  const stage = () => document.querySelector("#main .galaxy-stage");
  const spot = (id) => document.querySelector(`#main .galaxy-spot[data-id="${CSS.escape(id)}"]`);
  const double = (node, shift) => node.dispatchEvent(new MouseEvent("dblclick", {bubbles: true, cancelable: true, shiftKey: shift}));
  const centre = (node) => {
    const box = node.getBoundingClientRect();
    const frame = stage().getBoundingClientRect();
    return [box.left + box.width / 2 - frame.left, box.top + box.height / 2 - frame.top];
  };
  const open = async () => {
    await screenShown(8000);
    const ready = await until(() => screen() && screen().dataset.ready !== "false" && screen().dataset.ready, 20000);
    return ready === "true" && (await until(() => spot("citadel"), 15000)) ? "" : `galaxy not ready: ${ready}`;
  };
  const land = async () => {
    const missed = await open();
    if (missed) {
      return missed;
    }
    double(spot("citadel"), false);
    const landed = await until(() => screen().dataset.level === "z2" && screen().dataset.planet === "citadel" && spot("match-office"), 10000);
    return landed ? "" : `not on the citadel: ${screen().dataset.level}`;
  };"""
FIRST = """(async () => {@HELPERS@@WALK@
  const missed = await open();
  if (missed) {
    return {error: missed};
  }
  await rest();
  const frame = stage().getBoundingClientRect();
  return {level: screen().dataset.level, middle: centre(spot("citadel")), size: [frame.width, frame.height], kept: Object.keys(window.localStorage)};
})()"""
ISLAND = """(async () => {@HELPERS@@WALK@
  const missed = await land();
  if (missed) {
    return {error: missed};
  }
  await until(() => window.galaxyRequests.includes(@ROUTE@), 8000);
  await rest();
  return {
    spots: all('#main .galaxy-spot[data-kind="building"]').map((node) => ({id: node.dataset.id, name: node.getAttribute("aria-label"), button: node.tagName === "BUTTON" && !node.disabled})),
    labels: HarbourGalaxyCitadel.BUILDINGS.map((spec) => [spec.id, spec.label]),
  };
})()"""
OPENS = """(async () => {@HELPERS@@WALK@
  const opened = [];
  for (const spec of HarbourGalaxyCitadel.BUILDINGS) {
    if (opened.length && screen()) {
      location.hash = "#radio";
      await until(() => !screen(), 8000);
    }
    location.hash = "#harbour/galaxy";
    const missed = await land();
    if (missed) {
      return {error: `${spec.id}: ${missed}`, opened};
    }
    spot(spec.id).click();
    const page = HarbourGalaxyCitadel.opens(spec.id);
    const moved = page ? await until(() => location.hash !== "#harbour/galaxy" && !screen() && location.hash, 8000)
      : await until(() => screen().dataset.level === "z3" && screen().dataset.building, 8000);
    opened.push({id: spec.id, page, moved});
  }
  return {opened, panes: Nav.PANES};
})()"""
INTERIOR = """(async () => {@HELPERS@@WALK@
  const missed = await land();
  if (missed) {
    return {error: missed};
  }
  double(spot("archive"), false);
  const inside = await until(() => screen().dataset.level === "z3" && screen().dataset.building, 8000);
  await need("the things of the archive", () => all('#main .galaxy-spot[data-kind="object"]').length);
  await rest();
  const objects = all('#main .galaxy-spot[data-kind="object"]').map((node) => node.getAttribute("aria-label"));
  double(stage(), true);
  const outside = await until(() => screen().dataset.level === "z2" && screen().dataset.building === "" && "z2", 8000);
  await need("the spot of the archive on the island", () => spot("archive") && !spot("archive").hidden);
  await rest();
  const frame = stage().getBoundingClientRect();
  const archive = spot("archive");
  return {inside, objects, outside, planet: screen().dataset.planet, door: archive && !archive.hidden ? centre(archive) : null, size: [frame.width, frame.height]};
})()"""
ENGINE_ROOM = """(async () => {@HELPERS@@WALK@
  const missed = await land();
  if (missed) {
    return {error: missed};
  }
  spot("engine-room").click();
  const inside = await until(() => screen().dataset.level === "z3" && screen().dataset.building, 8000);
  const from = performance.now();
  const before = window.galaxyRequests.length;
  await dwell(@WINDOW_MS@, "the read cycle has to run for a whole minute");
  const machine = performance.getEntriesByType("resource").filter((entry) => entry.startTime >= from && /[/]api[/](machine|resources|containers)/.test(entry.name)).map((entry) => entry.name);
  return {inside, asked: window.galaxyRequests.slice(before), machine, furnaces: all('#main .galaxy-spot[data-kind="object"]').filter((node) => node.dataset.id.includes(":furnace-")).length};
})()"""


def init() -> str:
    return INIT.replace("@FEED@", json.dumps(FEED)).replace("@ROOM@", json.dumps(ROOM)).replace("@ROUTE@", json.dumps(citadel.ROUTE))


def probe(template: str) -> str:
    return (template.replace("@HELPERS@", base.HELPERS).replace("@WALK@", WALK).replace("@ROUTE@", json.dumps(citadel.ROUTE))
            .replace("@WINDOW_MS@", str(WINDOW_S * 1000)))


@unittest.skipUnless(shutil.which("chromium") or "CHROMIUM" in os.environ, "no Chromium")
class TestHarbourCitadel(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)

    def walk(self, name: str, template: str) -> dict:
        """Args:
            name: the slug of the step's screenshot and answer file.
            template: the probe, with @HELPERS@ and @WALK@ in it.

        Returns:
            The probe's answer, after asserting the page raised no error.
        """
        step = {"width": 1366, "height": 768, "url": f"{self.base}?396-{name}#harbour/galaxy", "probe": probe(template), "shot": str(OUT / f"chromium-citadel-{name}.png")}
        data = self.drive([step], None, init=init())
        (OUT / f"chromium-citadel-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        return found

    def test_the_first_visit_opens_with_the_citadel_in_the_centre_of_the_stage(self):
        found = self.walk("first", FIRST)
        self.assertEqual(found["level"], "z0", found)
        self.assertLess(abs(found["middle"][0] - found["size"][0] / 2), 2, found)
        self.assertLess(abs(found["middle"][1] - found["size"][1] / 2), 2, found)

    def test_the_thirteen_buildings_each_have_one_focusable_spot_named_with_its_live_reading(self):
        found = self.walk("island", ISLAND)
        labels = dict(found["labels"])
        self.assertEqual(len(labels), 13, found)
        self.assertEqual(sorted(one["id"] for one in found["spots"]), sorted(labels), found)
        for one in found["spots"]:
            with self.subTest(building=one["id"]):
                self.assertTrue(one["button"], one)
                label, reading = one["name"].split(" · ", 1)
                self.assertEqual(label, labels[one["id"]], one)
                self.assertTrue(reading.strip(), one)

    def test_each_spot_opens_the_hub_page_of_its_opens_column_and_the_engine_room_entrance_leads_down(self):
        found = self.walk("opens", OPENS)
        self.assertEqual(len(found["opened"]), 13, found)
        for one in found["opened"]:
            with self.subTest(building=one["id"]):
                if one["page"] is None:
                    self.assertEqual(one["moved"], "engine-room", one)
                    continue
                screen, view = one["page"]
                tab, leaf = found["panes"][screen] if view is None and screen in found["panes"] else (screen, view)
                self.assertTrue(one["moved"].startswith(f"#{tab}"), one)
                self.assertTrue(leaf is None or leaf in one["moved"], one)

    def test_entering_a_building_sets_z3_and_its_name_and_leaving_stands_at_its_door(self):
        found = self.walk("interior", INTERIOR)
        self.assertEqual(found["inside"], "archive", found)
        self.assertTrue(found["objects"], found)
        self.assertEqual((found["outside"], found["planet"]), ("z2", "citadel"), found)
        self.assertIsNotNone(found["door"], found)
        self.assertLess(abs(found["door"][0] - found["size"][0] / 2), found["size"][0] * 0.05, found)

    def test_the_engine_room_adds_no_request_beyond_the_read_cycle_for_a_minute(self):
        found = self.walk("engine", ENGINE_ROOM)
        self.assertEqual(found["inside"], "engine-room", found)
        self.assertEqual(found["furnaces"], len(ENGINE["furnaces"]), found)
        self.assertLessEqual(set(found["asked"]), {"/api/galaxy", citadel.ROUTE}, found)
        self.assertLessEqual(len(found["asked"]), 2 * (WINDOW_S // CYCLE_S + 1), found)
        self.assertEqual(found["machine"], [], found)


if __name__ == "__main__":
    unittest.main()
