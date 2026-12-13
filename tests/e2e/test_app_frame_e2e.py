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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-219-shots")))
WIDTHS = ((1920, 1080), (1366, 768), (390, 844))
PAGES = {
    "home": None,
    "stream": "Stream",
    "rules": "Controls",
    "stream/audit": "Audit",
    "agents/orbit": "Agents",
    "artifacts/tree": "Artifacts",
    "tasks/list": "Tasks",
    "tasks/match": "Tasks",
    "resources": "Resources",
}
ACTIONS = ["grant-bar", "signing-badge", "sso-user", "bubbles-toggle", "master-open", "palette-open", "settings-open", "page-hidden"]
FRAME = """(async () => {@HELPERS@
  location.hash = "@PAGE@";
  if (!(await screenShown(8000))) {
    return {error: "no screen"};
  }
  await sleep(600);
  const seen = (node) => Boolean(node) && node.getClientRects().length > 0;
  const top = document.querySelector("header.top");
  const main = document.getElementById("main");
  const tools = document.getElementById("page-tools");
  const bar = tools.firstElementChild;
  const dock = document.getElementById("dock").getBoundingClientRect();
  const strip = document.getElementById("strip").getBoundingClientRect();
  const controls = all("#frame-actions :is(button.btn, summary)").filter((node) => seen(node) && !node.closest(".menu-box"));
  const heights = [...new Set(controls.map((node) => Math.round(node.getBoundingClientRect().height)))];
  const lefts = all("#frame-actions > *").filter(seen).map((node) => Math.round(node.getBoundingClientRect().left));
  const result = {
    first: top.firstElementChild.id, last: top.lastElementChild.id, title: /Orchestrator/.test(text(top)), sun: Boolean(top.querySelector("#sky-note")),
    order: [...document.getElementById("frame-actions").children].map((node) => node.id), ascending: lefts.every((left, index) => index === 0 || left > lefts[index - 1]),
    right: Math.round(innerWidth - document.getElementById("operator-avatar").getBoundingClientRect().right), heights,
    bar: bar ? bar.getAttribute("aria-label") : null, docked: !bar || (bar.getBoundingClientRect().top >= dock.top - 0.5 && bar.getBoundingClientRect().bottom <= dock.bottom + 0.5),
    inside: all(".box-head, .task-toolbar, .stream-head, .art-head, .space-tools", main).filter((node) => !node.closest(".home-tile")).length,
    stripRight: Math.round(innerWidth - strip.right), dockRight: Math.round(innerWidth - dock.right),
    dot: seen(document.getElementById("strip-dot")), fields: seen(document.getElementById("strip-fields")),
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
  if (innerWidth <= 640) {
    result.scroll = bar ? getComputedStyle(bar).overflowX : null;
    result.words = bar ? all(".box-title, .tool-word", bar).filter(seen).length : 0;
    document.getElementById("strip-dot").click();
    const box = await until(() => document.querySelector("#sheet:not([hidden]) > .sheet-box.strip-sheet"), 4000);
    await Promise.all((box ? box.getAnimations() : []).map((motion) => motion.finished));
    result.sheet = box ? {
      updated: Boolean(box.querySelector("#updated")), rates: Boolean(box.querySelector("#rates")), sun: Boolean(box.querySelector("#sky-note")),
      bottom: Math.round(innerHeight - box.getBoundingClientRect().bottom),
    } : null;
    if (box) {
      box.querySelector(".sheet-head button").click();
      result.back = Boolean(await until(() => document.getElementById("strip-fields").parentElement === document.getElementById("strip"), 4000));
    }
  }
  return result;
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAppFrame(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.claim("s1", "Skills")
        self.snapshot()
        self.page_url = f"http://localhost:{self.port}/"

    def test_chromium_draws_the_avatar_and_actions_on_top_and_each_page_toolbar_and_the_strip_in_the_bottom_bar(self):
        steps = [{"width": width, "height": height, "url": f"{self.page_url}?{width}-{page.replace('/', '-')}#{page}", "wait": 1500,
                  "probe": FRAME.replace("@HELPERS@", base.HELPERS).replace("@PAGE@", page), "shot": str(OUT / f"chromium-{width}-{page.replace('/', '-')}.png")}
                 for width, height in WIDTHS for page in PAGES]
        data = self.drive(steps, None)
        (OUT / "chromium-app-frame.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        results = iter(data["results"])
        for width, _ in WIDTHS:
            for page, label in PAGES.items():
                found = next(results)
                with self.subTest(width=width, page=page):
                    self.assertNotIn("error", found, found)
                    self.assertEqual((found["first"], found["last"], found["title"], found["sun"]), ("tabs", "operator-avatar", False, False), found)
                    self.assertEqual((found["order"], found["ascending"]), (ACTIONS, True), found)
                    self.assertLessEqual(found["right"], 24, found)
                    self.assertEqual(len(found["heights"]), 1, found)
                    self.assertEqual((found["bar"], found["docked"], found["inside"], found["wide"]), (label, True, 0, False), found)
                    if width > 640:
                        self.assertEqual((found["dot"], found["fields"]), (False, True), found)
                        self.assertLessEqual(abs(found["stripRight"] - found["dockRight"]), 24, found)
                    else:
                        self.assertEqual((found["dot"], found["fields"]), (True, False), found)
                        self.assertEqual((found["scroll"], found["words"]), ("auto" if label else None, 0), found)
                        self.assertEqual(found["sheet"], {"updated": True, "rates": True, "sun": True, "bottom": 0}, found)
                        self.assertTrue(found["back"], found)


if __name__ == "__main__":
    unittest.main()
