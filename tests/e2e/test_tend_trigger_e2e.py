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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "tend-trigger-shots")))
DEAF = "agent not listening: Skills did not ack within 30 minutes"
PROBE = """(async () => {@HELPERS@
  const card = (task) => all("#main .kanban-card").find((node) => node.dataset.task === task) || null;
  const listed = await untilPaged(() => card("tend/o/deaf"), 12000) ? await boardTasks() : [];
  if (!listed.includes("tend/o/live")) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const why = async (task) => all(".kanban-blocked-why", await untilPaged(() => card(task), 4000)).map((node) => text(node));
  const live = await why("tend/o/live");
  const deaf = await why("tend/o/deaf");
  card("tend/o/deaf").scrollIntoView({block: "center"});
  return {deaf, live, state: card("tend/o/deaf").dataset.cardState, wide: document.documentElement.scrollWidth > window.innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestTendTrigger(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.write_council({"rasci.json": {
            "tend/o/deaf": {"title": "Tend o/deaf", "status": "blocked", "worker": "Skills", "description": DEAF},
            "tend/o/live": {"title": "Tend o/live", "status": "running", "worker": "Skills", "description": "tended for Skills"},
        }})

    def test_chromium_an_unacked_repository_card_says_agent_not_listening_at_three_widths(self):
        local = f"http://localhost:{self.port}/"
        steps = [{"width": width, "height": height, "url": f"{local}?{width}#tasks/board", "wait": 1500, "probe": PROBE.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / f"chromium-{width}-tend.png")}
                 for width, height in base.WIDTHS]
        data = self.drive(steps, None)
        (OUT / "chromium-tend.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (width, _), read in zip(base.WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", read, read)
                self.assertEqual((read["deaf"], read["live"], read["state"]), ([DEAF], [], "blocked"), read)
                self.assertFalse(read["wide"], read)


if __name__ == "__main__":
    unittest.main()
