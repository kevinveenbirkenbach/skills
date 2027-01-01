from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import _probe_files as probe_files
import hub_e2e_kit as base
import hub_e2e_rows as rows
from hub_e2e_browser import needs_chromium

FIT = 0.5
EDGE = 16
LEAD = 48
FIXED = 15
FILL = """(async () => {@HELPERS@
  const shownRows = () => all("#main @ROW@");
  if (!(await until(() => shownRows().length > 1, 12000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await rest();@BEFORE@
  const edge = (node) => node.getBoundingClientRect();
  const dock = edge(document.getElementById("dock"));
  const head = edge(document.querySelector(".head")).bottom;
  const scrolling = (node) => node.scrollHeight > node.clientHeight + 1 && (node === document.scrollingElement || ["auto", "scroll"].includes(getComputedStyle(node).overflowY));
  const look = () => {
    const shown = shownRows().map(edge);
    const pager = document.querySelector("#main .leaf-pager");
    const box = pager ? pager.closest(".card") : null;
    const foot = pager && pager.parentNode !== box ? pager.parentNode : pager;
    const heights = shown.map((rect) => rect.height).sort((a, b) => a - b);
    return {count: shown.length, at: pager ? text(pager.querySelector(".leaf-pager-at")) : null,
      gap: box ? dock.top - edge(box).bottom : null, lead: box ? edge(box).top - head : null, low: box ? edge(box).bottom - edge(pager).bottom : null,
      room: foot ? edge(foot).top - shown[shown.length - 1].bottom : null, line: heights[Math.floor(heights.length / 2)],
      inside: shown.every((rect) => rect.top >= head - 1 && rect.bottom <= dock.top + 1),
      scrolls: [document.scrollingElement, ...all("#main, #main *")].filter(scrolling).map((node) => node.id || String(node.className)).slice(0, 5)};
  };
  const turn = () => document.querySelector('#main .leaf-pager .leaf-pager-turn[aria-label="Next page"]:not(:disabled)');
  const pages = [look()];
  for (let left = 80; left > 0 && turn(); left -= 1) {
    turn().click();
    await rest();
    if (pages.length < 2) {
      pages.push(look());
    }
  }
  await rest();
  return {first: pages[0], second: pages[1] || null, last: look(), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@needs_chromium
class TestRowsFillHeight(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        rows.seed_rows(self, 150, 150)

    def found(self, name: str, sizes: tuple[tuple[int, int], ...], before: str) -> list[tuple[int, int, dict]]:
        route, row = rows.PAGES[name]
        probe = FILL.replace("@HELPERS@", base.HELPERS).replace("@ROW@", row).replace("@BEFORE@", before)
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?fill{width}x{height}{route}", "probe": probe, "shot": self.shot(f"{width}-{height}-rows-fill-{name}")} for width, height in sizes]
        data = self.drive(steps, None)
        (base.OUT / f"chromium-rows-fill-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [], data)
        return [(width, height, found) for (width, height), found in zip(sizes, data["results"], strict=True)]

    def test_chromium_the_start_view_holds_at_least_30_entries_at_1920x1310_and_14_at_1366x768(self):
        for name in rows.PAGES:
            for width, height, found in self.found(name, ((1920, 1310), (1366, 768)), ""):
                with self.subTest(page=name, width=width, height=height):
                    self.assertNotIn("error", found, found)
                    self.assertGreaterEqual(found["first"]["count"], 30 if height == 1310 else 14, found)

    def test_chromium_a_page_ends_where_the_height_ends_and_the_box_reaches_the_bottom_bar_on_every_page(self):
        for name in rows.PAGES:
            for width, height, found in self.found(name, rows.SIZES, ""):
                with self.subTest(page=name, width=width, height=height):
                    self.assertNotIn("error", found, found)
                    self.assertIsNotNone(found["second"], found)
                    for page in (found["first"], found["second"], found["last"]):
                        self.assertTrue(0 <= page["gap"] <= EDGE, found)
                        self.assertTrue(0 <= page["lead"] <= LEAD, found)
                        self.assertTrue(0 <= page["low"] <= EDGE, found)
                        self.assertTrue(page["inside"], found)
                        self.assertEqual(page["scrolls"], [], found)
                    for page in (found["first"], found["second"]):
                        self.assertTrue(-FIT <= page["room"] < page["line"] + FIT, found)
                    self.assertNotEqual(found["first"]["at"], found["last"]["at"], found)
                    self.assertFalse(found["wide"], found)

    def test_chromium_negative_control_a_fixed_page_size_leaves_room_for_the_next_entry(self):
        before = f"await ({probe_files.source('fixed_pages')})({FIXED}, {{rest, rowView}});"
        for name in rows.PAGES:
            ((_, _, found),) = self.found(name, ((1920, 1310),), before)
            with self.subTest(page=name):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["first"]["count"], FIXED, found)
                self.assertGreaterEqual(found["first"]["room"], found["first"]["line"] + FIT, found)


if __name__ == "__main__":
    unittest.main()
