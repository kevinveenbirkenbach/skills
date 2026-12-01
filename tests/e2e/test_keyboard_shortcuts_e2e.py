"""Exercise requirement 107: the cheat sheet opens with ? and filters by typing, g then a letter opens a page, g m typed in a field only types, a tooltip and a menu entry name their key."""

from __future__ import annotations

import os
import shutil
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_workbench_w4_e2e as w4
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", "/tmp/hub-107-shots"))
KEYS = """(async () => {@HELPERS@
  const press = async (target, key, extra = {}) => {
    const event = new KeyboardEvent("keydown", {key, bubbles: true, cancelable: true, ...extra});
    target.dispatchEvent(event);
    await sleep(250);
    return event.defaultPrevented;
  };
  const sheetOpen = () => !document.getElementById("sheet").hidden;
  const paletteOpen = () => !document.getElementById("palette").hidden;
  if (!(await until(() => document.querySelector("#main .res-overview"), 15000))) {
    return {error: text(document.getElementById("main"))};
  }
  if (document.activeElement && document.activeElement !== document.body) {
    document.activeElement.blur();
  }
  const tooltips = {
    overview: document.querySelector("#main .res-overview").title.split(" · ").at(-1),
    reload: document.querySelector('#main .toolbar button[aria-label="Reload"]').title.split(" · ").at(-1),
    tab: document.getElementById("tab-resources").title,
    palette: document.getElementById("palette-open").title,
  };
  const help = {prevented: await press(document.body, "?", {shiftKey: true})};
  await until(sheetOpen, 3000);
  const field = document.querySelector("#sheet .keys-search");
  help.focused = document.activeElement === field;
  help.groups = all("#sheet .keys-group").map((node) => node.dataset.scope);
  help.rows = all("#sheet .keys dt").length;
  field.value = "g m";
  field.dispatchEvent(new Event("input", {bubbles: true}));
  await sleep(150);
  help.filtered = all("#sheet .keys-group:not([hidden])").map((node) => [node.dataset.scope, all("dt", node).map(text), all("dd", node).map(text)]);
  help.typed = {prevented: await press(field, "g"), hash: location.hash};
  await press(field, "Escape");
  help.closed = !sheetOpen();
  await press(document.body, "g");
  await press(document.body, "m");
  const toMatch = location.hash;
  await press(document.body, "/");
  await until(paletteOpen, 3000);
  const input = document.querySelector("#palette input");
  const inField = {focused: document.activeElement === input, g: await press(input, "g"), m: await press(input, "m"), hash: location.hash};
  await press(input, "Escape");
  inField.closed = !paletteOpen();
  await press(document.body, "g");
  await press(document.body, "t");
  const toTasks = location.hash;
  await press(document.body, "g");
  await press(document.body, "r");
  const toResources = location.hash;
  await until(() => document.querySelector("#main .res-overview"), 8000);
  const main = document.getElementById("main");
  main.dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true, clientX: 200, clientY: 200}));
  await until(() => document.querySelector(".ctx-menu:not([hidden])"), 3000);
  const entry = all(".ctx-menu .ctx-item").find((node) => text(node.querySelector(".ctx-label")) === "Keyboard shortcuts");
  const kbd = entry && entry.querySelector(".ctx-key");
  const menu = kbd ? {key: text(kbd), last: entry.lastElementChild === kbd, flush: entry.getBoundingClientRect().right - kbd.getBoundingClientRect().right <= 16, rightOfLabel: kbd.getBoundingClientRect().left >= entry.querySelector(".ctx-label").getBoundingClientRect().right} : null;
  await press(document.activeElement || document.body, "Escape");
  await sleep(400);
  return {tooltips, help, toMatch, inField, toTasks, toResources, menu, wide: document.documentElement.scrollWidth > innerWidth + 1, violations: window.e2eViolations || null};
})()"""


def probe(source: str) -> str:
    return source.replace("@HELPERS@", base.HELPERS)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestKeyboardShortcuts(HubCase):
    drive = base.OrchestratorE2ECase.drive
    sample = w4.TestWorkbenchResources.sample

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = int(time.time())
        self.start = now - now % 60 - w4.ROWS * 60
        folder = self.kept / "resources"
        folder.mkdir()
        (folder / "samples.jsonl").write_text(self.jsonl([self.sample(index) for index in range(w4.ROWS)]), encoding="utf-8")
        (folder / "tokens.jsonl").write_text("", encoding="utf-8")
        self.page_url = f"http://localhost:{self.port}/"

    def test_the_cheat_sheet_g_keys_a_field_a_tooltip_and_a_menu_hint(self):
        for width, height in ((1366, 768), (390, 844)):
            with self.subTest(width=width):
                step = {"width": width, "height": height, "url": f"{self.page_url}?{width}-keys#resources", "wait": 1200, "probe": probe(KEYS), "shot": str(OUT / f"chromium-{width}-keys.png")}
                found = self.drive([step], None, init=w4.GUARD)["results"][0]
                self.assertNotIn("error", found, found)
                self.assertEqual(found["tooltips"], {"overview": "O", "reload": "R", "tab": "Resources · G R or 6", "palette": "Commands · Ctrl+K or /"})
                help = found["help"]
                self.assertTrue(help["prevented"] and help["focused"] and help["closed"], help)
                self.assertEqual(help["groups"][:2], ["general", "stream"])
                self.assertIn("match", help["groups"])
                self.assertEqual(help["groups"][-2:], ["gestures", "marks"])
                self.assertGreater(help["rows"], 60)
                self.assertEqual(help["filtered"], [["general", ["G M"], ["Go to Tasks › Match"]]])
                self.assertEqual(help["typed"], {"prevented": False, "hash": "#resources"})
                self.assertEqual(found["toMatch"], "#tasks/match")
                self.assertEqual(found["inField"], {"focused": True, "g": False, "m": False, "hash": "#tasks/match", "closed": True})
                self.assertRegex(found["toTasks"], r"^#tasks(?:/(?:list|board|rasci|gantt|burn|3d))?$")
                self.assertEqual(found["toResources"], "#resources")
                self.assertEqual(found["menu"], {"key": "?", "last": True, "flush": True, "rightOfLabel": True})
                self.assertFalse(found["wide"])
                self.assertEqual(w4.quiet(found["violations"]), [])


if __name__ == "__main__":
    unittest.main()
