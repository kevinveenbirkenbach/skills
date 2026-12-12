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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-285-shots")))
AGENT = "Stage"
KIND_RULE = {"kind": "test", "mode": "flexible"}
SET = ["priority", "set", "--agent", AGENT, "--mode", "absolute"]
ORDER = """(async () => {@HELPERS@
  await screenShown(8000);
  const toggle = () => document.querySelector('.order-list li[data-name="@AGENT@"] .priority-face');
  if (!(await until(toggle, 15000))) {
    return {error: text(document.getElementById("main"))};
  }
  const before = toggle().dataset.priority;
  const signs = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (String(path) === "/api/sign") {
      signs.push(JSON.parse(init.body).items);
    }
    return send(path, init);
  };
  toggle().click();
  await sleep(1800);
  await until(() => signs.length, 8000);
  const after = await until(() => toggle() && toggle().dataset.priority === "absolute", 20000);
  return {before, signs, after: Boolean(after), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
QUEUE = """(async () => {@HELPERS@
  await screenShown(8000);
  await queuePage();
  (await until(() => document.getElementById("queue-sub-now"), 8000)).click();
  const badge = await until(() => document.querySelector('#main .queue-tab .queue-card[data-job="q-3"] .queue-dot[data-priority="absolute"]'), 45000);
  if (!badge) {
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
  document.querySelector('#main .queue-tab .queue-card[data-job="q-2"] [data-start-more="q-2"]').click();
  (await until(() => document.querySelector('#main .queue-tab .queue-card[data-job="q-2"] [data-start-absolute="q-2"]'), 4000)).click();
  await until(() => signs.length, 8000);
  (await until(() => document.getElementById("queue-sub-settings"), 8000)).click();
  const rule = await untilPaged(() => document.querySelector('#main [data-group="priority"] [data-rule-scope="kind=test"]'), 8000);
  const tip = badge.closest(".queue-card").getAttribute("title").split("\\n").find((line) => line.includes("priority, decided by")) || "";
  return {badge: [badge.dataset.priority, tip.split(" · ").find((part) => part.includes("priority, decided by")) || null], signs, rule: rule ? rule.dataset.mode : null, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestQueuePriority(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    beside = base.OrchestratorE2ECase.beside

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.script = queue_kit.install(self, time.time())
        (self.script.parent / "priority.json").write_text(json.dumps([KIND_RULE]), encoding="utf-8")
        self.page_url = f"http://localhost:{self.port}/"

    def apply_signed_rule(self) -> None:
        if any(job["argv"] == SET for job in queue_kit.queue_jobs(self)) and not (self.script.parent / "applied").exists():
            rows = [{**row, "priority": {"mode": "absolute", "rule": f"agent={AGENT}"}} if row.get("agent") == AGENT else row for row in queue_kit.waiting_rows()]
            (self.script.parent / "rows.json").write_text(json.dumps(rows), encoding="utf-8")
            (self.script.parent / "priority.json").write_text(json.dumps([{"agent": AGENT, "mode": "absolute"}, KIND_RULE]), encoding="utf-8")
            (self.script.parent / "applied").touch()
            self.httpd.hub.queue_order.stale()

    def test_an_absolute_agent_shows_the_lock_the_arrow_starts_absolute_and_the_section_lists_a_kind_rule(self):
        self.beside(self.apply_signed_rule)
        width, height = base.WIDTHS[1]
        order = ORDER.replace("@HELPERS@", base.HELPERS).replace("@AGENT@", AGENT)
        queue = QUEUE.replace("@HELPERS@", base.HELPERS)
        steps = [{"width": width, "height": height, "url": f"{self.page_url}?{width}#agents/hierarchy", "wait": 1500, "probe": order, "shot": str(OUT / f"chromium-{width}-priority-order.png")},
                 {"width": width, "height": height, "url": f"{self.page_url}?{width}#rules", "wait": 1500, "probe": queue, "shot": str(OUT / f"chromium-{width}-priority-queue.png")}]
        switched, queued = self.drive(steps, self.authenticator())["results"]
        self.assertNotIn("error", switched, switched)
        self.assertEqual(switched["before"], "normal")
        self.assertEqual(switched["signs"], [[{"kind": "queue", "argv": SET}]])
        self.assertTrue(switched["after"], switched)
        self.assertFalse(switched["wide"])
        self.assertNotIn("error", queued, queued)
        self.assertEqual(queued["badge"], ["absolute", f"Absolute priority, decided by the rule agent={AGENT}"])
        self.assertEqual(queued["signs"], [[{"kind": "queue", "argv": ["override", "q-2", "--mode", "absolute"]}]])
        self.assertEqual(queued["rule"], "flexible")
        self.assertFalse(queued["wide"])


if __name__ == "__main__":
    unittest.main()
