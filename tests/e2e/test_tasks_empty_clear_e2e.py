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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-tasks-empty-shots")))
SEARCH = "quality-high-2528"
PROBE = """(async () => {@HELPERS@
  await screenShown(8000);
  const field = await until(() => document.querySelector("#page-tools .task-bar input[type=search]"), 8000);
  const items = () => all("#main .task-list > li").length;
  if (!(await until(() => items() === @COUNT@, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const before = items();
  const type = async (value) => {
    field.value = value;
    field.dispatchEvent(new Event("input", {bubbles: true}));
    await rest();
  };
  const empty = () => document.querySelector("#main .task-empty");
  await type("@SEARCH@");
  const searched = await until(() => empty(), 8000);
  const note = text(searched ? searched.querySelector("p") : null);
  const button = searched ? searched.querySelector("#task-empty-clear") : null;
  const label = name(button);
  await openTaskMenu("task-filter", "status");
  await rest();
  const ended = document.querySelector('#task-filter [aria-label="Task filters"] input[value="ended"]');
  ended.checked = true;
  ended.dispatchEvent(new Event("change", {bubbles: true}));
  await need("the words of the Ended filter", () => empty() && text(empty().querySelector("p")).endsWith("Filter: Ended"));
  await rest();
  const filtered = text(empty() ? empty().querySelector("p") : null);
  document.getElementById("task-empty-clear").click();
  await until(() => !empty(), 8000);
  await rest();
  const checked = [...document.querySelectorAll('#task-filter [aria-label="Task filters"] input:checked')].map((input) => input.value);
  return {before, note, label, filtered, after: items(), field: document.querySelector("#page-tools .task-bar input[type=search]").value, filter: checked.length ? checked.join(",") : "all", gone: !empty(), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
TASKS = ("work/alpha", "work/beta", "fix/gamma")


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestTasksEmptyClear(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.council.mkdir(exist_ok=True)
        rows = {task: {"roles": {"Docs": "RA"}, "status": "queued", "title": "fixture task", "worker": "-"} for task in TASKS}
        (self.council / "rasci.json").write_text(json.dumps(rows), encoding="utf-8")
        self.page_url = f"http://localhost:{self.port}/"

    def step(self, width: int, height: int) -> dict:
        probe = PROBE.replace("@HELPERS@", base.HELPERS).replace("@COUNT@", str(len(TASKS))).replace("@SEARCH@", SEARCH)
        return {"width": width, "height": height, "url": f"{self.page_url}?{width}-empty#tasks/list", "probe": probe, "shot": str(OUT / f"chromium-{width}-tasks-empty.png")}

    def test_the_empty_state_names_search_and_filter_and_clear_brings_every_task_back(self):
        data = self.drive([self.step(width, height) for width, height in base.WIDTHS], None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (width, _), found in zip(base.WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["before"], len(TASKS))
                self.assertEqual(found["note"], f"Search: {SEARCH} · Filter: none")
                self.assertEqual(found["label"], "Clear")
                self.assertEqual(found["filtered"], f"Search: {SEARCH} status:ended · Filter: Ended")
                self.assertEqual((found["after"], found["field"], found["filter"], found["gone"], found["wide"]), (len(TASKS), "", "all", True, False))


if __name__ == "__main__":
    unittest.main()
