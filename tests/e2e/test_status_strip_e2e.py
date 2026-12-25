from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-220-shots")))
WIDTHS = ((1920, 1080), (1366, 768), (390, 844))
GIB = 1 << 30
STRIP = """(async () => {@HELPERS@
  const seen = (node) => Boolean(node) && node.getClientRects().length > 0;
  const field = (id) => document.querySelector(`#rates summary.strip-field[data-metric="${id}"]`);
  const loaded = () => field("cpu") && !all("#rates .rate-value").some((node) => text(node) === "…");
  if (!(await until(loaded, 15000))) {
    return {error: text(document.getElementById("strip"))};
  }
  const narrow = innerWidth <= 640;
  const inside = (rect) => rect.width > 0 && rect.left >= -0.5 && rect.top >= -0.5 && rect.right <= innerWidth + 0.5 && rect.bottom <= innerHeight + 0.5;
  const result = {
    fields: all("#strip-fields > .strip-field").map((node) => node.id), metrics: all("#rates summary.strip-field").map((node) => node.dataset.metric),
    live: text(document.getElementById("updated")), date: text(document.querySelector("#strip-date .strip-value")), sun: text(document.getElementById("sky-note")),
    icons: all("#rates summary.strip-field").every((node) => node.querySelector("svg.bi") && text(node.querySelector(".rate-value"))),
    shown: seen(document.getElementById("strip-fields")), dot: seen(document.getElementById("strip-dot")),
  };
  if (narrow) {
    document.getElementById("strip-dot").click();
    await until(() => document.querySelector("#sheet:not([hidden]) .strip-sheet #rates"), 4000);
  }
  field("cpu").click();
  const box = await until(() => {
    const found = narrow ? document.querySelector("#sheet:not([hidden]) > .sheet-box.strip-pop-sheet") : document.querySelector('#rates details.strip-pop[data-metric="cpu"][open] > .strip-pop-box');
    return found && found.querySelector(".strip-sentence") ? found : null;
  }, 4000);
  if (!box) {
    return {...result, error: "no popover"};
  }
  await until(() => !text(box.querySelector(".strip-sentence")).includes("loading"), 8000);
  await sleep(400);
  const rect = box.getBoundingClientRect();
  const anchor = field("cpu").getBoundingClientRect();
  result.pop = {
    inside: inside(rect), sheet: narrow ? Math.round(innerHeight - rect.bottom) : null, above: narrow ? null : rect.bottom <= anchor.top + 0.5,
    points: Number(box.querySelector("svg.strip-spark").dataset.points), sentence: text(box.querySelector(".strip-sentence")),
    details: Boolean(box.querySelector("button.strip-details")),
  };
  box.querySelector("button.strip-details").click();
  const card = await until(() => document.querySelector('#main .res-metric:not([hidden])[data-metric="cpu"]'), 8000);
  const chart = await until(() => card && card.querySelector('svg.res-chart[data-metric="cpu"] path.res-line'), 8000);
  await sleep(900);
  const top = card ? card.getBoundingClientRect() : null;
  result.details = {
    hash: location.hash, card: Boolean(card), chart: Boolean(chart), visible: Boolean(top) && top.top < innerHeight && top.bottom > 0,
    stats: card ? all("[data-stat]", card).map((node) => node.dataset.stat) : [], peak: card ? text(card.querySelector('[data-stat="peak"] dd')) : null,
    sheet: !document.getElementById("sheet").hidden,
  };
  result.wide = document.documentElement.scrollWidth > innerWidth + 1;
  result.violations = window.e2eViolations || null;
  return result;
})()"""
DOCK = """
  const dockState = () => {
    const bar = document.querySelector("#page-tools > .box-head");
    const tools = bar ? [...bar.children].filter((node) => node.getClientRects().length && getComputedStyle(node).flexBasis !== "100%").map((node) => node.getBoundingClientRect()).filter((box) => box.height > 1) : [];
    const bottom = Math.min(...tools.map((box) => box.bottom));
    const fields = document.getElementById("strip-fields");
    const boxes = [...fields.querySelectorAll(":scope > .strip-field, :scope > .rates > *")].filter((node) => node.getClientRects().length).map((node) => node.getBoundingClientRect()).filter((box) => box.width > 1);
    return {
      wraps: tools.some((box) => box.top >= bottom - 1),
      overlaps: boxes.filter((one, at) => boxes.slice(at + 1).some((other) => one.left < other.right - 1 && other.left < one.right - 1)).length,
      spill: fields.clientWidth > 1 && fields.scrollWidth > fields.clientWidth + 1,
      squeezed: innerWidth > 640 && Boolean(bar) && bar.scrollWidth > bar.clientWidth + 1,
    };
  };
  const bare = () => {
    const strip = document.getElementById("strip");
    const crowded = strip.hasAttribute("data-crowded");
    strip.removeAttribute("data-crowded");
    const state = dockState();
    if (crowded) {
      strip.setAttribute("data-crowded", "");
    }
    return state;
  };
  const settled = () => until(() => !all("#rates .rate-value").some((node) => text(node) === "…"), 15000);
"""
SWEEP = """(async () => {@HELPERS@@DOCK@
  await screenShown(8000);
  await settled();
  await sleep(900);
  const strip = document.getElementById("strip");
  const live = document.getElementById("updated");
  const look = getComputedStyle(live);
  return {...dockState(), crowded: strip.hasAttribute("data-crowded"), dot: document.getElementById("strip-dot").getClientRects().length > 0, bare: bare(),
    tools: all("#page-tools details.tool-more:not([hidden]) > .menu-box > *").length, metrics: all("#rates > .strip-pop[data-fold]").length, wide: document.documentElement.scrollWidth > innerWidth + 1,
    live: {text: text(live), polite: live.getAttribute("aria-live"), rendered: look.display !== "none" && look.visibility === "visible" && live.checkVisibility()},
    shown: all("#strip-fields > :not(#updated)").filter((node) => node.getClientRects().length).length,
    focusable: all("#strip-fields :is(button, summary, a, input)").filter((node) => node.getClientRects().length).length};
})()"""
SWEEP_WIDTHS = (640, 660, 700, 900, 1366, 1920)
SWEEP_ROUTES = ("#agents/3d", "#tasks/list", "#stream/all", "#tasks/match")
LONGEST_SUN = "☾ Astronomical twilight · Moon 100 % waning · facing NW"
SUN_ROUTES = ("#agents/3d", "#resources", "#stream")
YIELDS = """(async () => {@HELPERS@@DOCK@
  await screenShown(8000);
  const head = await until(() => document.querySelector("#page-tools > .box-head"), 8000);
  await settled();
  const note = document.getElementById("sky-note");
  note.replaceChildren(document.createTextNode("@SUN@"));
  Object.defineProperty(note, "textContent", {configurable: true, get: () => "@SUN@", set: () => null});
  window.dispatchEvent(new Event("resize"));
  const state = () => {
    const mic = head.querySelector(".mic-line");
    const boxes = all(":scope > *, :scope > .toolbar > *", head).map((node) => node.getBoundingClientRect()).filter((box) => box.height > 1);
    return {
      folded: all("details.tool-more:not([hidden]) > .menu-box > *", head).length, below: boxes.filter((box) => box.top >= Math.min(...boxes.map((other) => other.bottom)) - 1).length,
      over: mic ? Math.max(0, Math.round(mic.lastElementChild.getBoundingClientRect().right - mic.getBoundingClientRect().right)) : 0,
    };
  };
  await until(() => Object.values(state()).every((value) => value === 0), 8000);
  return {...state(), sun: note.scrollWidth > note.clientWidth, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()""".replace("@SUN@", LONGEST_SUN)


