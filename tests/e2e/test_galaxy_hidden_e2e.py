from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_e2e_browser import needs_chromium

LOOK = (HERE / "galaxy_sleep.js").read_text(encoding="utf-8")
INIT = (HERE / "galaxy_sleep_init.js").read_text(encoding="utf-8")


@needs_chromium
class TestGalaxyHidden(base.OrchestratorE2ECase):
    def test_a_hidden_page_draws_no_frame_and_reads_no_galaxy_until_it_is_shown_again(self):
        step = {"width": 1366, "height": 768, "url": f"{self.base}?408-hidden#harbour/galaxy", "probe": LOOK.replace("PAGE_HELPERS;", base.HELPERS)}
        data = self.drive([step], None, init=INIT)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        (found,) = data["results"]
        self.assertNotIn("error", found, found)
        self.assertGreater(found["before"]["frames"], 0)
        self.assertEqual(found["asleep"], {"frames": 0, "reads": 0})
        self.assertGreater(found["awake"]["frames"], 0)
        self.assertEqual(found["awake"]["reads"], 1)


if __name__ == "__main__":
    base.unittest.main()
