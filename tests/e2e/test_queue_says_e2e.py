"""The queue page in Chromium: its clock says what the list says, an old list its age."""

from __future__ import annotations

import json
import re
import time
import unittest

import _probe_files
import hub_e2e_kit as base
import queue_kit
from hub_case import HubCase
from hub_e2e_browser import needs_chromium, shots

OUT = shots("hub-queue-says-shots")
SILENT = "The queue gave no answer; jobs may still wait. This page asks again by itself."
HIDDEN = "No job shows here: the filter or quiet agents hide 4"


@needs_chromium
class TestQueueSays(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.script = queue_kit.install(self, time.time())

    def silence(self) -> None:
        self.script.with_name("rows.json").write_text("queue.py waits for its lock\n", encoding="utf-8")
        self.httpd.hub.queue_order.stale()

    def seen(self, name: str, **args: object) -> dict:
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?{name}#tasks/queue", "probe": _probe_files.filed("queue_says", **args), "shot": str(OUT / f"chromium-1366-{name}.png")}
        data = self.drive([step], None)
        (OUT / f"chromium-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertFalse(found["wide"], found)
        return found

    def test_chromium_says_in_clock_mode_that_the_queue_gave_no_answer(self):
        self.silence()
        found = self.seen("silent", jobs=0)
        self.assertEqual(found["clock"], {"none": [SILENT], "kept": [], "counts": 0, "load": 0}, found)
        self.assertEqual(found["row"], found["clock"], found)

    def filtered(self, name: str, query: str) -> dict:
        self.httpd.hub.view_store.patch(json.dumps({"set": {"filter.query": query}, "expect": {"filter.query": ""}}).encode())
        found = self.seen(name, jobs=0)
        self.assertEqual((found["ring"], found["cards"]), ([], 0), found)
        self.assertEqual(found["row"]["none"], [HIDDEN], found)
        return found["clock"]

    def test_chromium_says_in_the_middle_of_the_clock_that_a_filter_hides_every_job_and_counts_no_nought(self):
        self.assertEqual(self.filtered("agent", "agent:Nobody"), {"none": [HIDDEN], "kept": [], "counts": 0, "load": 0})

    def test_chromium_keeps_the_load_and_the_counts_of_the_queue_when_only_the_status_hides_its_jobs(self):
        self.assertEqual(self.filtered("status", "status:failed"), {"none": [HIDDEN], "kept": [], "counts": 1, "load": 1})

    def test_chromium_keeps_the_last_list_and_says_how_old_it_is_while_the_queue_gives_none(self):
        self.snapshot()
        self.silence()
        found = self.seen("kept", jobs=4)
        self.assertEqual(sorted(found["ring"]), ["q-1", "q-2", "q-3", "q-4"], found)
        for mode in ("clock", "row"):
            with self.subTest(mode=mode):
                (says,) = found[mode]["kept"]
                self.assertRegex(says, re.compile(r"^This list is of \S+.*, 1 min ago: the queue gives no newer one\."))
                self.assertEqual(found[mode]["none"], [], found)
        self.assertEqual(found["cards"], 4, found)


if __name__ == "__main__":
    unittest.main()
