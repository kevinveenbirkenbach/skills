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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-dock-filter-keys-shots")))
SHIFT_F = """(async () => {@HELPERS@
  await screenShown(8000);
  const shell = await until(() => document.querySelector("#dock-filter #task-filter"), 8000);
  if (!shell) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const chord = () => document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "F", shiftKey: true, bubbles: true, cancelable: true}));
  const before = shell.open;
  chord();
  await sleep(300);
  const opened = shell.open;
  chord();
  await sleep(300);
  return {before, opened, closed: !shell.open, filters: all("#task-filter").length, elsewhere: all('#main [data-shortcut="task-filter"], #page-tools [data-shortcut="task-filter"]').length};
})()"""
VIEW_TOOL = """(async () => {@HELPERS@
  await screenShown(8000);
  const control = () => document.querySelector('[data-shortcut="kanban-running"]');
  if (!(await until(control, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const where = control().closest("#dock-filter") ? "dock" : control().closest("#main") ? "main" : "other";
  const before = control().getAttribute("aria-pressed");
  await pressKey("n");
  await sleep(400);
  return {where, before, after: control() ? control().getAttribute("aria-pressed") : null, copies: all('[data-shortcut="kanban-running"]').length};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestDockFilterKeys(base.OrchestratorE2ECase):
    def run_probe(self, name: str, source: str, route: str) -> dict:
        OUT.mkdir(parents=True, exist_ok=True)
        step = {"width": 1366, "height": 900, "url": f"{self.base}?{name}#{route}", "wait": 1500, "probe": source.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / f"chromium-{name}.png")}
        data = self.drive([step], None)
        (OUT / f"chromium-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        return found

    def test_chromium_shift_f_toggles_the_one_filter_in_the_bottom_dock(self):
        found = self.run_probe("shift-f", SHIFT_F, "tasks/list")
        self.assertFalse(found["before"], found)
        self.assertTrue(found["opened"], found)
        self.assertTrue(found["closed"], found)
        self.assertEqual((found["filters"], found["elsewhere"]), (1, 0), found)

    def test_chromium_a_board_view_tool_key_presses_its_control_in_the_dock_filter(self):
        found = self.run_probe("view-tool", VIEW_TOOL, "tasks/board")
        self.assertEqual(found["where"], "dock", found)
        self.assertEqual(found["copies"], 1, found)
        self.assertIn(found["before"], ("true", "false"), found)
        self.assertNotEqual(found["after"], found["before"], found)


if __name__ == "__main__":
    unittest.main()
