"""Requirement 516: a broken layout is stopped, repaired and passes, seen by a real browser."""

from __future__ import annotations

import base64
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from _design_support import CAMERA, DesignCase, answer
from _page_kit import PageCase, probe
from hub_e2e_browser import CHROMIUM, needs_chromium

BROWSER = CAMERA.with_name("browser.py")
PAGE, STYLE = "shop/index.html", "shop/look.css"
FINE = "body { margin: 0; } .pay, .back { height: 100px; width: 200px; } .pay { background: #c00000; } .back { background: #0000c0; }\n"
BROKEN = f"{FINE}.back {{ margin-top: -100px; }}\n"
MOVED = f"{FINE}.back {{ margin-top: 10px; }}\n"
SHOP = '<!doctype html><title>Shop</title><link rel="stylesheet" href="look.css"><div class="pay"></div><div class="back"></div>\n'
PAY = "192,0,0"


@needs_chromium
class TestABrokenLayout(DesignCase, PageCase):
    def setUp(self):
        super().setUp()
        self.base = self.commit({PAGE: SHOP, STYLE: FINE})

    def looked(self, picture: Path) -> dict:
        """Returns:
            What the stand-in reader answers: a page whose pay button nobody
            can see is out of order.
        """
        sheet = self.root / "sheet.html"
        sheet.write_text(f'<!doctype html><title>Picture</title><img src="data:image/png;base64,{base64.b64encode(picture.read_bytes()).decode()}">', encoding="utf-8")
        colours = self.walk([{"width": 800, "height": 600, "url": sheet.as_uri(), "probe": probe("picture_colours")}])[0]
        if PAY in colours:
            return answer(90)
        return answer(70, order={"mark": 20, "place": "top left", "sentence": "At the top left the blue box lies over the button to pay."})

    def round(self, style: str) -> dict:
        """Args:
            style: what the page looks like after the change.

        Returns:
            The report once each picture was taken and read.
        """
        self.commit({STYLE: style})
        for state in ("before", "after"):
            self.ok("take", "--state", state, "--", sys.executable, "-I", str(BROWSER), str(HERE / "cdp.mjs"), CHROMIUM)
        wanted = self.sets()
        if wanted:
            self.record({digest: self.looked(folder / "wide-light.png") for digest, folder in wanted.items()})
        return self.report()

    def test_it_is_stopped_then_repaired_and_passes(self):
        stopped = self.round(BROKEN)
        self.assertIsNone(stopped["problem"])
        self.assertEqual({(one["path"], one["severity"]) for one in stopped["findings"]}, {(STYLE, "high")})
        self.assertIn("lies over the button to pay", stopped["findings"][0]["message"])
        self.assertEqual(self.round(MOVED), {"findings": [], "problem": None, "skipped": None})
