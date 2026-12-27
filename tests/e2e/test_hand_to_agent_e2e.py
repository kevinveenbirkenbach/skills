from __future__ import annotations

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
from kvb_orchestrator import running

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-171-hand-shots")))
PROBE = """(async () => {@HELPERS@
  const banner = await until(() => { const node = document.getElementById("runner-down"); return node && !node.hidden ? node : null; }, 10000);
  if (!banner) {
    return {error: "no runner-down banner"};
  }
  const menu = banner.querySelector("details.hand-menu");
  menu.open = true;
  menu.dispatchEvent(new Event("toggle"));
  const agents = await until(() => { const list = [...menu.querySelectorAll(".hand-agents button")]; return list.length ? list : null; }, 3000);
  const first = agents ? agents[0].dataset.agent : "";
  if (agents) {
    agents[0].click();
  }
  const page = await until(() => document.querySelector("#main .radio-page"), 8000);
  await sleep(400);
  const part = page ? page.querySelector("select.field") : null;
  const field = document.activeElement;
  return {lead: getComputedStyle(banner.querySelector(".text"), "::before").content.replace(/"/g, "").trim(), agents: agents ? agents.map((node) => node.dataset.agent) : [], first, closed: !menu.open,
    channel: part ? part.value : "", text: field && field.value !== undefined ? field.value : "", wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestHandToAgent(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.write_tree()
        self.write_council({"rasci.json": {"work/hub": {"title": "hub", "status": "queued", "worker": "Skills", "roles": {"Skills": "R"}}}})
        fields = {"task": "operator/push", "command": "true", "directory": "/", "sha256": "", "status": "queued", "proof": None}
        self.httpd.hub.jobs.add({**fields, "code": None, "output": "", "created_ts": time.time(), "started": None, "finished": None})
        self.httpd.hub.runner_seen.at = time.time() - running.RUNNER_STALE - 5

    def test_the_runner_down_banner_hands_its_message_to_a_picked_agent(self):
        for width, height in ((1920, 1080), (390, 844)):
            with self.subTest(width=width):
                step = {"width": width, "height": height, "url": f"http://localhost:{self.port}/?{width}-hand#home", "wait": 1500,
                        "probe": PROBE.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / f"chromium-{width}-hand.png")}
                found = self.drive([step], None)["results"][0]
                self.assertNotIn("error", found, found)
                self.assertEqual(found["lead"], "⚠️")
                self.assertTrue(found["agents"], found)
                self.assertTrue(found["closed"], found)
                self.assertIn("Skills", found["agents"])
                self.assertEqual(found["channel"], "call", found)
                self.assertRegex(found["text"], r"^Debug and fix: Runner down", found)
                self.assertFalse(found["wide"], found)


if __name__ == "__main__":
    unittest.main()
