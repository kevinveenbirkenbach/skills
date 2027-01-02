from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_e2e_browser import needs_chromium, shots
from kvb_orchestrator import settings
from test_circles_channels_e2e import SIZES

OUT = shots("hub-445-shots")
LOOK = """(async () => {
  PAGE_HELPERS;
  const embedded = JSON.parse(document.getElementById("state").textContent).settings;
  const mode = await until(() => document.documentElement.dataset.mode === "WANTED" && "WANTED", 4000);
  return {embedded: [embedded.latitude, embedded.longitude], mode, location: "geolocation" in navigator, allowed: document.featurePolicy.allowedFeatures().includes("geolocation")};
})()"""


@needs_chromium
class TestPagePlace(base.OrchestratorE2ECase):
    def longitude(self, hour: int) -> float:
        """Returns:
            Where the sun stands as at that hour now, on the equator.
        """
        now = time.gmtime()
        return ((hour - now.tm_hour - now.tm_min / 60) * 15 + 540) % 360 - 180

    def test_the_sky_follows_the_place_the_page_reads_after_its_start(self):
        OUT.mkdir(parents=True, exist_ok=True)
        for wanted, hour in (("light", 12), ("dark", 0)):
            now = self.httpd.hub.settings.get()
            self.httpd.hub.settings.put({**settings.SETTINGS, "theme": "sky", "latitude": 1.5, "longitude": round(self.longitude(hour), 3)}, now)
            for size in SIZES:
                with self.subTest(wanted=wanted, width=size[0]):
                    step = {"url": f"http://localhost:{self.port}/?{wanted}{size[0]}#home", "width": size[0], "height": size[1], "probe": LOOK.replace("PAGE_HELPERS;", base.HELPERS).replace("WANTED", wanted), "shot": str(OUT / f"chromium-{size[0]}-place-{wanted}.png")}
                    data = self.drive([step], None)
                    self.assertEqual(data["errors"], [])
                    self.assertEqual(data["results"], [{"embedded": [None, None], "mode": wanted, "location": False, "allowed": False}])


if __name__ == "__main__":
    unittest.main()
