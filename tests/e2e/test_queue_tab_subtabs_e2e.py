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

import tempfile

import hub_e2e_kit as base
import queue_kit
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-114-shots")))
WALK = """(async () => {@HELPERS@
  await screenShown(8000);
  await queuePage();
  if (!(await until(() => document.querySelector('#main .queue-tab .queue-card [data-start="@JOB@"]'), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const signs = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (String(path) === "/api/sign") {
      signs.push(JSON.parse(init.body).items);
    }
    return send(path, init);
  };
  const panel = () => document.getElementById("queue-sub-panel");
  const selected = () => all("#main .queue-subs [role=tab]").filter((tab) => tab.getAttribute("aria-selected") === "true").map((tab) => tab.dataset.sub);
  const now = {selected: selected(), tables: all("table", panel()).length, none: Boolean(panel().querySelector(".queue-none")),
    cards: all(".queue-card", panel()).map((card) => [card.dataset.job, card.dataset.status, text(card.querySelector(".queue-reason"))])};
  document.querySelector('#main .queue-card [data-start="@JOB@"]').click();
  await until(() => signs.length, 20000);
  document.getElementById("queue-sub-settings").click();
  await until(() => document.querySelector("#main .queue-group[data-group=band]"), 4000);
  const pages = all('#main [data-pager="queue-controls"] .leaf-pager-dot').map(name);
  const groups = await pagedAll(() => all(".queue-group[data-group]", panel()).filter((group) => !group.closest(".queue-advanced")).map((group) => group.dataset.group));
  const meanings = (await pagedAll(() => all(".queue-group[data-group=band] > p.muted:first-of-type, .queue-group[data-group=priority] > p.muted:first-of-type", panel()).map((node) => node.parentElement.dataset.group))).length;
  const fold = await untilPaged(() => document.querySelector("#main .queue-advanced"), 4000);
  const settings = {selected: selected(), pages, groups, advanced: fold ? fold.open : null, meanings};
  const low = await untilPaged(() => document.querySelector('#main [data-setting="load_limits.band_low"] input'), 4000);
  low.value = "61";
  low.dispatchEvent(new Event("change", {bubbles: true}));
  const bar = await need("the bar with the staged setting", () => {
    const found = document.querySelector("#main .queue-tab .apply-bar");
    return !found.hidden && found.querySelector("[data-queue-apply]") && found;
  });
  settings.apply = [bar.hidden, text(bar.querySelector("[data-queue-apply]"))];
  return {now, signs, settings, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
RELOAD = """(async () => {@HELPERS@
  await screenShown(8000);
  await queuePage();
  await until(() => document.querySelector("#main .queue-subs"), 8000);
  return {selected: all("#main .queue-subs [role=tab]").filter((tab) => tab.getAttribute("aria-selected") === "true").map((tab) => tab.dataset.sub)};
})()"""
EMPTY = """(async () => {@HELPERS@
  await screenShown(8000);
  await queuePage();
  const none = await until(() => document.querySelector("#queue-sub-panel .queue-none"), 8000);
  return {selected: all("#main .queue-subs [role=tab]").filter((tab) => tab.getAttribute("aria-selected") === "true").map((tab) => tab.dataset.sub),
    cards: all("#main .queue-tab .queue-card").length, none: Boolean(none && none.checkVisibility())};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestQueueSubTabs(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.script = queue_kit.install(self, time.time())
        self.local = f"http://localhost:{self.port}/"

    def test_chromium_walks_now_and_settings_starts_a_waiting_job_and_keeps_the_sub_tab_on_reload(self):
        width, height = base.WIDTHS[0]
        steps = [
            {"width": width, "height": height, "url": f"{self.local}?{width}#rules", "probe": WALK.replace("@HELPERS@", base.HELPERS).replace("@JOB@", queue_kit.WAITING), "shot": str(OUT / "chromium-queue-subtabs.png")},
            {"width": width, "height": height, "url": f"{self.local}?{width}-again#rules", "probe": RELOAD.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-queue-reload.png")},
        ]
        data = self.drive(steps, self.authenticator())
        (OUT / "chromium-queue-subtabs.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        walk, again = data["results"]
        self.assertNotIn("error", walk, walk)
        self.assertEqual((walk["now"]["selected"], walk["now"]["tables"], walk["now"]["none"]), (["now"], 0, False))
        statuses = [status for _, status, _ in walk["now"]["cards"]]
        self.assertEqual(statuses, sorted(statuses, key=lambda status: status != "active"))
        self.assertTrue(all(reason for _, status, reason in walk["now"]["cards"] if status == "waiting"), walk["now"]["cards"])
        self.assertEqual(walk["signs"], [[{"kind": "queue", "argv": ["override", queue_kit.WAITING, "--mode", "flexible"]}]])
        self.assertEqual(walk["settings"]["selected"], ["settings"])
        self.assertEqual(walk["settings"]["pages"], ["Admission", "Pause and swap", "Strategy", "Profiles", "Priority ladder", "Kinds and overrides", "Agent feedback", "Advanced"])
        self.assertEqual((walk["settings"]["groups"], walk["settings"]["advanced"], walk["settings"]["meanings"]), (["band", "pause", "strategy", "order", "profiles", "priority", "ladder", "table", "overrides"], False, 2))
        self.assertEqual(walk["settings"]["apply"], [False, "Apply (1)"])
        self.assertFalse(walk["wide"])
        self.assertEqual(again, {"selected": ["settings"]})
        self.assertEqual([(job["argv"], job["status"]) for job in queue_kit.queue_jobs(self)], [(["override", queue_kit.WAITING, "--mode", "flexible"], "queued")])

    def test_chromium_shows_the_empty_state_on_now_once_the_queue_holds_no_job(self):
        self.write_council({"queue.json": {"seq": 0, "entries": []}})
        (self.script.parent / "rows.json").write_text("[]", encoding="utf-8")
        self.httpd.hub.queue_order.stale()
        width, height = base.WIDTHS[0]
        step = {"width": width, "height": height, "url": f"{self.local}?{width}-empty#tasks", "probe": EMPTY.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-queue-empty.png")}
        data = self.drive([step], None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        self.assertEqual(data["results"][0], {"selected": ["now"], "cards": 0, "none": True})


if __name__ == "__main__":
    unittest.main()
