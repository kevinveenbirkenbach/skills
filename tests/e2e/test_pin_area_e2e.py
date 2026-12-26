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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-301-pin-area-shots")))
TILE = """
  const tileState = async () => {
    const tile = await until(() => document.querySelector('#main .home-tile[data-pin^="area:"]'), 8000);
    return tile ? {
      tiles: all("#main .home-tile").length, title: text(tile.querySelector(".home-title")),
      cards: Boolean(tile.querySelector('[data-area="Queue cards"]')), strip: Boolean(tile.querySelector('[data-area="Queue strip"]')), page: Boolean(tile.querySelector(".queue-tab")),
    } : null;
  };
"""
PIN = """(async () => {@HELPERS@@TILE@
  await screenShown(8000);
  await ViewStore.update("home.pins", () => []);
  const cards = () => document.querySelector('#main [data-panel="stream/queue"] [data-area="Queue cards"]');
  const found = await until(cards, 10000);
  if (!found) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  found.scrollIntoView({block: "center"});
  await sleep(200);
  const inner = await until(cards, 3000);
  const box = inner.getBoundingClientRect();
  inner.dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true, button: 2, clientX: Math.round(box.left + 2), clientY: Math.round(box.top + 2)}));
  const menu = await until(() => document.querySelector(".ctx-menu:not([hidden])"), 3000);
  if (!menu) {
    return {error: "no context menu"};
  }
  const labelOf = (node) => text(node.querySelector(".ctx-label"));
  const items = all('.ctx-item[data-scope="element"]', menu).filter((node) => /^(Pin to Home|Unpin from Home) › /.test(labelOf(node)));
  const rect = (node) => {
    const found = node.getBoundingClientRect();
    return [found.left, found.top, found.width, found.height].map(Math.round);
  };
  const areas = [inner, inner.parentElement.closest("[data-area]"), inner.closest("[data-panel]")];
  const outlines = [];
  for (const [index, item] of items.slice(0, areas.length).entries()) {
    item.dispatchEvent(new MouseEvent("mouseenter"));
    const mark = document.querySelector(".ctx-area-mark");
    outlines.push({same: Boolean(mark && areas[index]) && JSON.stringify(rect(mark)) === JSON.stringify(rect(areas[index])), label: mark ? text(mark) : null});
    item.dispatchEvent(new MouseEvent("mouseleave"));
  }
  const unmarked = !document.querySelector(".ctx-area-mark");
  items[0].click();
  await sleep(600);
  const pins = (ViewStore.get("home.pins") || []).map((pin) => pin.kind);
  location.hash = "#home";
  await screenShown(8000);
  return {labels: items.map(labelOf), outlines, unmarked, pins, home: await tileState()};
})()"""
RELOADED = """(async () => {@HELPERS@@TILE@
  await screenShown(8000);
  return {home: await tileState()};
})()"""


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS).replace("@TILE@", TILE)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestPinArea(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.claim("s1", "Skills")
        self.page_url = f"http://localhost:{self.port}/"

    def test_chromium_lists_the_nested_queue_areas_innermost_first_outlines_each_and_pins_only_the_innermost(self):
        steps = [
            {"width": 1366, "height": 768, "url": f"{self.page_url}?pin#tasks/queue", "wait": 1500, "probe": probe(PIN), "shot": str(OUT / "chromium-1366-pin-area.png")},
            {"width": 1366, "height": 768, "url": f"{self.page_url}?reload#home", "wait": 1500, "probe": probe(RELOADED), "shot": str(OUT / "chromium-1366-pin-area-home.png")},
        ]
        data = self.drive(steps, None)
        (OUT / "chromium-pin-area.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        pinned, reloaded = data["results"]
        self.assertNotIn("error", pinned, pinned)
        self.assertEqual(pinned["labels"][:3], ["Pin to Home › Queue cards", "Pin to Home › Queue strip", "Pin to Home › Tasks: queue"], pinned)
        self.assertEqual(pinned["outlines"], [{"same": True, "label": "Queue cards"}, {"same": True, "label": "Queue strip"}, {"same": True, "label": "Tasks: queue"}], pinned)
        self.assertTrue(pinned["unmarked"], pinned)
        self.assertEqual(pinned["pins"], ["area"], pinned)
        home = {"tiles": 1, "title": "Tasks: queue › Queue cards", "cards": True, "strip": False, "page": False}
        self.assertEqual((pinned["home"], reloaded["home"]), (home, home), (pinned, reloaded))


if __name__ == "__main__":
    unittest.main()
