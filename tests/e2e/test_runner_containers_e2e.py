"""Exercise requirement 282 in Chromium: the Queue's Now view shows the rootless runner's containers and a Docker job's
container logs read-only, with no control that starts, stops or enters a container."""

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
from kvb_orchestrator.containers import CONTAINERS_POST

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-282-shots")))
JOB = "0123456789abcdef"
SAMPLE = [
    {"id": "1" * 12, "name": "job-app-1", "image": "postgres:16@sha256:" + "a" * 64, "state": "running", "status": "Up 3 seconds", "job": JOB, "logs": ["ready", "listening on 5432"]},
    {"id": "2" * 12, "name": "other", "image": "busybox", "state": "exited", "status": "Exited (0)", "job": "", "logs": []},
]
WALK = """(async () => {@HELPERS@
  await screenShown(8000);
  await queuePage();
  const box = await until(() => document.querySelector("#main .runner-containers .runner-container"), 8000);
  if (!box) {
    return {error: text(document.getElementById("main"))};
  }
  const root = document.querySelector("#main .runner-containers");
  const logs = root.querySelector("details.runner-container-logs");
  logs.querySelector("summary").click();
  await sleep(200);
  return {
    items: all(".runner-container", root).map((item) => [item.dataset.container, text(item.querySelector("strong")), item.querySelector("[data-job]") ? item.querySelector("[data-job]").dataset.job : ""]),
    log: text(root.querySelector(".runner-container-log")),
    open: logs.open,
    controls: all("button, input, select, textarea, a[href]", root).length,
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestRunnerContainers(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.script = queue_kit.install(self, time.time())

    def test_chromium_shows_the_runner_containers_and_a_job_containers_logs_read_only(self):
        status, _, body = self.post_json(CONTAINERS_POST, {"containers": SAMPLE}, self.client())
        self.assertEqual(status, 200, body)
        local = f"http://localhost:{self.port}/"
        width, height = base.WIDTHS[1]
        steps = [{"width": width, "height": height, "url": f"{local}?{width}#rules", "wait": 1500, "probe": WALK.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-runner-containers.png")}]
        data = self.drive(steps, self.authenticator())
        (OUT / "chromium-runner-containers.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        walk = data["results"][0]
        self.assertNotIn("error", walk, walk)
        self.assertEqual(walk["items"], [["1" * 12, "job-app-1", JOB], ["2" * 12, "other", ""]])
        self.assertEqual((walk["log"], walk["open"]), ("ready\nlistening on 5432", True))
        self.assertEqual(walk["controls"], 0)
        self.assertFalse(walk["wide"])


if __name__ == "__main__":
    unittest.main()
