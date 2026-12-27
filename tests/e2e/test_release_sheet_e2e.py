"""Exercise requirement 176: every row of the release card stays on one line with verdict controls of one width,
title, verdict and undo starting at the same x in every row."""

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

import test_match_release_card_e2e as deck

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-176-release-sheet-shots")))
SHEET = """(async () => {@HELPERS@@CARD@@STEPS@
  await screenShown(8000);
  if (!(await until(card, 8000)) || !(await decideAll())) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(500);
  const sheetBody = card().querySelector(".match-body");
  const rows = all("#main .match-decision").map((item) => {
    const line = item.querySelector(":scope > .row");
    const parts = [...line.children].filter((node) => node.getClientRects().length).map((node) => node.getBoundingClientRect());
    const control = item.querySelector(".match-verdict-size");
    const middles = parts.map((rect) => rect.top + rect.height / 2);
    return {card: item.dataset.card, tops: Math.round(Math.max(...middles) - Math.min(...middles)),
      height: Math.round(line.getBoundingClientRect().height), tallest: Math.round(Math.max(...parts.map((rect) => rect.height))),
      width: control ? Math.round(control.getBoundingClientRect().width) : null, full: control ? control.dataset.full : null,
      lefts: [".match-decision-title", ".match-verdict-size, .match-accept-risk", ".match-undecide"].map((selector) => Math.round(item.querySelector(selector).getBoundingClientRect().left)),
      title: card().querySelector(`.match-decision[data-card="${item.dataset.card}"] .match-decision-title`).dataset.full};
  });
  const menu = document.querySelector("#main .match-verdict-menu");
  menu.querySelector("summary").click();
  await sleep(200);
  const entries = all(".menu-box .menu-item", menu).filter((node) => node.getClientRects().length).map((node) => name(node) || text(node));
  menu.open = false;
  return {rows, entries, sheet: sheetBody.scrollWidth > sheetBody.clientWidth + 1, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestReleaseSheet(deck.ReleaseDeck):
    def test_chromium_each_row_is_one_line_with_verdicts_of_one_width_and_the_details_in_the_tooltip(self):
        OUT.mkdir(parents=True, exist_ok=True)
        sizes = ((1920, 1080), (390, 844))
        steps = [{"width": width, "height": height, "url": f"{self.base}?{width}-sheet#tasks/match", "wait": 1500, "shot": str(OUT / f"chromium-{width}-release-sheet.png"),
                  "probe": deck.probe(SHEET)} for width, height in sizes]
        data = self.drive(steps, None, init=deck.INIT)
        (OUT / "chromium-release-sheet.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (width, _), found in zip(sizes, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertGreaterEqual(len(found["rows"]), 3, found)
                for row in found["rows"]:
                    self.assertLessEqual(row["tops"], 4, row)
                    self.assertLessEqual(row["height"], row["tallest"] + 2, row)
                    self.assertIn(row["title"], row["full"], row)
                self.assertEqual(len({row["width"] for row in found["rows"]}), 1, found)
                self.assertEqual(len({tuple(row["lefts"]) for row in found["rows"]}), 1, found)
                self.assertIn("Back to the stack", found["entries"], found)
                self.assertFalse(found["sheet"], found)
                self.assertFalse(found["wide"], found)


if __name__ == "__main__":
    unittest.main()
