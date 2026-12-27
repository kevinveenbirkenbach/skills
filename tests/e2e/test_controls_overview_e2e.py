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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-189-shots")))
FLOW = """(async () => {@HELPERS@
  const tile = (id) => document.querySelector(`#main .controls-tile[data-tile="${id}"]`);
  const selected = () => all("#main .controls-leaf").filter((node) => !node.hidden).map((node) => node.dataset.leaf).join(" ");
  if (!(await until(() => tile("tools"), 10000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const start = selected();
  const leaves = Nav.leaves("rules");
  const expected = Nav.subViews("rules").map((entry) => entry.id).filter((id) => id !== start).map((id) => [id, leaves.find((leaf) => leaf === id || leaf.startsWith(`${id}/`))]);
  const tiles = all("#main .controls-tile").map((node) => [node.dataset.tile, Boolean(text(node.querySelector(".controls-line")))]);
  const visits = [];
  for (const [id] of tiles) {
    tile(id).click();
    await sleep(100);
    const shown = selected();
    document.getElementById("sub-rules-overview").click();
    await sleep(100);
    visits.push([id, shown, selected()]);
  }
  return {start, expected, tiles, visits, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestControlsOverview(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def test_chromium_opens_on_the_overview_and_each_tile_leads_to_its_tab_and_back(self):
        OUT.mkdir(parents=True, exist_ok=True)
        for width, height in ((1366, 900), (390, 844)):
            with self.subTest(width=width):
                step = {"width": width, "height": height, "url": f"http://localhost:{self.port}/?o{width}#rules", "wait": 1500, "probe": FLOW.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / f"chromium-{width}-controls-overview.png")}
                data = self.drive([step], None)
                (OUT / f"chromium-{width}-controls-overview.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
                found = data["results"][0]
                self.assertNotIn("error", found, found)
                self.assertEqual(found["start"], "overview", found)
                self.assertGreater(len(found["expected"]), 1, found)
                self.assertEqual(found["tiles"], [[one, True] for one, _ in found["expected"]], found)
                self.assertEqual(found["visits"], [[one, leaf, "overview"] for one, leaf in found["expected"]], found)
                self.assertFalse(found["wide"], found)


if __name__ == "__main__":
    unittest.main()
