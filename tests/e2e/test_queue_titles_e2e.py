"""Exercise requirement 130: a titled queue job heads its Queue card with its title, the command below, and the Tasks search finds it by the title."""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import queue_kit
from hub_case import HubCase
from test_hub_queue_overlay import board_council

OUT = Path(os.environ.get("E2E_OUT", "/tmp/hub-130-shots"))
TITLED = "q-2"
TITLE = "Queue stacked card lint"
CMD = "make lint"
CARDS = """(async () => {@HELPERS@
  await screenShown(8000);
  (await until(() => document.getElementById("controls-tab-queue"), 8000)).click();
  const card = (id) => document.querySelector(`#main .queue-tab .queue-cards [data-job="${id}"]`);
  if (!(await until(() => card("@TITLED@") && card("q-3"), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const read = (id) => ({headline: text(card(id).querySelector(".queue-headline")), command: text(card(id).querySelector(".job-cmd"))});
  return {titled: read("@TITLED@"), plain: read("q-3"), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
SEARCH = """(async () => {@HELPERS@
  await screenShown(8000);
  await unfiltered();
  const field = await until(() => document.querySelector("#main .task-bar input[type=search]"), 8000);
  const shown = () => all("#main .task-list > li").map((node) => node.dataset.task);
  if (!field || !(await until(() => shown().includes("queue/@TITLED@"), 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const type = async (value) => {
    field.value = value;
    field.dispatchEvent(new Event("input", {bubbles: true}));
    await sleep(300);
    return shown();
  };
  const item = () => document.querySelector('#main .task-list > li[data-task="queue/@TITLED@"]');
  const found = await type("stacked card");
  const command = text(item() ? item().querySelector(".job-cmd") : null);
  const none = await type("no such words anywhere");
  await unfiltered();
  return {found, command, none, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


def probe(source: str) -> str:
    return source.replace("@HELPERS@", base.HELPERS).replace("@TITLED@", TITLED)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestQueueTitles(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        self.script = queue_kit.install(self, now)
        council = board_council(now)
        entries = council["queue.json"]["entries"]
        council["queue.json"]["entries"] = [{**entry, "title": TITLE, "cmd": CMD} if entry["id"] == TITLED else entry for entry in entries]
        self.write_council(council)
        rows = [{**row, "title": TITLE, "cmd": CMD} if row["id"] == TITLED else {**row, "cmd": "make test"} for row in queue_kit.waiting_rows()]
        (self.script.parent / "rows.json").write_text(json.dumps(rows), encoding="utf-8")
        self.page_url = f"http://localhost:{self.port}/"

    def test_the_queue_card_heads_with_the_title_and_shows_the_command_below(self):
        steps = [{"width": width, "height": height, "url": f"{self.page_url}?{width}#stream/rules", "wait": 1500, "probe": probe(CARDS), "shot": str(OUT / f"chromium-{width}-queue-title.png")} for width, height in base.WIDTHS]
        data = self.drive(steps, None)
        for (width, _), found in zip(base.WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["titled"], {"headline": TITLE, "command": CMD})
                self.assertEqual(found["plain"], {"headline": "q-3", "command": None})
                self.assertFalse(found["wide"])

    def test_the_tasks_search_finds_the_job_by_its_title_and_not_by_other_words(self):
        steps = [{"width": width, "height": height, "url": f"{self.page_url}?{width}-titles#tasks/list", "wait": 1500, "probe": probe(SEARCH), "shot": str(OUT / f"chromium-{width}-tasks-title-search.png")} for width, height in base.WIDTHS]
        data = self.drive(steps, None)
        for (width, _), found in zip(base.WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["found"], [f"queue/{TITLED}"])
                self.assertEqual(found["command"], CMD)
                self.assertEqual(found["none"], [])
                self.assertFalse(found["wide"])


if __name__ == "__main__":
    unittest.main()
