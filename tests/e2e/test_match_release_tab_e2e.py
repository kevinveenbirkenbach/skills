from __future__ import annotations

import json
import os
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import test_match_release_card_e2e as released
from kvb_orchestrator import batches

TAB = """(async () => {@HELPERS@@CARD@@STEPS@
  await screenShown(8000);
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(300);
  if (!(await decideAll())) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const press = (word, shiftKey = false) => document.body.dispatchEvent(new KeyboardEvent("keydown", {key: word, shiftKey, bubbles: true, cancelable: true}));
  const manual = () => all("#main .match-release-card .match-decision[data-manual='true']").map((row) => row.dataset.card);
  const focused = () => all("#main .match-release-card .match-decision[data-focused='true']").map((row) => row.dataset.card);
  const found = {manual: manual(), submits: window.e2eSubmits.length};
  found.forward = [];
  for (let step = 0; step < 4; step += 1) {
    press("Tab");
    await sleep(150);
    found.forward.push(focused());
  }
  found.back = [];
  for (let step = 0; step < 2; step += 1) {
    press("Tab", true);
    await sleep(150);
    found.back.push(focused());
  }
  found.released = window.e2eSubmits.length;
  found.releasing = releasing();
  found.pressedBefore = all("#main .match-accept-risk").map((node) => node.getAttribute("aria-pressed"));
  const target = focused()[0];
  press(" ");
  await sleep(300);
  found.pressedAfter = all("#main .match-decision .match-accept-risk").map((node) => [node.closest(".match-decision").dataset.card, node.getAttribute("aria-pressed")]);
  found.target = target;
  found.submitsAfter = window.e2eSubmits.length;
  return found;
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchReleaseTab(released.ReleaseDeck):
    def setUp(self):
        super().setUp()
        self.reds = [self.red]
        for name in ("second", "third"):
            diff = [{"path": f"src/{name}.py", "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": "@@ -1,1 +1,2 @@\n line 1\n+red line", "note": ""}]
            arguments = {**self.arguments(f"feat: red gate {name}", "", self.page(f"feature-{name}.html", "<!doctype html><title>p</title>")), "worktree": f"/repo/.worktrees/feature/{name}", "branch": f"feature/{name}", "agent": "Stage", "diff": diff, "gate": "fail"}
            result = self.tool("review_request", arguments)
            self.assertFalse(result["isError"], result)
            self.reds.append(result["structuredContent"]["id"])

    def test_chromium_tab_walks_the_rows_that_need_a_manual_release_wraps_releases_nothing_and_space_runs_the_main_action(self):
        step = {"width": 1920, "height": 1080, "url": f"{self.base}?release-tab#tasks/match", "wait": 1500, "shot": str(released.OUT / "chromium-release-tab.png"),
                "probe": released.probe(TAB, commit=f"review:{self.commit}")}
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive([step], self.authenticator(), init=released.INIT)
        (released.OUT / "chromium-release-tab.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        rows = found["manual"]
        self.assertEqual(sorted(rows), sorted(f"review:{red}" for red in self.reds), found)
        self.assertEqual(found["forward"], [[rows[0]], [rows[1]], [rows[2]], [rows[0]]], found)
        self.assertEqual(found["back"], [[rows[2]], [rows[1]]], found)
        self.assertEqual((found["released"], found["releasing"]), (found["submits"], True), found)
        self.assertEqual(found["pressedBefore"], ["false"] * 3, found)
        self.assertEqual(found["target"], rows[1], found)
        self.assertEqual(sorted(found["pressedAfter"]), sorted([row, "true" if row == rows[1] else "false"] for row in rows), found)
        self.assertEqual(found["submitsAfter"], found["submits"], found)


if __name__ == "__main__":
    unittest.main()
