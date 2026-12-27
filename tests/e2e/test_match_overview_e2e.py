from __future__ import annotations

import json
import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_match_focus_e2e as focused

FLOW = """(async () => {@HELPERS@
  const card = () => document.querySelector("#main .match-card.front");
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const stack = () => document.querySelector("#main .match-stack");
  const press = (word, shiftKey = false) => document.body.dispatchEvent(new KeyboardEvent("keydown", {key: word, shiftKey, bubbles: true, cancelable: true}));
  const words = () => text(card().querySelector(".match-page-words"));
  const dots = () => all(".match-dot", card()).map((dot) => dot.dataset.verdict);
  const settle = () => sleep(350);
  const summary = () => card().dataset.summary === "true";
  const found = {};
  document.activeElement.blur();
  press("Enter");
  await settle();
  press("ArrowRight");
  await settle();
  press("ArrowRight");
  await settle();
  found.three = words();
  press("c");
  await settle();
  found.c = summary();
  press("c");
  await settle();
  found.cBack = [summary(), words()];
  press(",");
  await settle();
  found.comma = summary();
  press(",");
  await settle();
  found.commaBack = [summary(), words()];
  press("x");
  await settle();
  found.all = dots();
  press("X", true);
  await settle();
  found.none = dots();
  press("c");
  await settle();
  const sweeps = all(".match-focus-sweeps button", card());
  found.buttons = sweeps.map(name);
  sweeps[0].click();
  await settle();
  found.buttonAll = all(".match-focus-row", card()).map((row) => row.dataset.verdict);
  sweeps[1].click();
  await settle();
  found.buttonNone = all(".match-focus-row", card()).map((row) => row.dataset.verdict);
  found.accept = all(".match-actions .match-accept", stack()).map((button) => button.disabled);
  return found;
})()"""


@unittest.skipUnless(shutil.which("chromium"), "no Chromium")
class TestMatchOverviewKeys(focused.TestMatchFocus):
    test_chromium_pages_through_the_files_judges_them_and_sends_the_reject_at_desktop_and_phone_width = None

    def test_chromium_c_and_comma_jump_to_the_summary_and_back_and_x_judges_every_file(self):
        flow = FLOW.replace("@HELPERS@", base.HELPERS)
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?overview#tasks/match", "wait": 1500, "probe": flow, "shot": str(focused.OUT / "chromium-overview.png")}
        data = self.drive([step], None)
        (focused.OUT / "chromium-overview.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["three"], f"3/7 {focused.FILES[2]}", found)
        self.assertEqual((found["c"], found["cBack"]), (True, [False, f"3/7 {focused.FILES[2]}"]), found)
        self.assertEqual((found["comma"], found["commaBack"]), (True, [False, f"3/7 {focused.FILES[2]}"]), found)
        self.assertEqual(found["all"], ["fine"] * 7 + ["summary"], found)
        self.assertEqual(found["none"], ["open"] * 7 + ["summary"], found)
        self.assertEqual(found["buttons"], ["All fine", "None"], found)
        self.assertEqual(found["buttonAll"], ["fine"] * 7, found)
        self.assertEqual(found["buttonNone"], ["open"] * 7, found)
        self.assertEqual(found["accept"], [True], found)


if __name__ == "__main__":
    unittest.main()
