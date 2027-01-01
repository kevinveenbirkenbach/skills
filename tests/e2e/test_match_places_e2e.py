"""Requirement 469 in Chromium: approved rows wait for a place, or run out there."""

from __future__ import annotations

import json
import sys
import threading
import time
import unittest.mock
from collections.abc import Callable
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import _probe_files
import hub_e2e_kit as base
from hub_e2e_browser import needs_chromium, shots
from hub_support import files_read
from kvb_orchestrator import batches, jobs
from test_hub_row_refusals import CARD
from test_row_places import PlacesCase

OUT = shots("hub-469-places-shots")
BROWSER_SECONDS = 60


def browser_did(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + BROWSER_SECONDS
    while not check():
        if time.monotonic() > deadline:
            raise AssertionError("the browser did not get there")
        time.sleep(0.05)


@needs_chromium
class TestMatchPlaces(PlacesCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def pin(self):
        return self.signer if hasattr(self, "signer") else super().pin()

    def lapse(self) -> None:
        """Returns:
            Nothing; the approved row finds every place taken, and its
            approval runs out once the page read that it waits.
        """
        hub, seen = self.httpd.hub, []
        served = type(hub).match_served

        def told(asked: object, watched: bool) -> dict:
            answer = served(asked, watched)
            seen.append(answer["places"]["count"])
            return answer

        browser_did(lambda: any(job["status"] == "queued" for job in hub.jobs.listed()))
        (job,) = hub.jobs.listed()
        with unittest.mock.patch.object(type(hub), "match_served", told):
            self.cycle(self.full())
            browser_did(lambda: 1 in seen)
        hub.refuse_lapsed(job["proof"]["payload"]["expires"])
        files_read(self)

    def test_chromium_says_how_many_rows_wait_and_puts_the_card_of_a_lapsed_one_back(self):
        OUT.mkdir(parents=True, exist_ok=True)
        files_read(self)
        probe = _probe_files.filed("match_places", card=CARD)
        lapse = threading.Thread(target=self.lapse, daemon=True)
        self.addCleanup(lapse.join, 30)
        lapse.start()
        with unittest.mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive([{"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?469#tasks/match", "probe": probe, "shot": str(OUT / "chromium-1366-places.png")}], self.authenticator())
        (OUT / "chromium-places.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertRegex(found["waits"] or "", r"^1 approved row waits for a free place since \d\d:\d\d$")
        self.assertIn("Its card comes back into the deck and says why.", found["refused"] or "", found)
        self.assertEqual(found["why"], f"Not started: {jobs.LAPSED}", found)
        self.assertEqual((found["left"], found["rows"], found["overview"], found["wide"]), (True, 0, False, False), found)
        self.assertEqual(self.told(), [f"⛔ push did not start: {jobs.LAPSED}"])


if __name__ == "__main__":
    unittest.main()