def dock_probe(source: str) -> str:
    return source.replace("@HELPERS@", base.HELPERS).replace("@DOCK@", DOCK)


def sample(t: int, cpu: float) -> dict:
    gpus = [{"name": "0000:01:00.0", "util": 30.0, "vram_used": 2 * GIB, "vram_total": 8 * GIB}]
    return {"t": t, "disks": [{"mount": "/", "used": 400 << 30, "total": 1000 << 30}], "cpu": cpu, "ram": 40.0, "swap": 5.0, "load": 1.0, "gpus": gpus, "queue": {"waiting": 0, "active": 0}}


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestStatusStrip(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = int(time.time())
        folder = self.kept / "resources"
        folder.mkdir()
        rows = [sample(now - 140 * 60 + step * 60, 40.0 if step < 50 else 95.0) for step in range(140)]
        (folder / "samples.jsonl").write_text(self.jsonl(rows), encoding="utf-8")
        self.page_url = f"http://localhost:{self.port}/"

    def test_chromium_shows_separate_fields_a_popover_inside_the_window_and_details_on_the_metric_chart(self):
        steps = [{"width": width, "height": height, "url": f"{self.page_url}?{width}-strip#home", "wait": 1500,
                  "probe": STRIP.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / f"chromium-{width}-strip.png")} for width, height in WIDTHS]
        data = self.drive(steps, None)
        (OUT / "chromium-status-strip.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (width, _), found in zip(WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["fields"], ["updated", "strip-date", "sky-note"], found)
                self.assertEqual(found["metrics"], ["tasks", "tokens", "cpu"], found)
                self.assertEqual(found["live"], "Live")
                self.assertRegex(found["date"], r"\d{2}:\d{2}")
                self.assertRegex(found["sun"], r"^[☀☾] ")
                self.assertTrue(found["icons"], found)
                self.assertEqual((found["shown"], found["dot"]), (width > 640, width <= 640), found)
                self.assertTrue(found["pop"]["inside"], found["pop"])
                if width > 640:
                    self.assertTrue(found["pop"]["above"], found["pop"])
                else:
                    self.assertEqual(found["pop"]["sheet"], 0, found["pop"])
                self.assertGreater(found["pop"]["points"], 100, found["pop"])
                self.assertEqual(found["pop"]["sentence"], "CPU 95 %, high for 1 h", found["pop"])
                self.assertTrue(found["pop"]["details"], found["pop"])
                self.assertEqual(found["details"], {"hash": "#resources/overview", "card": True, "chart": True, "visible": True, "stats": ["window", "average", "peak"], "peak": "95 %", "sheet": False}, found["details"])
                self.assertFalse(found["wide"], found)

    def test_chromium_from_640_to_1920_the_tools_keep_one_row_no_strip_field_overlaps_and_a_strip_crowds_only_where_it_must_with_the_live_field_announced(self):
        steps = [{"width": width, "height": 900, "url": f"{self.page_url}?dock-{width}{route}", "wait": 1500, "probe": dock_probe(SWEEP), "shot": str(OUT / f"chromium-{width}-dock-{route[1:].replace('/', '-')}.png")}
                 for width in SWEEP_WIDTHS for route in SWEEP_ROUTES]
        data = self.drive(steps, None)
        (OUT / "chromium-dock-sweep.json").write_text(json.dumps([[step["url"], found] for step, found in zip(steps, data["results"], strict=True)], indent=1), encoding="utf-8")
        for step, found in zip(steps, data["results"], strict=True):
            with self.subTest(view=step["url"]):
                self.assertNotIn("error", found, found)
                self.assertEqual((found["wraps"], found["overlaps"], found["spill"], found["squeezed"], found["wide"]), (False, 0, False, False, False), found)
                self.assertEqual(found["crowded"], any(found["bare"].values()), found)
                if found["crowded"]:
                    self.assertEqual((found["dot"], found["live"], found["shown"], found["focusable"]), (True, {"text": "Live", "polite": "polite", "rendered": True}, 0, 0), found)
        self.assertTrue(any(found["crowded"] for found in data["results"]), data["results"])

    def check_sun(self, browser: str, *driver: str) -> None:
        steps = [{"width": 1366, "height": 768, "url": f"{self.page_url}?sun{route}", "wait": 1500, "probe": dock_probe(YIELDS), "shot": str(OUT / f"{browser}-1366-sun-{route[1:].replace('/', '-')}.png")} for route in SUN_ROUTES]
        for route, found in zip(SUN_ROUTES, self.drive(steps, None, *driver)["results"], strict=True):
            with self.subTest(browser=browser, route=route):
                self.assertEqual(found, {"folded": 0, "below": 0, "over": 0, "sun": True, "wide": False}, found)

    def test_chromium_the_longest_sun_line_gives_up_its_room_before_a_tool_folds_wraps_or_leaves_its_frame(self):
        self.check_sun("chromium")

    def test_firefox_the_longest_sun_line_gives_up_its_room_before_a_tool_folds_wraps_or_leaves_its_frame(self):
        self.check_sun("firefox", "bidi.mjs", "firefox")


if __name__ == "__main__":
    unittest.main()
