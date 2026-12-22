from __future__ import annotations

import json
import os
import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import hub_e2e_rows as rows

EDGE = 16
LEAD = 48
LOOK = """(async () => {@HELPERS@@ROWS@
  if (!(await until(() => all("#main .rows-box [data-stop]").length > 1, 12000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const found = {};
  for (const view of @VIEWS@) {
    if (!(await rowView(view))) {
      return {error: `no view ${view}`};
    }
    await sleep(700);
    await rewound(footPager);
    found[view] = {...boxEdges(), frame: rowsBox().dataset.frame, pressed: all("#page-tools .row-switch [aria-pressed=true]").map((node) => node.dataset.view), stops: all("#main [data-stop]").length,
      marked: all("#main .row-wait, #main .rows-mark.waiting").length};
    if (@KEYS@) {
      found[view].keys = [...await viewKeys(view)].sort();
    }
  }
  return found;
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestRowsSixViews(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        rows.seed_rows(self, 150, 150)

    def looked(self, name: str, sizes: tuple[tuple[int, int], ...], keys: bool) -> list[tuple[int, int, dict]]:
        route, _ = rows.PAGES[name]
        probe = LOOK.replace("@HELPERS@", base.HELPERS).replace("@ROWS@", rows.ROWS_JS).replace("@VIEWS@", json.dumps(rows.VIEWS)).replace("@KEYS@", json.dumps(keys))
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?six{width}{route}", "wait": 1500, "probe": probe, "shot": self.shot(f"{width}-rows-six-{name}")} for width, height in sizes]
        data = self.drive(steps, None)
        (base.OUT / f"chromium-rows-six-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [], data)
        return [(width, height, found) for (width, height), found in zip(sizes, data["results"], strict=True)]

    def test_chromium_every_view_reaches_the_bottom_bar_and_nothing_scrolls(self):
        for name in rows.PAGES:
            for width, height, found in self.looked(name, rows.SIZES, False):
                self.assertNotIn("error", found, found)
                for view in rows.VIEWS:
                    with self.subTest(page=name, width=width, height=height, view=view):
                        seen = found[view]
                        self.assertEqual(seen["pressed"], [view], seen)
                        self.assertEqual(seen["frame"], "lines" if view == "split" and width < 900 else view, seen)
                        self.assertTrue(0 <= seen["gap"] <= EDGE, seen)
                        self.assertTrue(0 <= seen["top"] <= LEAD, seen)
                        self.assertEqual(seen["scrolls"], [], seen)
                        self.assertTrue(seen["inside"], seen)
                        self.assertFalse(seen["wide"], seen)
                        self.assertGreater(seen["stops"], 0, seen)

    def test_chromium_the_six_views_hold_the_same_entries_and_mark_the_waiting_ones(self):
        for name in rows.PAGES:
            ((_, _, found),) = self.looked(name, ((1366, 768),), True)
            self.assertNotIn("error", found, found)
            lines = found["lines"]["keys"]
            self.assertGreaterEqual(len(lines), 100, found["lines"])
            for view in rows.VIEWS:
                with self.subTest(page=name, view=view):
                    self.assertEqual(found[view]["keys"], lines)
                    if name == "stream":
                        self.assertGreater(found[view]["marked"], 0, found[view])


if __name__ == "__main__":
    unittest.main()
