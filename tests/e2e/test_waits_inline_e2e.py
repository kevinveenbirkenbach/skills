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
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-234-shots")))
WIDTHS = [(width, height) for width, height in base.WIDTHS if width in (1366, 390)]
CHILD, LONE, PARENT = "operator/work/stage/push", "operator/lonely", "work/stage"
COMMAND = ("git push origin feature/stage " + " ".join(f"--push-option=flag-{n}" for n in range(30)))[:600]
LONE_COMMAND = ("git push origin feature/lone " + " ".join(f"--push-option=flag-{n}" for n in range(30)))[:600]
READ = """
  const block = () => all('#main [aria-label="Waits on Operator"], #main .operator-rows').filter((node) => node.closest(".tasks-body")).length;
  const wide = () => document.documentElement.scrollWidth > innerWidth + 1;
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const waves = async () => {
    const glyphs = () => all("#main .waits-hand").map((node) => node.textContent);
    const first = glyphs();
    const seen = new Set();
    const turned = () => {
      glyphs().forEach((glyph) => seen.add(glyph));
      return [...seen].some((glyph) => !first.includes(glyph));
    };
    await (calm ? e2eWaits.until(turned, 1300) : need("the next turn of the waving hand", turned));
    return {first: [...new Set(first)], then: [...seen], calm};
  };
"""
LIST = """(async () => {@HELPERS@@READ@
  const lone = () => document.querySelector('#main .task-list > li.waits-row[data-operator="@LONE@"]');
  const parent = () => document.querySelector('#main .task-list > li[data-task="@PARENT@"]');
  if (!(await until(() => lone() && parent() && parent().querySelector(".waits-badge"), 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const badge = parent().querySelector(".waits-badge");
  const sub = () => parent().querySelector(".waits-sub");
  const before = [sub().hidden, badge.getAttribute("aria-expanded"), text(badge)];
  badge.click();
  await rest();
  const after = [sub().hidden, badge.getAttribute("aria-expanded"), all("li[data-operator]", sub()).map((node) => node.dataset.operator)];
  const chip = lone().querySelector(".cmd-chip");
  const box = chip.getBoundingClientRect();
  const line = parseFloat(getComputedStyle(chip).lineHeight) || parseFloat(getComputedStyle(chip).fontSize) * 1.6;
  chip.click();
  const shown = await until(() => {
    const node = document.getElementById("cmd-highlight");
    return node && !node.hidden ? node : null;
  }, 3000);
  const whole = shown ? shown.querySelector(".cmd-highlight-body").textContent : null;
  const edge = getComputedStyle(lone()).borderLeftColor;
  const pill = lone().querySelector('.pill[data-tone="warn"]');
  return {block: block(), before, after, oneLine: box.height <= line * 1.5, whole, edge, pill: text(pill), listed: lone().parentElement.classList.contains("task-list"), wave: await waves(), wide: wide()};
})()"""
TABLE = """(async () => {@HELPERS@@READ@
  const row = () => document.querySelector('#main .matrix tr.waits-row[data-task="@LONE@"]');
  if (!(await until(() => row(), 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const parent = document.querySelector('#main .matrix tr[data-task="@PARENT@"] .waits-badge');
  return {block: block(), hand: Boolean(row().querySelector(".waits-hand")), badge: parent ? parent.dataset.waits : null, wide: wide()};
})()"""
BOARD = """(async () => {@HELPERS@@READ@
  const heads = () => all("#main .kanban-head .task-column").map((node) => node.dataset.column);
  if (!(await untilPaged(() => heads().length && document.querySelector('#main .kanban-cell[data-column="waits"] .kanban-card'), 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const first = [...new Set((await boardPages(() => all("#main .kanban-cell[data-column=\\"waits\\"] .kanban-card").map((node) => node.dataset.task))).flat())].sort();
  const column = document.querySelector('#main .kanban-head .task-column[data-column="waits"]');
  await untilPaged(() => document.querySelector("#main .waits-hand"), 8000);
  return {block: block(), heads: heads(), first, label: text(column.querySelector(".column-name")), count: text(column.querySelector(".column-limit")), wave: await waves(), wide: wide()};
})()"""


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS).replace("@READ@", READ).replace("@LONE@", LONE).replace("@PARENT@", PARENT)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestWaitsInline(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        work = self.outside / "work"
        work.mkdir()
        row = {"title": COMMAND, "workdir": str(work), "description": "ship the stage branch", "check": "pushed", "roles": {"Skills": "A", "Operator": "R"}}
        self.write_council({"rasci.json": {
            PARENT: {"title": "Stage the release", "status": "running", "worker": "Stage", "roles": {"Stage": "R"}},
            CHILD: row,
            LONE: {**row, "title": LONE_COMMAND, "roles": {"Nobody": "A", "Operator": "R"}},
        }})
        self.page_url = f"http://localhost:{self.port}/"

    def test_chromium_shows_the_rows_inline_in_list_table_and_the_first_kanban_column_with_a_waving_hand(self):
        steps = []
        for width, height in WIDTHS:
            shot = OUT / f"chromium-{width}"
            steps += [
                {"width": width, "height": height, "url": f"{self.page_url}?{width}#tasks/list", "probe": probe(LIST), "shot": f"{shot}-list.png"},
                {"width": width, "height": height, "url": f"{self.page_url}?{width}-rasci#tasks/rasci", "probe": probe(TABLE), "shot": f"{shot}-table.png"},
                {"width": width, "height": height, "url": f"{self.page_url}?{width}-board#tasks/board", "probe": probe(BOARD), "shot": f"{shot}-board.png"},
            ]
        data = self.drive(steps, None)
        (OUT / "chromium-waits.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        results = iter(data["results"])
        for width, _ in WIDTHS:
            listed, table, board = next(results), next(results), next(results)
            with self.subTest(width=width):
                for found in (listed, table, board):
                    self.assertNotIn("error", found, found)
                    self.assertEqual((found["block"], found["wide"]), (0, False), found)
                self.assertEqual(listed["before"], [True, "false", listed["before"][2]])
                self.assertTrue(listed["before"][2].endswith("1"), listed["before"])
                self.assertEqual(listed["after"], [False, "true", [CHILD]])
                self.assertTrue(listed["oneLine"], listed)
                self.assertEqual(listed["whole"], LONE_COMMAND)
                self.assertEqual((listed["pill"], listed["listed"]), ("Waits on you", True))
                self.assertNotEqual(listed["edge"], "rgba(0, 0, 0, 0)")
                self.assertEqual((table["hand"], table["badge"]), (True, "1"))
                self.assertEqual(board["heads"][0], "waits")
                self.assertEqual((board["label"], board["count"]), ("Waits on you", "2 of ∞"))
                self.assertEqual(board["first"], sorted([LONE, PARENT]))
                for wave in (listed["wave"], board["wave"]):
                    if wave["calm"]:
                        self.assertEqual(wave["first"], wave["then"], wave)
                    else:
                        self.assertNotEqual(wave["first"], wave["then"], wave)


if __name__ == "__main__":
    unittest.main()
