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

HINT = "Source:"
RISE = 22
PLACES = """(async () => {@HELPERS@
  if (!(await until(() => document.querySelector("#main .leaf-pager .leaf-pager-at") && all("#main li.entry").length, 12000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(600);
  const edge = (node) => node.getBoundingClientRect();
  const hint = (node) => [node.dataset.hint, node.getAttribute("title"), node.dataset.fullTitle, node.dataset.tip].find((said) => said && said.startsWith(@HINT@));
  const hinted = all("#main li.entry, #main li.entry *").filter(hint);
  const last = all("#main li.entry").filter((row) => hinted.some((node) => node === row || row.contains(node))).sort((one, two) => edge(two).top - edge(one).top)[0];
  if (!last) {
    return {error: "no entry with the hint", hinted: hinted.length};
  }
  const holder = hinted.find((node) => node === last || last.contains(node));
  const [row, held, at] = [edge(last), edge(holder), edge(document.querySelector("#main .leaf-pager .leaf-pager-at"))];
  const low = Math.round(row.bottom - 6);
  return {hinted: hinted.length, said: hint(holder), on: [Math.round(held.left + Math.min(held.width, 60) / 2), Math.round(held.bottom - Math.min(held.height, 32) / 2)],
    spots: [at.left - 60, (at.left + at.right) / 2, at.right + 60, at.right + 150].map((x) => [Math.round(Math.min(x, row.right - 12)), low]), below: Math.round(edge(document.querySelector("#main .leaf-pager")).top - row.bottom)};
})()"""
RESTED = """(async () => {@HELPERS@
  await sleep(1700);
  const tip = document.getElementById("fulltext");
  const shown = Boolean(tip) && !tip.hidden;
  const [box, at] = [shown ? tip.getBoundingClientRect() : null, document.querySelector("#main .leaf-pager .leaf-pager-at").getBoundingClientRect()];
  const spot = (edge) => [edge.left, edge.top, edge.right, edge.bottom].map(Math.round);
  return {shown, said: shown ? text(tip).slice(0, 60) : "", covers: shown && box.left < at.right && box.right > at.left && box.top < at.bottom && box.bottom > at.top, tip: shown ? spot(box) : null, at: spot(at),
    foot: text(document.querySelector("#main .rows-hint"))};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestRowsHint(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        rows.seed_rows(self, 150, 0)

    def rested(self, size: dict, spots: list[list[int]]) -> list[dict]:
        probe = RESTED.replace("@HELPERS@", base.HELPERS)
        steps = [{**size, "url": f"http://localhost:{self.port}/?hinted{size['width']}#stream", "wait": 2500, "probe": "true", "shot": None}]
        for x, y in spots:
            steps += [{**size, "url": None, "wait": 0, "hover": [8, 8], "probe": "new Promise((resolve) => setTimeout(resolve, 900))", "shot": None},
                      {**size, "url": None, "wait": 0, "hover": [x, y + RISE], "probe": "true", "shot": None},
                      {**size, "url": None, "wait": 0, "hover": [x, y], "probe": probe, "shot": None}]
        data = self.drive(steps, None)
        self.assertEqual(data["errors"], [], data)
        return data["results"][3::3]

    def test_chromium_the_source_hint_shows_on_its_entry_and_never_over_the_page_number(self):
        for width, height in ((1366, 768), (390, 844)):
            size = {"width": width, "height": height}
            with self.subTest(width=width, height=height):
                places = self.drive([{**size, "url": f"http://localhost:{self.port}/?hint{width}#stream", "wait": 1500, "probe": PLACES.replace("@HELPERS@", base.HELPERS).replace("@HINT@", json.dumps(HINT)), "shot": None}], None)
                self.assertEqual(places["errors"], [], places)
                (found,) = places["results"]
                self.assertNotIn("error", found, found)
                self.assertLess(found["below"], 60, found)
                on, *over = self.rested(size, [found["on"], *found["spots"]])
                (base.OUT / f"chromium-rows-hint-{width}.json").write_text(json.dumps({"places": found, "on": on, "over": over}, indent=1), encoding="utf-8")
                self.assertEqual([seen["covers"] for seen in (on, *over)], [False] * (len(over) + 1), (found, on, over))
                self.assertEqual([seen["foot"] for seen in (on, *over)], [found["said"]] * (len(over) + 1), (found, on, over))
                self.assertTrue(found["said"].startswith(HINT), found)


if __name__ == "__main__":
    unittest.main()
