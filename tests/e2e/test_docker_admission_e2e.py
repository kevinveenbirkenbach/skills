"""Exercise requirement 284 in a browser: the queue tab shows the slot the hub holds for a Docker job of the rootless runner
as a waiting job with its task and kind docker."""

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
from test_hub_queue_controls import LEARNED
from test_hub_queue_overlay import fake_queue

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-284-docker-admission-shots")))
JOB = "0123456789abcdef"
ENTRY = "docker-9"
TASK = "operator/docker-a"
PROBE = """(async () => {@HELPERS@
  await screenShown(8000);
  await queuePage();
  const card = () => document.querySelector('#main .queue-tab .queue-cards .queue-card[data-job="@ENTRY@"]');
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const shown = {status: card().dataset.status, headline: text(card().querySelector(".queue-headline"))};
  card().click();
  const sheet = await until(() => document.querySelector('#sheet .queue-sheet[data-job="@ENTRY@"]'), 8000);
  if (!sheet) {
    return {error: "no sheet", shown};
  }
  const kind = sheet.querySelector('[data-term="Kind"] [data-open-kind]');
  return {...shown, kind: kind ? kind.dataset.openKind : null, task: text(sheet.querySelector('[data-term="Task"]')),
    wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestDockerAdmissionQueueTab(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        row = {"title": "compose up", "workdir": "/r", "description": "Docker job", "check": "manual", "status": "queued", "roles": {"Operator": "R", "Skills": "A"}, "queue_kind": "docker"}
        entry = {"id": ENTRY, "kind": "docker", "task": TASK, "workdir": "/r", "session": "sid-1", "name": "Operator", "status": "waiting", "enqueued": now - 30, "cmd": f"runner-admit {JOB}"}
        self.write_council({"rasci.json": {TASK: row}, "queue.json": {"seq": 9, "entries": [entry]}})
        listed = [{"id": ENTRY, "position": 1, "status": "waiting", "task": TASK, "kind": "docker", "cmd": f"runner-admit {JOB}", "workdir": "/r", "need_gb": 20,
                   "reason": "waits in line behind test-3", "waited_s": 30, "eta_s": None, "agent": "Operator"}]
        script = fake_queue(self.state.parent / "fake-skills", queue_kit.FAKE_QUEUE, listed)
        (script.parent / "learned.json").write_text(json.dumps(LEARNED), encoding="utf-8")
        self.httpd.hub.queue_order.script = script

    def test_chromium_shows_the_held_docker_job_with_its_task_and_kind_at_every_width(self):
        local = f"http://localhost:{self.port}/"
        probe = PROBE.replace("@HELPERS@", base.HELPERS).replace("@ENTRY@", ENTRY)
        steps = [{"width": width, "height": height, "url": f"{local}?{width}#rules", "wait": 1500, "probe": probe, "shot": str(OUT / f"chromium-{width}-docker-slot.png")} for width, height in base.WIDTHS]
        data = self.drive(steps, None)
        (OUT / "chromium.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (width, _), found in zip(base.WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual((found["status"], found["headline"], found["kind"], found["task"]), ("waiting", f"Docker job {TASK}", "docker", TASK))
                self.assertFalse(found["wide"])


if __name__ == "__main__":
    unittest.main()
