from __future__ import annotations

import sys
import time
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_e2e_browser import needs_chromium, shots
from kvb_orchestrator import view

OUT = shots("hub-476-need-shots")
RUN = "https://github.com/a/b/actions/runs/77"
NEED = "0 GB of disk stated: a full disk does not hold it back"
CARD = """(async () => {@HELPERS@
  await screenShown(8000);
  const need = () => document.querySelector(".match-card.front .match-need");
  if (!(await until(need, 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  await rest();
  const box = need().getBoundingClientRect();
  const shown = {need: text(need()), field: text(need().querySelector("[data-field]")), inside: box.width > 0 && box.left >= 0 && box.right <= innerWidth + 1, wide: document.documentElement.scrollWidth > innerWidth + 1};
  document.querySelector(".match-accept").click();
  const listed = () => document.querySelector(".match-decision .match-decision-need");
  await until(listed, 15000);
  const spot = listed() ? listed().getBoundingClientRect() : {width: 0};
  return {...shown, listed: text(listed()), visible: spot.width > 0 && spot.right <= innerWidth + 1};
})()"""
ROW = """(async () => {@HELPERS@
  await rowView("cards");
  const note = () => document.querySelector('#main .feed .row-awaited[data-awaited="operator/push"]');
  if (!(await until(note, 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  note().scrollIntoView({block: "center"});
  await rest();
  const link = note().querySelector("a");
  const box = link.getBoundingClientRect();
  return {
    disk: text(document.querySelector("#main .feed .code-where .row-need")), note: text(note()), link: text(link), href: link.href, target: link.target, inside: box.width > 0 && box.left >= 0 && box.right <= innerWidth + 1,
    others: document.querySelectorAll('.row-awaited:not([data-awaited="operator/push"])').length, wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""


@needs_chromium
class TestRowNeedAndWaits(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        row = {"workdir": "/r", "check": "manual", "status": "queued", "roles": {"Operator": "R", "Skills": "A"}, "queue_kind": "operator"}
        self.write_council({"rasci.json": {
            "operator/clean": {**row, "title": "docker system prune", "description": "free the disk", "need_gb": 0}, "operator/push": {**row, "title": "git push", "description": "push"},
        }})
        fields = {"task": "operator/push", "command": "git push", "directory": "/r", "sha256": "", "status": "running", "proof": None, "head": ""}
        self.httpd.hub.jobs.add({**fields, "code": None, "output": "", "created_ts": now - 120, "started": now - 120, "finished": None, "dismissed": False})
        awaits = {"text": RUN, "url": RUN, "since": now - 90, "jobs": {"t": now - 30, "green": 12, "running": 3, "red": 1}}
        job = {"id": "operator-7", "status": "active", "kind": "operator", "task": "operator/push", "awaits": awaits}
        self.enterContext(unittest.mock.patch.object(view, "with_waits", lambda *_: [job]))

    def test_the_card_shows_the_stated_need_and_the_row_its_jobs_on_github_wide_and_narrow(self):
        local = f"http://localhost:{self.port}/"
        steps = [
            {"width": width, "height": height, "url": f"{local}?{width}-{name}#{page}", "probe": probe.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / f"chromium-{width}-{name}.png")}
            for width, height in ((1366, 768), (390, 844)) for name, page, probe in (("match", "tasks/match", CARD), ("stream", "stream", ROW))
        ]
        data = self.drive(steps, None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for step, seen in zip(steps, data["results"], strict=True):
            with self.subTest(url=step["url"]):
                self.assertNotIn("error", seen, seen)
                self.assertEqual((seen["inside"], seen["wide"]), (True, False))
                if "need" in seen:
                    self.assertEqual((seen["need"], seen["field"], seen["listed"], seen["visible"]), (NEED, "0 GB", "0 GB", True))
                else:
                    self.assertEqual((seen["link"], seen["href"], seen["target"], seen["others"]), ("12 green · 3 running · 1 red", RUN, "_blank", 0))
                    self.assertIn("counted", seen["note"])
                    self.assertEqual(seen["disk"], NEED if step["width"] > 1000 else None)


if __name__ == "__main__":
    unittest.main()
