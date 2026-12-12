from __future__ import annotations

import json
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
from test_hub_queue_overlay import NEW_QUEUE, fake_queue

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-279-rows-queue-shots")))
JOB = "a" * 16
ENTRY = "operator-7"
POSITION = 2
STREAM = """(async () => {@HELPERS@
  const row = () => document.querySelector('#main .feed > li.k-operator[data-blocked]');
  if (!(await until(row, 15000))) {
    return {error: text(document.getElementById("main"))};
  }
  return {title: row().getAttribute("title") || "", wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
BOARD = """(async () => {@HELPERS@
  const card = () => document.querySelector('#main .kanban-card[data-task="queue/@ENTRY@"]');
  if (!(await until(() => card() && card().querySelector(".queue-job"), 15000))) {
    return {error: text(document.getElementById("main"))};
  }
  card().scrollIntoView({block: "center"});
  await sleep(300);
  return {
    title: text(card().querySelector(".kanban-title")),
    chips: all(".queue-chip", card()).map((chip) => [chip.dataset.chip, text(chip)]),
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestHubRowsQueue(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        row = {"title": "git push", "workdir": "/r", "description": "push", "check": "manual", "status": "queued", "roles": {"Operator": "R", "Skills": "A"}, "queue_kind": "operator"}
        entry = {"id": ENTRY, "kind": "operator", "task": "operator/push", "workdir": "/r", "session": "sid-1", "name": "Skills", "status": "waiting", "enqueued": now - 60, "cmd": f"runner-row {JOB}"}
        self.write_council({"rasci.json": {"operator/push": row}, "queue.json": {"seq": 7, "entries": [entry]}})
        listed = [{"id": ENTRY, "position": POSITION, "status": "waiting", "task": "operator/push", "kind": "operator", "reason": "waits in line behind test-3", "waited_s": 60, "eta_s": None}]
        self.httpd.hub.queue_order.script = fake_queue(self.state.parent / "fake-queue", NEW_QUEUE, listed)
        fields = {"task": "operator/push", "command": "git push", "directory": "/r", "sha256": "", "status": "running", "proof": None, "head": ""}
        self.httpd.hub.jobs.add({**fields, "code": None, "output": "", "created_ts": now - 120, "started": now - 120, "finished": None, "dismissed": False})

    def test_chromium_at_1366_shows_the_waiting_rows_queue_position_in_the_row_view_and_on_its_kanban_card(self):
        local = f"http://localhost:{self.port}/"
        steps = [
            {"width": 1366, "height": 768, "url": f"{local}?1366-stream#stream", "wait": 1500, "probe": STREAM.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-1366-row-view.png")},
            {"width": 1366, "height": 768, "url": f"{local}?1366-board#tasks/board", "wait": 1500, "probe": BOARD.replace("@HELPERS@", base.HELPERS).replace("@ENTRY@", ENTRY),
             "shot": str(OUT / "chromium-1366-kanban.png")},
        ]
        data = self.drive(steps, None)
        (OUT / "chromium-1366.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        stream, board = data["results"]
        self.assertNotIn("error", stream, stream)
        self.assertIn(f"Waits in the queue at position {POSITION}", stream["title"])
        self.assertNotIn("error", board, board)
        self.assertEqual(board["title"], "Hub row operator/push")
        self.assertIn(["position", f"#{POSITION}"], board["chips"])
        self.assertEqual((stream["wide"], board["wide"]), (False, False))


if __name__ == "__main__":
    unittest.main()
