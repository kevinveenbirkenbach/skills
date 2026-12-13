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
import test_home_dashboard_e2e as dash
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-home-bar-shots")))
KEYS = ["panel:stream", "panel:tasks/list", "panel:radio-log"]
LOOK = """
  const look = (key) => {
    const node = tile(key);
    const head = node.querySelector(".home-head");
    const style = getComputedStyle(head);
    const shown = [...head.children].filter((child) => child.getClientRects().length && getComputedStyle(child).display !== "none");
    return {
      key, bar: node.classList.contains("bar"), opacity: style.opacity, events: style.pointerEvents, tip: head.getAttribute("data-tip"), name: node.getAttribute("aria-label"),
      title: getComputedStyle(node.querySelector(".home-title")).display !== "none", icons: shown.map((child) => child.getAttribute("aria-label") || child.className),
      top: Math.round(node.querySelector(".home-body").getBoundingClientRect().top - node.getBoundingClientRect().top),
      right: Math.round(node.getBoundingClientRect().right - head.getBoundingClientRect().right),
    };
  };
"""
SEED = """(async () => {
  await ViewStore.update("home.bar", () => ({}));
  await ViewStore.update("home.pins", () => @KEYS@.map((key) => ({kind: "panel", id: key.slice(6), w: 4, h: 3})));
  return true;
})()"""
REST = """(async () => {@HELPERS@@HOME@@LOOK@
  await go("home");
  await until(() => @KEYS@.every((key) => tile(key)), 8000);
  await sleep(600);
  const box = tile(@KEYS@[0]).getBoundingClientRect();
  return {looks: @KEYS@.map(look), at: [Math.round(box.left + box.width / 2), Math.round(box.top + box.height / 2)]};
})()"""
HOVERED = """(async () => {@HELPERS@@HOME@@LOOK@
  await sleep(300);
  return {looks: @KEYS@.map(look)};
})()"""
FOCUSED = """(async () => {@HELPERS@@HOME@@LOOK@
  window.focus();
  await until(() => document.hasFocus(), 2000);
  tile(@KEYS@[1]).focus();
  await sleep(400);
  return {looks: @KEYS@.map(look)};
})()"""
KEPT = """(async () => {@HELPERS@@HOME@@LOOK@
  const node = tile(@KEYS@[0]);
  const box = node.getBoundingClientRect();
  node.dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true, button: 2, clientX: box.left + 20, clientY: box.top + 40}));
  const item = await until(() => all(".ctx-menu [role=menuitem]").find((one) => text(one.querySelector(".ctx-label")) === "Show title bar"), 4000);
  item.click();
  await until(() => tile(@KEYS@[0]).classList.contains("bar"), 4000);
  await sleep(400);
  return {looks: @KEYS@.map(look), stored: ViewStore.get("home.bar")};
})()"""
RELOADED = """(async () => {@HELPERS@@HOME@@LOOK@
  await screenShown(8000);
  await until(() => @KEYS@.every((key) => tile(key)), 8000);
  await sleep(600);
  return {looks: @KEYS@.map(look)};
})()"""
ICONS = ["Move", "Open", "Unpin"]


def probe(template: str) -> str:
    fills = {"@HELPERS@": base.HELPERS, "@HOME@": dash.HOME, "@LOOK@": LOOK, "@KEYS@": json.dumps(KEYS)}
    for key, value in fills.items():
        template = template.replace(key, value)
    return template


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestHomeBar(HubCase):
    seed = base.OrchestratorE2ECase.seed
    subagents = base.OrchestratorE2ECase.subagents
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.seed()

    def hidden(self, look: dict) -> None:
        self.assertEqual((look["bar"], look["opacity"], look["events"], look["title"]), (False, "0", "none", False), look)

    def floating(self, look: dict) -> None:
        self.assertEqual((look["bar"], look["opacity"], look["events"], look["title"]), (False, "1", "auto", False), look)
        self.assertEqual([icon for icon in look["icons"] if icon in ICONS], ICONS, look)
        self.assertTrue(all("funnel" in icon or "home-slot" in icon for icon in look["icons"] if icon not in ICONS), look)
        self.assertLessEqual(look["right"], 8, look)

    def run_browser(self, browser: str, driver: str, binary: str) -> None:
        width, height = 1440, 900
        page = f"{self.base}?{browser}"
        first = self.drive([
            {"width": width, "height": height, "url": f"{page}-seed#stream", "wait": 900, "probe": probe(SEED), "shot": None},
            {"width": width, "height": height, "url": f"{page}-rest#home", "wait": 1500, "probe": probe(REST), "shot": str(OUT / f"{browser}-rest.png")},
        ], None, driver, binary)
        self.assertEqual([error for error in first["errors"] if "/favicon.ico" not in error], [])
        rest = first["results"][1]
        for look in rest["looks"]:
            with self.subTest(state="rest", key=look["key"]):
                self.hidden(look)
                self.assertTrue(look["name"].startswith(look["tip"]), look)
                self.assertLessEqual(look["top"], 2, look)
        second = self.drive([
            {"width": width, "height": height, "url": f"{page}-hover#home", "wait": 1500, "probe": probe(REST), "shot": None},
            {"width": width, "height": height, "url": None, "wait": 0, "hover": rest["at"], "probe": probe(HOVERED), "shot": str(OUT / f"{browser}-hover.png")},
            {"width": width, "height": height, "url": None, "wait": 0, "hover": [2, 2], "probe": probe(FOCUSED), "shot": str(OUT / f"{browser}-focus.png")},
            {"width": width, "height": height, "url": None, "wait": 0, "probe": probe(KEPT), "shot": str(OUT / f"{browser}-kept.png")},
            {"width": width, "height": height, "url": f"{page}-reload#home", "wait": 1500, "probe": probe(RELOADED), "shot": None},
        ], None, driver, binary)
        self.assertEqual([error for error in second["errors"] if "/favicon.ico" not in error], [])
        _, hovered, focused, kept, reloaded = second["results"]
        self.floating(hovered["looks"][0])
        for look in hovered["looks"][1:]:
            self.hidden(look)
        self.floating(focused["looks"][1])
        self.hidden(focused["looks"][2])
        self.assertEqual(kept["stored"], {KEYS[0]: True})
        for found in (kept, reloaded):
            barred, *others = found["looks"]
            self.assertEqual((barred["bar"], barred["opacity"], barred["title"], barred["tip"]), (True, "1", True, None), barred)
            for look in others:
                self.assertFalse(look["bar"], look)

    def test_chromium_hides_the_bar_shows_the_icons_on_hover_and_focus_and_keeps_a_bar_per_tile(self):
        self.run_browser("chromium", "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))

    def test_firefox_hides_the_bar_shows_the_icons_on_hover_and_focus_and_keeps_a_bar_per_tile(self):
        self.run_browser("firefox", "bidi.mjs", os.environ.get("FIREFOX", "firefox"))


if __name__ == "__main__":
    unittest.main()
