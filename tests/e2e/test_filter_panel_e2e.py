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
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-156-filter-panel-shots")))
WIDTHS = ((1920, 1080), (1366, 768), (390, 844))
VIEWS = ("tasks/match", "tasks/list", "tasks/board", "tasks/gantt", "home", "tasks/queue", "stream")
PAGES = {"tasks/match": "Match", "tasks/list": "List", "tasks/board": "Board", "tasks/gantt": "Gantt", "home": "Home", "tasks/queue": "Queue", "stream": "Stream"}
PROBE = """(async () => {@HELPERS@
  const panelOf = () => document.querySelector("#dock-filter details#task-filter");
  const open = async (hash) => {
    location.hash = hash;
    const panel = await until(() => {
      const found = panelOf();
      return found && found.getBoundingClientRect().width > 0 ? found : null;
    }, 8000);
    if (!panel) {
      return null;
    }
    if (!panel.open) {
      panel.querySelector("summary").click();
    }
    await until(() => panel.querySelector(".funnel-cat"), 4000);
    return panel;
  };
  const rect = (node) => {
    const box = node.getBoundingClientRect();
    return [Math.round(box.left), Math.round(box.top), Math.round(box.width), Math.round(box.height)];
  };
  const pick = async (panel, id) => {
    panel.querySelector(`.funnel-cat[data-cat="${id}"]`).click();
    return until(() => panel.querySelector(`.funnel-pane[data-cat="${id}"]`), 4000);
  };
  const found = {};
  let agent = "";
  for (const view of @VIEWS@) {
    const panel = await open(`#${view}`);
    if (!panel) {
      return {error: `no filter panel in ${view}`};
    }
    await screenShown(8000);
    const box = panel.querySelector(".funnel-panes");
    const bar = panel.closest("#dock-filter");
    const before = rect(box);
    const swatch = document.createElement("span");
    swatch.style.setProperty("color", "var(--warn)");
    document.body.append(swatch);
    const orange = [getComputedStyle(panel.querySelector(":scope > summary")).color, getComputedStyle(panel.querySelector(":scope > summary .funnel-count")).backgroundColor, getComputedStyle(swatch).color];
    swatch.remove();
    await pick(panel, "agent");
    const after = rect(box);
    if (!agent) {
      const first = [...panel.querySelectorAll('.funnel-pane input[data-pick^="agent:"]')].find((input) => !/^agent:(\\*|me)$/.test(input.dataset.pick));
      agent = first ? first.dataset.pick : "";
      if (first && !first.checked) {
        first.click();
        await sleep(400);
      }
      await pick(panel, "agent");
    }
    const ticked = [...panel.querySelectorAll('.funnel-pane input[data-pick^="agent:"]')].filter((input) => input.checked).map((input) => input.dataset.pick);
    const catsOf = (group) => [...panel.querySelectorAll(`.funnel-cat-group[data-group="${group}"] .funnel-cat`)].map((tab) => tab.dataset.cat);
    const cats = {everywhere: catsOf("everywhere"), page: catsOf("page"), titles: [...panel.querySelectorAll(".funnel-cat-group")].map((group) => group.getAttribute("aria-label"))};
    if (cats.page.includes("view")) {
      await pick(panel, "view");
    }
    found[view] = {before, after, orange, cats, ticked, inBar: Boolean(bar), badge: text(panel.querySelector(":scope > summary .funnel-count")), funnels: all("details.funnel").length, glyphs: all('svg use[href="#bi-funnel"]').filter((use) => !use.closest("#dock-filter")).length, top: Boolean(document.getElementById("funnel-top")),
      inside: before[0] >= 0 && before[1] >= 0 && before[0] + before[2] <= innerWidth + 1 && before[1] + before[3] <= innerHeight + 1,
      sheet: before[2] >= innerWidth - 1 && before[3] >= innerHeight - 1, flyouts: document.querySelectorAll("details.task-sub").length,
      motion: getComputedStyle(box).transitionDuration.split(",").every((part) => parseFloat(part) === 0) && getComputedStyle(box).animationName === "none"};
    panel.open = false;
  }
  return {agent, found, stored: await (await fetch("/api/view")).json().then((view) => view.filter.query)};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestFilterPanel(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        self.claim("s1", "Skills session")
        self.claim("s4", "Stage session")

    def test_chromium_shows_one_panel_per_view_and_shares_the_agent_filter_at_1920_1366_and_390(self):
        OUT.mkdir(parents=True, exist_ok=True)
        local = f"http://localhost:{self.port}/"
        probe = PROBE.replace("@HELPERS@", base.HELPERS).replace("@VIEWS@", json.dumps(VIEWS))
        for width, height in WIDTHS:
            with self.subTest(width=width):
                steps = [{"width": width, "height": height, "url": f"{local}?{width}#tasks/match", "wait": 1500, "probe": probe, "shot": str(OUT / f"chromium-{width}-filter-panel.png")}]
                data = self.drive(steps, self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
                (OUT / f"chromium-{width}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
                self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
                result = data["results"][0]
                self.assertNotIn("error", result, result)
                self.assertTrue(result["agent"], result)
                self.assertTrue(result["stored"].startswith("agent:"), result)
                for view in VIEWS:
                    found = result["found"][view]
                    self.assertEqual(found["cats"]["everywhere"][:7], ["status", "waits", "from", "agent", "expired", "kind", "repo"], (view, found))
                    self.assertEqual(found["cats"]["everywhere"][-1], "bookmarks", (view, found))
                    self.assertEqual(found["cats"]["titles"], ["Everywhere", f"This page: {PAGES[view]}"] if found["cats"]["page"] else ["Everywhere"], (view, found))
                    self.assertEqual(found["orange"][:2], [found["orange"][2]] * 2, (view, found))
                    self.assertEqual(found["before"], found["after"], (view, found))
                    self.assertEqual(found["ticked"], [result["agent"]], (view, found))
                    self.assertEqual((found["inBar"], found["badge"], found["funnels"], found["glyphs"], found["top"]), (True, "1", 1, 0, False), (view, found))
                    self.assertEqual(found["flyouts"], 0, (view, found))
                    self.assertTrue(found["motion"], (view, found))
                    self.assertTrue(found["inside"], (view, found))
                    self.assertEqual(found["sheet"], width == 390, (view, found))


if __name__ == "__main__":
    unittest.main()
