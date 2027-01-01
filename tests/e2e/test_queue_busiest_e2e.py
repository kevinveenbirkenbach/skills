"""Requirement 476 in Chromium: what takes the processor while a job waits for it."""

from __future__ import annotations

import json
import time
import unittest

import _probe_files
import hub_e2e_kit as base
import queue_kit
from hub_case import HubCase
from hub_e2e_browser import needs_chromium, shots

OUT = shots("hub-476-busiest-shots")
BUSIEST = [{"name": name, "cpu": cpu} for name, cpu in (("claude", 12.4), ("<b>x</b>", 5.0), ("java", 4.0), ("node", 3.0), ("cc", 2.0))]
LINE = "Outside the queue: claude 12 %, <b>x</b> 5 %, java 4 %, node 3 %, cc 2 %"


@needs_chromium
class TestQueueBusiest(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        script = queue_kit.install(self, time.time())
        rows = [{**row, "reason": "load 84 % CPU >= 77 % band"} if row["id"] == queue_kit.WAITING else row for row in queue_kit.waiting_rows()]
        script.with_name("rows.json").write_text(json.dumps(rows), encoding="utf-8")
        samples = self.kept / "resources" / "samples.jsonl"
        samples.parent.mkdir()
        samples.write_text(self.jsonl([{"t": time.time(), "cpu": 84.0, "ram": 20.0, "busiest": BUSIEST}]), encoding="utf-8")

    def test_the_five_names_stand_beside_the_waiting_job_wide_and_narrow_and_end_no_program(self):
        steps = [
            {"width": width, "height": height, "url": f"http://localhost:{self.port}/?476-{width}#tasks/queue", "probe": _probe_files.filed("queue_busiest", names=["claude", "cc"]), "shot": str(OUT / f"chromium-{width}-busiest.png")}
            for width, height in ((1366, 768), (390, 844))
        ]
        data = self.drive(steps, None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for step, seen in zip(steps, data["results"], strict=True):
            with self.subTest(width=step["width"]):
                self.assertNotIn("error", seen, seen)
                self.assertEqual((seen["queue"], seen["machine"]), (LINE, LINE), seen)
                self.assertEqual((seen["jobs"], seen["buttons"], seen["inside"], seen["wide"]), (4, 0, True, False), seen)


if __name__ == "__main__":
    unittest.main()
