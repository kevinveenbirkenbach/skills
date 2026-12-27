from __future__ import annotations

import json
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import hub_e2e_rows as rows
from hub_e2e_browser import needs_chromium

FIRST_IN = 15
EVERY = 6
ARRIVALS = 60
LONG = " and the reason for it in a few more words" * 6
KIT = """
  const shown = (root) => all("[data-stop][data-row]", root || rowsBox()).map((node) => node.dataset.row);
  const total = () => Number(all("#page-tools .muted, #main .muted").map(text).join(" ").match(/(\\d+) entries · following live/)[1]);
  const arrived = async () => {
    const had = total();
    const more = await until(() => total() > had, 30000);
    await sleep(400);
    return more ? total() - had : 0;
  };
  const over = (node) => node.dispatchEvent(new PointerEvent("pointerover", {bubbles: true}));
  if (!(await until(() => all("#main .rows-box [data-stop]").length > 1, 12000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
"""
TURNED = """(async () => {@HELPERS@@ROWS@@KIT@
  await rowView("@VIEW@");
  await sleep(600);
  for (let left = 2; left > 0; left -= 1) {
    const next = turnOf(footPager(), "Next page");
    next.focus();
    next.click();
    await sleep(200);
  }
  const before = shown();
  const news = await arrived();
  const after = shown();
  const focus = Boolean(document.activeElement.closest(".rows-foot"));
  turnOf(footPager(), "Previous page").click();
  await sleep(200);
  const back = shown();
  return {news, before, after, focus, back, page: text(footPager())};
})()"""
FOCUSED = """(async () => {@HELPERS@@ROWS@@KIT@
  await rowView("@VIEW@");
  await sleep(600);
  const before = shown();
  const last = all("[data-stop][data-row]", rowsBox())[before.length - 1];
  last.focus();
  const [key, seen] = [last.dataset.row, []];
  for (let left = 2; left > 0; left -= 1) {
    const had = shown();
    const news = await arrived();
    seen.push({news, fresh: shown().filter((one) => !had.includes(one)).length, focused: document.activeElement.dataset.row === key});
  }
  return {seen};
})()"""
COLUMN = """(async () => {@HELPERS@@ROWS@@KIT@
  await rowView("columns");
  await sleep(600);
  const own = () => all("#main .rows-column").find((node) => node.dataset.who === who);
  const {who} = all("#main .rows-column").filter((node) => turnOf(node.querySelector(".leaf-pager"), "Next page")).pop().dataset;
  const next = turnOf(own().querySelector(".leaf-pager"), "Next page");
  next.focus();
  next.click();
  await sleep(200);
  const places = () => all("#main .rows-column").map((node) => node.dataset.who);
  const [before, order] = [shown(own()), places()];
  const news = await arrived();
  const [after, now] = [shown(own()), places()];
  document.activeElement.blur();
  await arrived();
  const free = shown(own() || undefined);
  return {news, before, after, order, now, free, column: Boolean(own())};
})()"""
COLUMNS = """(async () => {@HELPERS@@ROWS@@KIT@
  await rowView("columns");
  await sleep(600);
  const next = turnOf(footPager(), "Next page");
  next.focus();
  next.click();
  await sleep(200);
  const places = () => all("#main .rows-column").map((node) => node.dataset.who);
  const before = places();
  let news = 0;
  for (let left = 4; left > 0; left -= 1) {
    news += await arrived();
  }
  return {news, before, after: places()};
})()"""
POINTED = """(async () => {@HELPERS@@ROWS@@KIT@
  const found = {};
  for (const view of @VIEWS@) {
    await rowView(view);
    await sleep(600);
    if (view === "grouped") {
      all("#main [data-group]").find((node) => node.querySelector(".row-wait")).click();
      await sleep(300);
    }
    if (view === "timeline") {
      document.querySelector("#main .rows-mark.waiting").click();
      await sleep(300);
    }
    const spots = () => all("[data-stop], .row-pane", rowsBox()).map((node) => {
      const {left, top} = node.getBoundingClientRect();
      return `${node.dataset.row || node.dataset.stop} ${node.dataset.stop && node.dataset.stop.startsWith("mark:") ? "" : `${Math.round(left)} ${Math.round(top)}`}`;
    });
    const waits = document.querySelector("#main .waiting[data-row]");
    over(waits.querySelector("time") || waits);
    const before = spots();
    const news = await arrived();
    const during = {same: before.join() === spots().join(), says: text(document.querySelector("#main .rows-news"))};
    over(document.querySelector("#main .rows-foot"));
    await sleep(300);
    found[view] = {news, ...during, after: before.join() !== spots().join(), left: Boolean(document.querySelector("#main .rows-news"))};
  }
  return found;
})()"""


