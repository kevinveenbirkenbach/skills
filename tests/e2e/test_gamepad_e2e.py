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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-344-gamepad-shots")))
SIZE = {"width": 1366, "height": 768}
PAD = """() => {
  const buttons = Array.from({length: 17}, () => ({pressed: false, value: 0}));
  window.__pad = {index: 0, id: "stub pad", mapping: "standard", connected: true, axes: [0, 0, 0, 0], buttons};
  window.__l3 = [];
  window.ctxPad = (pad) => {
    if (pad.buttons[10] && pad.buttons[10].pressed) {
      window.__l3.push(pad.index);
    }
  };
  navigator.getGamepads = () => [window.__pad];
}"""
PROBE = """(async () => {@HELPERS@
  const padPress = async (index) => {
    window.__pad.buttons[index] = {pressed: true, value: 1};
    await painted(2);
    window.__pad.buttons[index] = {pressed: false, value: 0};
    await rest();
  };
  const centre = (node) => {
    const box = node.getBoundingClientRect();
    return [box.left + box.width / 2, box.top + box.height / 2];
  };
  const map = await until(() => document.querySelector(".pad-map"), 15000);
  if (!map) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const rows = all(".pad-map dt", map).length;
  map.querySelector(".pad-map-load").click();
  await rest();
  const loaded = {closed: !document.querySelector(".pad-map"), chip: Boolean(document.querySelector('#main .keymap-action[data-action="palette"] .keymap-chip[data-key="pad:Home"][data-profile="true"]')), kept: JSON.parse(localStorage.getItem("kvb-orchestrator.key-profiles")).active};
  const start = document.getElementById("tab-home");
  start.focus();
  const from = centre(start);
  await padPress(15);
  const landed = document.activeElement;
  const to = landed && landed !== document.body ? centre(landed) : null;
  const ring = () => document.querySelector(".ctx-menu.ctx-radial:not([hidden])");
  await padPress(10);
  const l3 = {stub: [...new Set(window.__l3)], ring: Boolean(ring())};
  document.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  await rest();
  const spot = document.querySelector("#main .keymap-label");
  const box = spot.getBoundingClientRect();
  spot.dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true, button: 2, clientX: box.left + 4, clientY: box.top + 4}));
  const menu = await until(() => document.querySelector(".ctx-menu:not([hidden])"), 3000);
  await padPress(1);
  const kept = Boolean(document.querySelector(".ctx-menu:not([hidden])"));
  return {rows, loaded, moved: landed !== start, dx: to ? to[0] - from[0] : null, dy: to ? Math.abs(to[1] - from[1]) : null, landed: landed ? landed.id || landed.className : null,
    l3, menu: Boolean(menu), kept, screen: location.hash};
})()"""
AGAIN = """(async () => {@HELPERS@
  await need("the page of the keys", () => document.querySelector("#main .keymap-label"));
  await rest();
  return {map: Boolean(document.querySelector(".pad-map"))};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestGamepadE2E(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def step(self, probe: str, name: str) -> dict:
        return {**SIZE, "url": f"http://localhost:{self.port}/?{name}#rules/keys", "probe": probe.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / f"chromium-1366-gamepad-{name}.png")}

    def test_chromium_greets_a_stubbed_pad_once_moves_the_focus_right_and_feeds_ctx_pad(self):
        OUT.mkdir(parents=True, exist_ok=True)
        data = self.drive([self.step(PROBE, "first"), self.step(AGAIN, "again")], self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"), PAD)
        (OUT / "chromium-1366-gamepad.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        first, again = data["results"]
        self.assertNotIn("error", first, first)
        self.assertGreater(first["rows"], 10)
        self.assertEqual(first["loaded"], {"closed": True, "chip": True, "kept": ["standard", "left", "right", "xbox360"]})
        self.assertTrue(first["moved"], first)
        self.assertGreater(first["dx"], 0, first)
        self.assertLessEqual(first["dy"], 2 * first["dx"], first)
        self.assertEqual(first["screen"], "#rules/keys")
        self.assertTrue(first["l3"]["stub"] == [0] or first["l3"]["ring"], first["l3"])
        self.assertEqual((first["menu"], first["kept"]), (True, True))
        self.assertEqual(again["map"], False)


if __name__ == "__main__":
    unittest.main()
