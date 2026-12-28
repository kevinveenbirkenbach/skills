from __future__ import annotations

import datetime
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import iso

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "prune-where-shown-shots")))
DAY = 86400
STALE = ["work/stale-a", "work/stale-b"]
PROBE = """(async () => {@HELPERS@
  const posted = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (String(path) === "/api/tasks") {
      posted.push(JSON.parse(init.body).items.map((item) => [item.id, item.argv.join(" ")]));
    }
    return send(path, init);
  };
  const card = (task) => all("#main .kanban-card").find((node) => node.dataset.task === task) || null;
  if (!(await untilPaged(() => card("work/stale-a") &&document.getElementById("kanban-stale"), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  await openTaskMenu("task-filter", "view");
  await rest();
  const staleOnly = Boolean(document.querySelector("#task-filter #kanban-stale-only"));
  document.getElementById("task-filter").open = false;
  const badge = document.getElementById("kanban-stale");
  const brooms = [];
  for (const task of ["work/stale-a", "work/stale-b"]) {
    const broom = ((await untilPaged(() => card(task), 4000)) || document).querySelector(".kanban-broom");
    brooms.push(...(broom ? [broom.dataset.broom] : []));
  }
  const before = {badge: [badge.tagName, text(badge), badge.title], brooms, filter: staleOnly};
  document.getElementById("kanban-stale").click();
  await until(() => document.querySelector(".prune-dialog li[data-task] input"), 4000);
  const dialog = all(".prune-dialog li[data-task]").map((item) => [item.dataset.task, item.querySelector("input").checked]);
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  await rest();
  (await untilPaged(() => card("work/stale-a"), 4000)).querySelector(".kanban-broom").click();
  await until(() => !card("work/stale-a"), 8000);
  const swept = {gone: !card("work/stale-a"), toast: Boolean(document.querySelector('#toasts .toast[data-undo="prune:work/stale-a"] .undo-glass'))};
  document.querySelector('#toasts .toast[data-undo="prune:work/stale-a"] .undo-row button').click();
  const undone = {back: Boolean(await untilPaged(() => card("work/stale-a"), 4000)), posted: posted.length};
  const target = (await untilPaged(() => card("work/stale-b"), 4000)).querySelector(".task-id");
  target.dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true, clientX: 40, clientY: 40}));
  await need("the context menu of the task", () => document.querySelector(".ctx-menu:not([hidden]) .ctx-item[data-scope='element']"));
  const menu = all(".ctx-menu .ctx-item[data-scope='element']").map((node) => text(node.querySelector(".ctx-label")));
  all(".ctx-menu .ctx-item").find((node) => text(node.querySelector(".ctx-label")) === "Keep").click();
  await until(() => posted.length, 8000);
  await rest();
  return {before, dialog, swept, undone, menu, posted};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestPruneWhereShown(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        old = iso(now - 5 * DAY)
        self.write_council({"rasci.json": {
            **{task: {"title": task, "status": "queued", "worker": "Stage", "updated": old} for task in STALE},
            "work/fresh": {"title": "Fresh", "status": "queued", "worker": "Stage", "updated": iso(now - 3600)},
        }})

    def test_chromium_opens_the_dialog_from_the_badge_prunes_and_undoes_a_card_and_keeps_one_by_right_click(self):
        local = f"http://localhost:{self.port}/"
        steps = [{"width": 1366, "height": 768, "url": f"{local}#tasks/board", "probe": PROBE.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-prune-where-shown.png")}]
        data = self.drive(steps, self.authenticator())
        (OUT / "chromium-prune-where-shown.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        result = data["results"][0]
        self.assertNotIn("error", result, result)
        self.assertEqual(result["before"]["badge"][:2], ["BUTTON", "2"])
        self.assertIn("opens the prune dialog", result["before"]["badge"][2])
        self.assertEqual((sorted(result["before"]["brooms"]), result["before"]["filter"]), (STALE, True))
        self.assertEqual(sorted(result["dialog"]), [[task, True] for task in STALE])
        self.assertEqual(result["swept"], {"gone": True, "toast": True})
        self.assertEqual(result["undone"], {"back": True, "posted": 0})
        self.assertEqual(result["menu"], ["Keep", "Open task", "Pin to Home › Task work/stale-b", "Pin to Home › Tasks: kanban", "Copy task id", "Prune"])
        self.assertEqual(result["posted"], [[["work/stale-b", "keep work/stale-b"]]])
        self.run_runner()
        stored = json.loads((self.council / "rasci.json").read_text(encoding="utf-8"))
        self.assertGreater(datetime.datetime.fromisoformat(stored["work/stale-b"]["updated"]).timestamp(), time.time() - 120)
        self.assertEqual((stored["work/stale-a"]["status"], stored["work/stale-b"]["status"]), ("queued", "queued"))
        stale = [row["task"] for row in self.snapshot()["tasks"] if row["task"] in STALE and row["updated"] < time.time() - 3 * DAY]
        self.assertEqual(stale, ["work/stale-a"])


if __name__ == "__main__":
    unittest.main()