@needs_chromium
class TestRowsPlace(base.OrchestratorE2ECase):
    def driven(self, label: str, probe: str) -> dict:
        """Args:
            label: names the run.
            probe: what the page runs, with a message of another agent due every EVERY seconds from FIRST_IN seconds on.
        """
        now = time.time()
        told = [{"ts": now + FIRST_IN + at * EVERY, "from": rows.AGENTS[(at * 3 + 7) % len(rows.AGENTS)], "to": [], "text": f"news {at}{LONG if at % 2 else ''}", "class": "newsletter", "v": 2} for at in range(ARRIVALS)]
        said = [{**row, "text": f"{row['text']}{LONG if at % 3 else ''}"} for at, row in enumerate(rows.radio_rows(150, now, 72))]
        self.write_council({"news.jsonl": self.jsonl([*said, *told])})
        script = probe.replace("@HELPERS@", base.HELPERS).replace("@ROWS@", rows.ROWS_JS).replace("@KIT@", KIT).replace("@VIEWS@", json.dumps(rows.VIEWS))
        data = self.drive([{"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?place-{label}#stream", "wait": 1500, "probe": script, "shot": self.shot(f"1366-rows-place-{label}")}], None)
        self.assertEqual(data["errors"], [], data)
        (found,) = data["results"]
        self.assertNotIn("error", found, found)
        return found

    def test_chromium_news_never_moves_a_page_the_operator_turned_to_with_the_focus_in_the_foot(self):
        for view in ("lines", "cards"):
            with self.subTest(view=view):
                found = self.driven(f"turned-{view}", TURNED.replace("@VIEW@", view))
                self.assertGreater(found["news"], 0, found)
                self.assertTrue(found["focus"], found)
                self.assertGreater(len(found["before"]), 1, found)
                self.assertEqual(found["after"], found["before"], found)
                self.assertNotEqual(found["back"][0], found["before"][0], found)

    def test_chromium_news_moves_the_first_page_by_one_entry_and_the_focused_one_stays_on_it(self):
        for view in ("lines", "cards"):
            with self.subTest(view=view):
                for seen in self.driven(f"focused-{view}", FOCUSED.replace("@VIEW@", view))["seen"]:
                    self.assertGreater(seen["news"], 0, seen)
                    self.assertTrue(seen["focused"], seen)
                    self.assertLessEqual(seen["fresh"], seen["news"], seen)

    def test_chromium_news_moves_neither_a_turned_column_nor_the_columns_beside_it(self):
        found = self.driven("column", COLUMN)
        self.assertGreater(found["news"], 0, found)
        self.assertEqual((found["after"], found["now"]), (found["before"], found["order"]), found)
        if found["column"]:
            self.assertEqual(found["free"], found["before"], found)

    def test_chromium_news_never_moves_a_page_of_columns_the_operator_turned_to(self):
        found = self.driven("columns", COLUMNS)
        self.assertGreater(found["news"], 0, found)
        self.assertGreater(len(found["before"]), 1, found)
        stayed = [who for who in found["before"] if who in found["after"]]
        self.assertGreater(len(stayed), 0, found)
        self.assertEqual(found["after"][:len(stayed)], stayed, found)

    def test_chromium_nothing_moves_while_the_pointer_is_on_an_entry_that_waits_and_the_news_comes_in_after_it(self):
        for view, seen in self.driven("pointed", POINTED).items():
            with self.subTest(view=view):
                self.assertGreater(seen["news"], 0, seen)
                self.assertTrue(seen["same"], seen)
                self.assertRegex(seen["says"], r"^\d+ new$", seen)
                self.assertFalse(seen["left"], seen)
                if view in ("lines", "split", "cards"):
                    self.assertTrue(seen["after"], seen)


if __name__ == "__main__":
    unittest.main()
