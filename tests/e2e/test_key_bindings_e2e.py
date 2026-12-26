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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-254-keys-shots")))
SIZE = {"width": 1366, "height": 768}
PAD = """() => {
  const buttons = Array.from({length: 17}, () => ({pressed: false, value: 0}));
  window.__pad = {index: 0, id: "stub pad", mapping: "standard", connected: true, axes: [0, 0, 0, 0], buttons};
  window.ctxPad = window.ctxPad || (() => null);
  navigator.getGamepads = () => [window.__pad];
}"""
KIT = """@HELPERS@
  const row = (id) => document.querySelector(`#main .keymap-action[data-action="${id}"]`);
  const chips = async (id) => {
    const found = await untilPaged(() => row(id), 15000);
    return found ? all(".keymap-chip", found).map((chip) => chip.dataset.key) : null;
  };
  const note = () => text(document.querySelector("#main .keymap-note"));
  const press = (key, mods = {}) => document.body.dispatchEvent(new KeyboardEvent("keydown", {key, bubbles: true, cancelable: true, ...mods}));
  const record = async (id, key, mods) => {
    (await untilPaged(() => row(id), 15000)).querySelector(".keymap-add").click();
    await sleep(150);
    press(key, mods);
    await sleep(600);
  };
  const stored = async () => (await (await fetch("/api/view", {cache: "no-store"})).json()).keys.bindings;
  const padPress = async (index, hold) => {
    window.__pad.buttons[index] = {pressed: true, value: 1};
    await sleep(hold);
    window.__pad.buttons[index] = {pressed: false, value: 0};
    await sleep(300);
  };"""
