"""Exercise requirement 115: the queue head popup of the Resources chart names each job's agent and task, opens both, and offers Skip queue only on a job that still waits."""

from __future__ import annotations

import os
import shutil
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import queue_kit
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", "/tmp/hub-115-shots"))
ACTIVE = "q-1"
PAGE = """(async () => {@HELPERS@
  const mark = await until(() => document.querySelector("#main rect.res-mark.blocked"), 15000);
  if (!mark) {
    return {error: text(document.getElementById("main"))};
  }
  mark.dispatchEvent(new MouseEvent("click", {bubbles: true}));
  const sheet = await until(() => document.querySelector("#sheet:not([hidden]) .sheet-box"), 4000);
  if (!sheet) {
    return {error: "no sheet"};
  }
  const rows = () => all("#sheet li[data-head]").map((row) => ({
    id: row.dataset.head,
    agent: row.querySelector(".res-owner").dataset.agent,
    named: text(row.querySelector(".res-owner .agent-name")),
    face: Boolean(row.querySelector(".res-owner .avatar")),
    task: text(row.querySelector(".res-owner .res-task")),
    skip: all("[data-start]", row).map((button) => [button.dataset.start, text(button)]),
  }));
  const before = {title: sheet.getAttribute("aria-label"), rows: rows(), wide: sheet.scrollWidth > sheet.clientWidth + 1};
  document.querySelector('#sheet li[data-head="@WAITING@"] .res-owner .agent-link').click();
  const agent = Boolean(await until(() => document.querySelector('[data-item^="agent:"]'), 4000));
  document.querySelector('#sheet li[data-head="@WAITING@"] .res-owner button.res-task').click();
  const task = await until(() => document.querySelector("#sheet .sheet-box") && document.querySelector("#sheet .sheet-box").getAttribute("aria-label") === "work/alpha" && "work/alpha", 4000);
  return {before, agent, task, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestQueueHeadSkip(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = int(time.time())
        queue_kit.install(self, now)
        start = now - now % 60 - 600
        folder = self.kept / "resources"
        folder.mkdir()
        (folder / "samples.jsonl").write_text(self.jsonl([self.sample(start + index * 60, index) for index in range(8)]), encoding="utf-8")
        self.page_url = f"http://localhost:{self.port}/"

    @staticmethod
    def sample(t: int, index: int) -> dict:
        """Args:
            t: epoch seconds of the row.
            index: its place; the first four rows name the active ACTIVE as
                the head, the last four the waiting WAITING, both past ten
                minutes.

        Returns:
            One sampler row whose queue head waited long enough for a
            blocked mark, with the owner of its head.
        """
        ident, owner = (ACTIVE, {"agent": "Docs", "task": "work/bravo"}) if index < 4 else (queue_kit.WAITING, {"agent": "Stage", "task": "work/alpha"})
        head = {"id": ident, "kind": "test", "waited_s": 700 + index * 60, "reason": "waits in line"}
        return {"t": t, "cpu": 10, "ram": 10, "swap": 0, "load": 1, "disks": [], "gpus": [], "queue": {"waiting": 3, "active": 1, "head": head, "jobs": {ident: owner}}}

    def test_the_queue_head_popup_opens_agent_and_task_and_offers_skip_queue_only_on_the_waiting_job(self):
        steps = []
        for width, height in base.WIDTHS:
            probe = PAGE.replace("@HELPERS@", base.HELPERS).replace("@WAITING@", queue_kit.WAITING)
            steps.append({"width": width, "height": height, "url": f"{self.page_url}?{width}#resources", "wait": 1500, "probe": probe, "shot": str(OUT / f"chromium-{width}-queue-head.png")})
        data = self.drive(steps, None)
        for (width, _), found in zip(base.WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                rows = found["before"]["rows"]
                self.assertEqual([(row["id"], row["agent"], row["named"], row["face"], row["task"]) for row in rows], [
                    (ACTIVE, "Docs", "Docs", True, "work/bravo"), (queue_kit.WAITING, "Stage", "Stage", True, "work/alpha"),
                ])
                self.assertEqual([row["skip"] for row in rows], [[], [[queue_kit.WAITING, "Skip queue"]]])
                self.assertTrue(found["agent"], found)
                self.assertEqual(found["task"], "work/alpha")
                self.assertFalse(found["before"]["wide"])
                self.assertFalse(found["wide"])


if __name__ == "__main__":
    unittest.main()
