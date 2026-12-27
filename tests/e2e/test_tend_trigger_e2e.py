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
  if (!(await until(() => card("tend/o/deaf") && card("tend/o/live"), 12000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const why = (task) => all(".kanban-blocked-why", card(task)).map((node) => text(node));
  card("tend/o/deaf").scrollIntoView({block: "center"});
  return {deaf: why("tend/o/deaf"), live: why("tend/o/live"), state: card("tend/o/deaf").dataset.cardState, wide: document.documentElement.scrollWidth > window.innerWidth + 1};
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
