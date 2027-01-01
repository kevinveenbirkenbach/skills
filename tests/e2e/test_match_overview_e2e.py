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
from _probe_files import filed

FLOW = """(async () => {@HELPERS@
  const card = () => document.querySelector("#main .match-card.front");
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const stack = () => document.querySelector("#main .match-stack");
  const press = (word, shiftKey = false) => document.body.dispatchEvent(new KeyboardEvent("keydown", {key: word, shiftKey, bubbles: true, cancelable: true}));
  const words = () => text(card().querySelector(".match-page-words"));
  const dots = () => all(".match-dot", card()).map((dot) => dot.dataset.verdict);
  const settle = () => rest();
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
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?overview#tasks/match", "probe": flow, "shot": str(focused.OUT / "chromium-overview.png")}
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

    def test_chromium_after_x_a_file_never_opened_keeps_accept_disabled_and_named_until_it_is_opened(self):
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?unopened#tasks/match", "probe": filed("unopened_after_x"), "shot": str(focused.OUT / "chromium-unopened.png")}
        found = self.drive([step], None)["results"][0]
        self.assertNotIn("error", found, found)
        *opened, last = focused.FILES
        self.assertEqual(found["files"], len(focused.FILES), found)
        self.assertEqual(found["swept"]["verdicts"], ["fine"] * len(focused.FILES) + ["summary"], found)
        self.assertEqual((found["swept"]["disabled"], found["swept"]["label"]), (True, "Accept: 1 unseen"), found)
        self.assertIn(last, found["swept"]["tip"], found)
        self.assertEqual([path for path in opened if path in found["swept"]["tip"]], [], found)
        self.assertFalse(found["opened"]["disabled"], found)


if __name__ == "__main__":
    unittest.main()
