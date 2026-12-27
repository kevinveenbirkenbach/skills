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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-199-shots")))
PROBE = """(async () => {@HELPERS@
  location.hash = "@SCREEN@";
  await screenShown(8000);
  await sleep(400);
  const dock = document.getElementById("dock").getBoundingClientRect();
  const top = document.querySelector("header.top");
  const controls = ["page-tools", "strip", "rates", "updated", "strip-date", "sky-note"];
  const actions = ["grant-bar", "bubbles-toggle", "master-open", "palette-open", "settings-open", "page-hidden"];
  const look = getComputedStyle(document.getElementById("main"));
  return {
    docked: controls.filter((id) => document.getElementById(id).closest("#dock")).length === controls.length,
    actions: actions.filter((id) => document.getElementById(id).closest("header.top")).length === actions.length,
    bottom: Math.abs(dock.bottom - innerHeight) <= 1,
    head: [...top.children].map((node) => node.className || node.tagName.toLowerCase()),
    rows: document.querySelectorAll("#head > header, #head > .navbar").length,
    box: [look.backgroundColor, look.borderLeftWidth, look.boxShadow],
    spill: document.getElementById("dock").scrollWidth > document.getElementById("dock").clientWidth + 1,
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""
SCREENS = ("home", "stream", "tasks", "rules", "resources")
BAR_IN_MAIN = '#main [role="toolbar"][aria-label="Tasks"]'
BAR_IN_DOCK = '#page-tools [role="toolbar"][aria-label="Tasks"]'
FOLD = """(async () => {@HELPERS@
  await screenShown(8000);
  const bar = await until(() => document.querySelector('@BAR@'), 8000);
  if (!bar) {
    return {error: text(document.getElementById("main"))};
  }
  await sleep(600);
  const more = bar.querySelector(":scope > details.tool-more");
  const folded = more ? [...more.querySelector(":scope > .menu-box").children] : [];
  const summary = more ? more.querySelector(":scope > summary") : null;
  const shown = Boolean(more) && more.checkVisibility();
  const result = {
    rows: toolbarRows(), folded: folded.length, shown, count: shown ? text(summary) : null,
    tip: shown ? [Boolean(summary.getAttribute("data-tip")), Boolean(summary.getAttribute("aria-label")), summary.hasAttribute("title")] : null,
    wide: document.documentElement.scrollWidth > innerWidth + 1, reached: [],
  };
  if (shown) {
    summary.click();
    await sleep(250);
    result.reached = folded.map((node) => {
      const box = node.getBoundingClientRect();
      return node.checkVisibility() && box.width > 0 && box.left >= -1 && box.right <= innerWidth + 1 && box.top >= -1 && box.bottom <= innerHeight + 1;
    });
    more.open = false;
    await sleep(150);
  }
  return result;
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestBottomDock(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.claim("s1", "Skills")
        self.snapshot()
        self.page_url = f"http://localhost:{self.port}/"

    def test_chromium_docks_every_control_at_the_bottom_and_keeps_one_top_row_without_a_main_box(self):
        steps = [{"width": width, "height": height, "url": f"{self.page_url}?{width}-{screen}#{screen}", "wait": 1200,
                  "probe": PROBE.replace("@HELPERS@", base.HELPERS).replace("@SCREEN@", screen), "shot": str(OUT / f"chromium-{width}-{screen}.png")}
                 for width, height in ((1280, 800), (1920, 1080)) for screen in SCREENS]
        data = self.drive(steps, None)
        (OUT / "chromium-bottom-dock.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        for result in data["results"]:
            with self.subTest(result=result):
                self.assertNotIn("error", result, result)
                self.assertEqual((result["docked"], result["actions"], result["bottom"], result["rows"]), (True, True, True, 1))
                self.assertEqual(result["head"], ["tabs", "tools", "operator-avatar"])
                self.assertEqual(result["box"], ["rgba(0, 0, 0, 0)", "0px", "none"])
                self.assertEqual((result["spill"], result["wide"]), (False, False))

    def test_chromium_folds_the_tools_without_room_into_a_more_menu_that_reaches_each_and_unfolds_them_on_resize(self):
        probe = FOLD.replace("@HELPERS@", base.HELPERS.replace(BAR_IN_MAIN, BAR_IN_DOCK)).replace("@BAR@", BAR_IN_DOCK)
        sizes = ((900, 900, f"{self.page_url}?fold#tasks/3d"), (1366, 768, None), (1920, 1080, None), (900, 900, None), (390, 844, None))
        steps = [{"width": width, "height": height, "url": url, "wait": 1200 if url else 600, "probe": probe, "shot": str(OUT / f"chromium-{width}-fold-{index}.png")}
                 for index, (width, height, url) in enumerate(sizes)]
        data = self.drive(steps, None)
        (OUT / "chromium-bottom-dock-fold.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        narrow, middle, full, again, phone = data["results"]
        for result in data["results"]:
            with self.subTest(result=result):
                self.assertNotIn("error", result, result)
                self.assertFalse(result["wide"], result)
                self.assertEqual(result["shown"], result["folded"] > 0, result)
                self.assertEqual(result["reached"], [True] * result["folded"], result)
                if result["shown"]:
                    self.assertEqual((result["count"], result["tip"]), (f"+{result['folded']}", [True, True, False]), result)
        for result in (narrow, middle, full, again):
            self.assertEqual(result["rows"], 1, result)
        for result in (narrow, again):
            self.assertGreater(result["folded"], 0, result)
        self.assertEqual((full["folded"], phone["folded"]), (0, 0), (full, phone))


if __name__ == "__main__":
    unittest.main()
