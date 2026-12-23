from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import hub_e2e_rows as rows
from hub_e2e_browser import needs_chromium

SPARE = 3
OPTIONS = [
    {"label": "Keep it", "description": "stay", "preview": "one line"},
    {"label": "Drop it", "description": "go", "preview": "\n".join(f"line {n} of the plan" for n in range(16))},
    {"label": "Later", "description": "wait"},
]
KIT = """
  if (!(await until(() => all("#main .rows-box [data-stop]").length > 5, 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await rowView("@VIEW@");
  await sleep(500);
  const find = () => all("#main [data-row]").find((node) => node.matches("li.k-decision"));
  await wholeEntry(await untilPaged(find, 12000));
  for (let [had, same] = [0, 0]; same < 4; await sleep(300)) {
    const {height} = find().getBoundingClientRect();
    [had, same] = [height, height === had ? same + 1 : 0];
  }
  const top = (node) => Math.round(node.getBoundingClientRect().top);
  const page = () => text(document.querySelector("#main .rows-foot .leaf-pager-at"));
  const spare = () => find().closest(".rows-list").getBoundingClientRect().bottom - find().getBoundingClientRect().bottom;
"""
HOVERED = """(async () => {@HELPERS@@ROWS@@KIT@
  const settled = () => all("#main .rows-list").every((list) => !list.lastElementChild || list.lastElementChild.getBoundingClientRect().bottom <= list.getBoundingClientRect().bottom + 1);
  for (let left = 3; left > 0; left -= 1) {
    Object.assign(rowsBox().style, {flex: "none", height: `${rowsBox().getBoundingClientRect().height - spare() + @SPARE@}px`});
    await until(settled, 8000);
    await sleep(500);
  }
  const option = () => all(".option", find()).find((node) => text(node).includes("Drop it"));
  const spot = option().getBoundingClientRect();
  const under = () => option().contains(document.elementFromPoint(spot.left + spot.width / 2, spot.top + spot.height / 2));
  const state = () => ({page: page(), top: top(find()), under: under(), inside: find().getBoundingClientRect().bottom <= find().closest(".rows-list").getBoundingClientRect().bottom + 1});
  const [before, high, left] = [state(), find().scrollHeight, spare()];
  option().dispatchEvent(new MouseEvent("mouseenter"));
  await sleep(1500);
  const [preview, send] = [find().querySelector(".choice-preview"), all("button", find()).find((node) => name(node) === "Send")].map((node) => node.getBoundingClientRect());
  return {before, after: state(), apart: preview.left >= send.right || preview.top >= send.bottom, left, grew: find().scrollHeight - high, tall: find().hasAttribute("data-tall")};
})()"""
ABOVE = """(async () => {@HELPERS@@ROWS@@KIT@
  const {row} = find().nextElementSibling.dataset;
  const below = () => all("#main [data-row]").find((node) => node.dataset.row === row);
  const real = Element.prototype.matches;
  Element.prototype.matches = function (selector) {
    return selector === ":hover" ? this.dataset.row === row : real.call(this, selector);
  };
  const [before, high] = [top(below()), find().getBoundingClientRect().height];
  const more = document.createElement("div");
  more.style.height = "90px";
  find().append(more);
  await sleep(600);
  return {moved: top(below()) - before, tall: find().hasAttribute("data-tall"), grew: find().getBoundingClientRect().height - high};
})()"""


@needs_chromium
class TestRowsGrown(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        made = self.tool("decision_request", {"question": "Keep the lane?", "options": OPTIONS, "agent": "Skills session", "recommended": ""})
        self.assertFalse(made["isError"], made)
        now = time.time()
        time.sleep(1.2)
        late = [{"ts": now + 0.05 * at, "from": rows.AGENTS[at % len(rows.AGENTS)], "to": [], "text": f"newer {at}", "class": "newsletter", "v": 2} for at in range(10)]
        self.write_council({"news.jsonl": self.jsonl([*rows.radio_rows(80, now - 30, 30), *late])})

    def driven(self, probe: str, view: str) -> dict:
        script = probe.replace("@HELPERS@", base.HELPERS).replace("@ROWS@", rows.ROWS_JS).replace("@KIT@", KIT).replace("@VIEW@", view).replace("@SPARE@", str(SPARE))
        data = self.drive([{"width": 1920, "height": 1080, "url": f"http://localhost:{self.port}/?grown{view}#stream", "wait": 1500, "probe": script, "shot": self.shot(f"1920-rows-grown-{view}")}], None)
        self.assertEqual(data["errors"], [], data)
        (found,) = data["results"]
        self.assertNotIn("error", found, found)
        return found

    def test_chromium_an_entry_that_grows_under_the_pointer_neither_moves_nor_turns_the_page(self):
        for view in ("lines", "cards"):
            with self.subTest(view=view):
                seen = self.driven(HOVERED, view)
                self.assertGreater(seen["grew"], seen["left"], seen)
                self.assertEqual((seen["before"]["under"], seen["before"]["inside"]), (True, True), seen)
                self.assertEqual((seen["after"], seen["tall"]), (seen["before"], True), seen)
                self.assertTrue(seen["apart"], seen)

    def test_chromium_an_entry_that_grows_above_the_pointer_leaves_what_is_under_it_in_place(self):
        found = self.driven(ABOVE, "lines")
        self.assertEqual(found, {"moved": 0, "tall": True, "grew": 0}, found)


if __name__ == "__main__":
    unittest.main()
