"""An open menu of the bottom bar stays in the window while the bar grows and shrinks."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from _probe_files import filed
from hub_case import HubCase
from hub_e2e_browser import needs_chromium, shots

OUT = shots("filter-side-shots")


@needs_chromium
class TestFilterSide(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def test_an_open_filter_stays_in_the_window_when_the_bar_before_it_changes_its_width(self) -> None:
        OUT.mkdir(parents=True, exist_ok=True)
        steps = [{"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/#tasks/match", "probe": filed("filter_side", hash="#tasks/list"), "shot": str(OUT / "chromium-1366-filter-side.png")}]
        data = self.drive(steps, self.authenticator())
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertLess(found["narrow"]["button"] + 300, found["wide"]["button"], found)
        for state in ("narrow", "wide", "again"):
            self.assertTrue(found[state]["open"], found)
            self.assertGreaterEqual(found[state]["left"], 0, (state, found))
            self.assertLessEqual(found[state]["right"], found[state]["room"] + 1, (state, found))


if __name__ == "__main__":
    unittest.main()
