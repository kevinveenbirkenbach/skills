"""Requirement 475 in Chromium: which jobs end with their session, and ending one that lost it."""

from __future__ import annotations

import json
import time
import unittest

import _probe_files
import hub_e2e_kit as base
import queue_kit
from hub_case import HubCase
from hub_e2e_browser import needs_chromium, shots

OUT = shots("hub-queue-fate-shots")
FATES = {"q-1": {"stays": "docker", "alone": False}, "q-2": {"stays": None, "alone": True}, "q-3": {"stays": None, "alone": False}}
ALONE = "q-2"
REASON = "nobody needs it now"


@needs_chromium
class TestQueueFate(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    beside = base.OrchestratorE2ECase.beside

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.rows = queue_kit.install(self, time.time()).with_name("rows.json")
        self.shown = [{**row, **FATES.get(row["id"], {})} for row in queue_kit.started_rows()]
        self.rows.write_text(json.dumps(self.shown), encoding="utf-8")

    def cancelled(self) -> None:
        if queue_kit.queue_jobs(self):
            self.rows.write_text(json.dumps([row for row in self.shown if row["id"] != ALONE]), encoding="utf-8")
            self.httpd.hub.queue_order.stale()

    def test_chromium_names_the_jobs_that_end_with_their_session_and_cancels_a_running_one_that_lost_it(self):
        self.beside(self.cancelled)
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/#tasks/queue", "probe": _probe_files.filed("queue_fate", cancel=ALONE, reason=REASON),
                "shot": str(OUT / "chromium-1366-fate.png")}
        found = self.drive([step], self.authenticator())["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual({name: found["lines"][name] for name in FATES}, {"q-1": "Ends with its session ·", "q-2": "Session gone, goes on ·", "q-3": None})
        self.assertEqual(found["running"], {"cancel": False, "says": "It ends with its session, because it uses Docker"})
        self.assertEqual(found["alone"], {"cancel": True, "says": "The session is gone and the job goes on. Cancel… ends it"})
        self.assertEqual((found["idle"], found["gone"], found["wide"]), (True, True, False), found)
        self.assertEqual([job["argv"] for job in queue_kit.queue_jobs(self)], [["cancel", ALONE, "--operator", "--reason", REASON]])


if __name__ == "__main__":
    unittest.main()
