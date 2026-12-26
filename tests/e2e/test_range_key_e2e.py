from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-119-shots")))
PROBE = """(async () => {@HELPERS@
  await screenShown(8000);
  const field = await until(() => document.getElementById("rates").dataset.window && document.querySelector("#rates summary.strip-field"), 8000);
  if (!field) {
    return {error: text(document.getElementById("rates")).slice(0, 300)};
  }
  const shown = () => document.getElementById("rates").dataset.window.split(" · ")[0];
  const press = async (key, shiftKey) => {
    document.body.dispatchEvent(new KeyboardEvent("keydown", {key, shiftKey, bubbles: true, cancelable: true}));
    await sleep(400);
    return shown();
  };
  const start = shown();
  const forward = [await press("p", false), await press("p", false), await press("p", false), await press("p", false)];
  const back = await press("P", true);
  const again = await press("p", false);
  const title = document.querySelector("#rates summary.strip-field").title;
  location.hash = "#resources";
  const open = await until(() => document.querySelector("#main .res-metric-open"), 8000);
  if (open && open.getAttribute("aria-pressed") !== "true") {
    open.click();
  }
  await until(() => all('#main .res-metric:not([hidden]) [aria-label="Time range"] button').length, 8000);
  const presets = all('#main .res-metric [aria-label="Time range"] button').map(text);
  return {start, forward, back, again, presets, title, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestRangeKey(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.page_url = f"http://localhost:{self.port}/"

    def step(self, width: int, height: int) -> dict:
        return {"width": width, "height": height, "url": f"{self.page_url}?{width}-range#home", "wait": 1500, "probe": PROBE.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / f"chromium-{width}-range.png")}

    def test_p_and_shift_p_step_the_window_the_chip_names(self):
        data = self.drive([self.step(width, height) for width, height in base.WIDTHS], None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (width, _), found in zip(base.WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["start"], "24 h")
                self.assertEqual(found["forward"], ["7 d", "30 d", "all", "24 h"])
                self.assertEqual((found["back"], found["again"]), ("all", "24 h"))
                self.assertEqual(found["presets"], ["1 h", "6 h", "24 h", "7 d", "30 d", "all"])
                self.assertTrue(found["title"].endswith("· P next window, Shift+P the one before"), found["title"])
                self.assertFalse(found["wide"])


if __name__ == "__main__":
    unittest.main()