ADD = """(async () => {@KIT@
  if (!(await untilPaged(() => row("go-resources"), 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const actions = await pagedAll(() => all("#main .keymap-action[data-action]").map((node) => node.dataset.action));
  const listed = ["go-home", "palette", "match-accept", "go-leaks", "view-rules-keys", "view-tasks-board"].map((id) => actions.includes(id));
  await record("go-resources", "(", {ctrlKey: true, shiftKey: true});
  const added = await chips("go-resources");
  await record("go-resources", "1");
  const clash = {note: note(), refused: document.querySelector("#main .keymap-note").dataset.refused, chips: await chips("go-resources"), move: Boolean(document.querySelector("#main .keymap-move"))};
  await sleep(500);
  const saved = await stored();
  location.hash = "#home";
  await until(() => document.querySelector("#main") && location.hash === "#home", 4000);
  await sleep(800);
  press("(", {ctrlKey: true, shiftKey: true});
  const ran = await until(() => location.hash === "#resources", 3000);
  location.hash = "#home";
  await sleep(800);
  press("6");
  const kept = await until(() => location.hash === "#resources", 3000);
  return {listed, added, clash, saved, ran: Boolean(ran), kept: Boolean(kept)};
})()"""
RELOADED = """(async () => {@KIT@
  if (!(await untilPaged(() => row("go-resources"), 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const keys = await chips("go-resources");
  const pads = await chips("palette");
  press("?", {shiftKey: true});
  const sheet = await until(() => all("#sheet dd").find((node) => text(node) === "Go to Resources"), 3000);
  const shown = sheet ? text(sheet.previousElementSibling) : null;
  press("Escape");
  await sleep(300);
  const tab = document.getElementById("tab-resources");
  return {keys, pads, shown, tip: tab ? tab.getAttribute("data-tip") || tab.getAttribute("title") : null};
})()"""
GAMEPAD = """(async () => {@KIT@
  if (!(await until(() => row("palette"), 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  (await untilPaged(() => row("palette"), 15000)).querySelector(".keymap-add").click();
  await sleep(200);
  await padPress(0, 200);
  const recorded = await chips("palette");
  const local = JSON.parse(localStorage.getItem("kvb-orchestrator.pad-bindings") || "null");
  const synced = (await stored()).palette || null;
  location.hash = "#home";
  await sleep(1200);
  const palette = document.getElementById("palette");
  let flips = 0;
  const watch = new MutationObserver((changes) => {
    flips += changes.filter((one) => one.attributeName === "hidden").length;
  });
  watch.observe(palette, {attributes: true});
  await padPress(0, 700);
  watch.disconnect();
  return {recorded, local, synced, flips, open: !palette.hidden};
})()"""
SECOND = """(async () => {@KIT@
  if (!(await untilPaged(() => row("go-resources"), 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  return {keys: await chips("go-resources"), pads: await chips("palette"), local: localStorage.getItem("kvb-orchestrator.pad-bindings")};
})()"""
RESET = """(async () => {@KIT@
  if (!(await untilPaged(() => row("go-resources"), 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await record("go-home", "F9");
  const before = [await chips("go-resources"), await chips("go-home")];
  (await untilPaged(() => row("go-resources"), 15000)).querySelector(".keymap-reset").click();
  await sleep(800);
  const one = [await chips("go-resources"), await chips("go-home"), await stored()];
  document.querySelector("#main .keymap-reset-all").click();
  await sleep(800);
  return {before, one, all: [await chips("go-resources"), await chips("go-home"), await stored()]};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestKeyBindingsE2E(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def step(self, probe: str, name: str) -> dict:
        kit = KIT.replace("@HELPERS@", base.HELPERS)
        return {**SIZE, "url": f"http://localhost:{self.port}/?{name}#rules/keys", "wait": 2500, "probe": probe.replace("@KIT@", kit), "shot": str(OUT / f"chromium-1366-keys-{name}.png")}

    def run_browser(self, steps: list[dict], name: str, init: str | None = None) -> list[dict]:
        data = self.drive(steps, self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"), init)
        (OUT / f"chromium-1366-keys-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for result in data["results"]:
            self.assertNotIn("error", result, result)
        return data["results"]

    def test_chromium_adds_uses_refuses_and_resets_key_bindings_and_a_pad_button_presses_once(self):
        OUT.mkdir(parents=True, exist_ok=True)
        added, reloaded, pad = self.run_browser([self.step(ADD, "add"), self.step(RELOADED, "reload"), self.step(GAMEPAD, "pad")], "first", PAD)
        self.assertEqual(added["listed"], [True] * 6)
        self.assertEqual(added["added"], ["g r", "6", "Ctrl+("])
        self.assertEqual(added["clash"]["chips"], ["g r", "6", "Ctrl+("])
        self.assertIn("Go to Home", added["clash"]["note"])
        self.assertEqual((added["clash"]["refused"], added["clash"]["move"]), ("true", True))
        self.assertEqual(added["saved"], {"go-resources": ["g r", "6", "Ctrl+("]})
        self.assertEqual((added["ran"], added["kept"]), (True, True))
        self.assertEqual(reloaded["keys"], ["g r", "6", "Ctrl+("])
        self.assertEqual(reloaded["shown"], "G R or 6 or Ctrl+(")
        self.assertIn("Ctrl+(", reloaded["tip"])
        self.assertEqual(pad["recorded"], ["Ctrl+k", "/", "pad:A"])
        self.assertEqual((pad["local"], pad["synced"]), ({"palette": ["pad:A"]}, None))
        self.assertEqual((pad["flips"], pad["open"]), (1, True))

        second = self.run_browser([self.step(SECOND, "second")], "second")[0]
        self.assertEqual((second["keys"], second["pads"], second["local"]), (["g r", "6", "Ctrl+("], ["Ctrl+k", "/"], None))

        reset = self.run_browser([self.step(RESET, "reset")], "reset")[0]
        self.assertEqual(reset["before"], [["g r", "6", "Ctrl+("], ["g h", "1", "F9"]])
        resources, home, stored = reset["one"]
        self.assertEqual((resources, home, stored), (["g r", "6"], ["g h", "1", "F9"], {"go-home": ["g h", "1", "F9"]}))
        self.assertEqual(reset["all"], [["g r", "6"], ["g h", "1"], {}])


if __name__ == "__main__":
    unittest.main()
