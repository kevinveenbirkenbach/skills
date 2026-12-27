"""Requirement 431 in a browser: a hub that ended without a clean stop says so once."""

from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_e2e_browser import needs_chromium, shots
from kvb_orchestrator import lastrun

OUT = shots("hub-431-shots")
CAUSE = "e2e: the memory was used up"
SHOWN = """(async () => {@HELPERS@
  await until(() => document.querySelector("#main") && text(document.querySelector("#main")), 8000);
  await sleep(1500);
  return all("#toasts .toast").map(text).filter((entry) => entry.includes("@CAUSE@")).length;
})()""".replace("@HELPERS@", base.HELPERS).replace("@CAUSE@", CAUSE)


@needs_chromium
class TestHubStopped(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def test_chromium_names_the_last_unclean_stop_once(self):
        OUT.mkdir(parents=True, exist_ok=True)
        lastrun.notify(self.state, {"title": lastrun.STOPPED, "at": time.time() - 600, "cause": CAUSE})
        steps = [{"width": 1366, "height": 768, "url": f"http://{self.host}/?{name}#stream", "wait": 1200, "probe": SHOWN, "shot": str(OUT / f"chromium-stopped-{name}.png")} for name in ("first", "again")]
        self.assertEqual(self.drive(steps, None)["results"], [1, 0])


if __name__ == "__main__":
    unittest.main()
