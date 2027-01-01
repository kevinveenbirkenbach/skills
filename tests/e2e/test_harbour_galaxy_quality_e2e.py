from __future__ import annotations

import json
import unittest

import _probe_files as probe_files
import hub_e2e_kit as base
from hub_e2e_browser import needs_chromium, shots

CHIP = "ANGLE (AMD, Radeon Pro W5500)"
DETECTED = "medium"
SIZE = {"width": 1366, "height": 768}


def probe(*choices: str) -> str:
    return f"(async () => {{{base.HELPERS}return ({probe_files.source('galaxy_quality_menu')})({json.dumps({'choices': choices})}, {{all, screenShown, until}});}})()"


@needs_chromium
class TestHarbourGalaxyQuality(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        self.out = shots("hub-408-galaxy-quality-shots")
        self.out.mkdir(parents=True, exist_ok=True)

    def test_a_tier_chosen_in_the_menu_survives_a_reload_and_auto_returns_to_the_detected_tier(self):
        steps = [{**SIZE, "url": f"{self.base}?408-{name}#harbour/galaxy", "probe": probe(*choices), "shot": str(self.out / f"chromium-galaxy-quality-{name}.png")}
                 for name, choices in (("chosen", ["low"]), ("reloaded", ["high", "auto"]))]
        data = self.drive(steps, None, init=f"() => ({probe_files.source('named_chip')})({json.dumps(CHIP)})")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        chosen, reloaded = data["results"]
        for found in (chosen, reloaded):
            self.assertNotIn("error", found, found)
            self.assertEqual((found["offered"], found["renderer"]), (["auto", "low", "medium", "high", "ultra"], CHIP), found)
            self.assertRegex(found["time"], r"^\d+\.\d ms a frame$")
        self.assertEqual((chosen["opened"], chosen["chosen"]), ({"choice": "auto", "quality": DETECTED}, [{"choice": "low", "quality": "low"}]), chosen)
        self.assertEqual(reloaded["opened"], {"choice": "low", "quality": "low"}, reloaded)
        self.assertEqual(reloaded["chosen"], [{"choice": "high", "quality": "high"}, {"choice": "auto", "quality": DETECTED}], reloaded)


if __name__ == "__main__":
    unittest.main()
