from __future__ import annotations

import json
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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-252-shots")))
WIDTHS = ((1366, 768), (390, 844))
TOP = """(async () => {@HELPERS@
  const page = await until(() => location.hash === "#radio" && document.querySelector("#main .radio-page"), 8000);
  if (!page) {
    return {error: "no Radio tab", hash: location.hash};
  }
  await sleep(600);
  const top = document.querySelector("header.top");
  const avatar = document.getElementById("operator-avatar").getBoundingClientRect();
  const [speak, history] = [...page.children];
  const look = getComputedStyle(page);
  return {
    hash: location.hash, last: top.lastElementChild.id,
    padded: innerWidth - avatar.right <= parseFloat(getComputedStyle(top).paddingRight) + 1,
    tabs: all("#tabs .tab-button").map(name), current: document.getElementById("tab-radio").getAttribute("aria-current"),
    gone: ["radio-open", "radio-spot", "spot-host"].filter((id) => document.getElementById(id)), subtabs: all(".subtabs").length,
    cards: [speak, history].map((node) => node && node.getAttribute("aria-label")),
    full: speak.getBoundingClientRect().width >= page.getBoundingClientRect().width - 2, below: history.getBoundingClientRect().top >= speak.getBoundingClientRect().bottom - 1,
    heads: all("#main :is(h1, h2, h3, .box-title)").filter((node) => text(node) === "Radio").length,
    frame: [look.borderTopStyle, Boolean(page.closest(".box, .card"))],
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""
DEVICE = """(async () => {@HELPERS@
  const menu = await until(() => document.querySelector("#page-tools details.radio-device-menu"), 8000);
  if (!menu) {
    return {error: "no device menu in the Radio toolbar"};
  }
  menu.querySelector("summary").click();
  await sleep(500);
  const box = menu.querySelector(".radio-device-box");
  const edge = box.getBoundingClientRect();
  return {
    open: menu.open, button: name(menu.querySelector("summary")),
    inside: edge.left >= 0 && edge.top >= 0 && edge.right <= innerWidth && edge.bottom <= innerHeight,
    face: Boolean(box.querySelector(".radio-face")), stations: Boolean(box.querySelector("details.radio-station")),
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestTopBarAndRadioTab(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.claim("s1", "Skills")
        self.snapshot()
        self.page_url = f"http://localhost:{self.port}/"

    def test_chromium_lands_the_old_radio_hash_on_the_radio_tab_with_speak_over_history_and_the_device_menu_inside_the_window(self):
        steps = []
        for width, height in WIDTHS:
            steps += [
                {"width": width, "height": height, "url": f"{self.page_url}?{width}-radio#stream/radio", "wait": 1500, "probe": TOP.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / f"chromium-{width}-radio-tab.png")},
                {"width": width, "height": height, "url": None, "wait": 0, "probe": DEVICE.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / f"chromium-{width}-radio-device.png")},
            ]
        data = self.drive(steps, None)
        (OUT / "chromium-252.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        results = iter(data["results"])
        for width, _ in WIDTHS:
            top, device = next(results), next(results)
            with self.subTest(width=width, part="top bar"):
                self.assertNotIn("error", top, top)
                self.assertEqual((top["hash"], top["last"], top["padded"]), ("#radio", "operator-avatar", True), top)
                self.assertEqual((top["tabs"], top["current"], top["gone"], top["subtabs"]), (base.TABS, "page", [], 0), top)
            with self.subTest(width=width, part="radio tab"):
                self.assertEqual((top["cards"], top["full"], top["below"]), (["Speak", "Radio log"], True, True), top)
                self.assertEqual((top["heads"], top["frame"], top["wide"]), (0, ["none", False], False), top)
            with self.subTest(width=width, part="device menu"):
                self.assertNotIn("error", device, device)
                self.assertEqual(device, {"open": True, "button": "Device", "inside": True, "face": True, "stations": True, "wide": False})


if __name__ == "__main__":
    unittest.main()
