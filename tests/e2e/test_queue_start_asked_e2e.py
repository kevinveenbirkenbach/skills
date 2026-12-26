from __future__ import annotations

import json
import os
import shutil
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import tempfile

import hub_e2e_kit as base
import queue_kit
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-249-shots")))
TRACE = ["rank 7", "agent order 0", "arrival 3", "line slot:2 behind q-2", "all 1 test slots taken"]
PROBE = """(async () => {@HELPERS@
  await screenShown(8000);
  await queuePage();
  (await until(() => document.getElementById("queue-sub-now"), 8000)).click();
  const start = () => document.querySelector('#main .queue-tab .queue-card[data-job="q-3"] [data-start="q-3"]');
  if (!(await until(start, 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const seen = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (String(path) === "/api/queue" && init && init.method === "POST") {
      const button = start();
      seen.push({text: text(button), disabled: button.disabled, spinner: Boolean(button.querySelector(".queue-spin")), asked: button.hasAttribute("data-asked")});
    }
    return send(path, init);
  };
  start().click();
  await until(() => seen.length, 8000);
  document.querySelector('#main .queue-tab .queue-card[data-job="q-3"] .queue-headline').click();
  const sheet = await until(() => document.querySelector('#sheet .queue-sheet[data-job="q-3"] .queue-why-here'), 4000);
  if (!sheet) {
    return {error: "no sheet", seen};
  }
  const steps = all(".queue-why-steps li", sheet).map((node) => [node.dataset.step, Boolean(node.querySelector("[data-opens]"))]);
  const ahead = all(".queue-why-ahead li", sheet).map((node) => [node.dataset.ahead, node.dataset.key]);
  sheet.querySelector('[data-step="agent"] [data-opens="agent"]').click();
  const picked = await until(() => document.querySelector(".order-list [data-picked]"), 4000);
  return {seen, steps, ahead, picked: picked ? picked.dataset.name : null, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestQueueStartAskedAndWhyHere(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.script = queue_kit.install(self, time.time())
        rows = [{**row, "trace": TRACE} if row["id"] == "q-3" else row for row in queue_kit.waiting_rows()]
        (self.script.parent / "rows.json").write_text(json.dumps(rows), encoding="utf-8")
        self.page_url = f"http://localhost:{self.port}/"

    def test_start_now_turns_start_asked_at_once_and_the_sheet_opens_the_agent_rank(self):
        probe = PROBE.replace("@HELPERS@", base.HELPERS)
        widths = ((1366, 768), (390, 844))
        steps = [{"width": width, "height": height, "url": f"{self.page_url}?{width}#rules", "wait": 1500, "probe": probe, "shot": str(OUT / f"chromium-{width}-queue-start-asked.png")}
                 for width, height in widths]
        for (width, _), found in zip(widths, self.drive(steps, self.authenticator())["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["seen"][0], {"text": "Start asked…", "disabled": True, "spinner": True, "asked": True})
                self.assertEqual(found["steps"], [["rank", True], ["agent", True], ["arrival", True], ["line", True]])
                self.assertEqual([job for job, _ in found["ahead"]], ["q-2", "q-4"])
                self.assertEqual(found["picked"], "Stage")
                self.assertFalse(found["wide"])


if __name__ == "__main__":
    unittest.main()
