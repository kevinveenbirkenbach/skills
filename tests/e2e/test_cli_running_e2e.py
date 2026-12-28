from __future__ import annotations

import datetime
import hashlib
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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-263-cli-running-shots")))
WIDTHS = ((1366, 768), (390, 844))
TASK = "operator/push"
COMMAND = "git push"
AGE_MINUTES = 12
MATCH = """(async () => {@HELPERS@
  await screenShown(8000);
  const note = () => document.querySelector("#main .match-card.front .match-stamp .match-stamp-note");
  if (!(await until(note, 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const stamp = document.querySelector("#main .match-card.front .match-stamp");
  return {stamp: text(stamp), note: text(note()), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
WAITS = """(async () => {@HELPERS@
  await screenShown(8000);
  const pill = () => document.querySelector('#main .inbox-list li[data-ref="operator:@TASK@"] .cli-stamp');
  if (!(await until(pill, 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const item = document.querySelector('#main .inbox-list li[data-ref="operator:@TASK@"]');
  return {pill: text(pill()), state: pill().dataset.cli, blocked: item.hasAttribute("data-blocked"), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
TASKS = """(async () => {@HELPERS@
  await screenShown(8000);
  const pill = () => document.querySelector('#main li.waits-row[data-operator="@TASK@"] .cli-stamp');
  if (!(await until(pill, 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  return {pill: text(pill()), state: pill().dataset.cli, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


def probe(source: str) -> str:
    return source.replace("@HELPERS@", base.HELPERS).replace("@TASK@", TASK)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestCliRunning(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.started = int(time.time() - AGE_MINUTES * 60 - 30)
        started = datetime.datetime.fromtimestamp(self.started, datetime.UTC).isoformat(timespec="seconds")
        mark = {"state": "running", "pid": 4242, "started": started, "host": "elsewhere", "source": "cli"}
        row = {"title": COMMAND, "workdir": str(self.outside), "description": "push the branch", "check": "manual", "status": "queued", "roles": {"Operator": "R", "Skills": "A"}, "cli": mark}
        self.write_council({"rasci.json": {TASK: row}})
        self.page_url = f"http://localhost:{self.port}/"

    def run_steps(self, name: str, view: str, source: str) -> list[dict]:
        steps = [{"width": width, "height": height, "url": f"{self.page_url}?{width}-{name}#{view}", "probe": probe(source), "shot": str(OUT / f"chromium-{width}-{name}.png")} for width, height in WIDTHS]
        data = self.drive(steps, None)
        (OUT / f"chromium-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for result in data["results"]:
            self.assertNotIn("error", result, result)
            self.assertFalse(result["wide"], result)
        return data["results"]

    def aged(self, words: str) -> list[str]:
        """Returns:
            words with each age in minutes the mark had since setUp().
        """
        return [f"{words} · {minutes} min" for minutes in range(AGE_MINUTES, int((time.time() - self.started) // 60) + 1)]

    def test_match_stamps_the_card_running_in_cli_with_its_age(self):
        for found in self.run_steps("match", "tasks/match", MATCH):
            self.assertIn("in CLI", found["stamp"])
            self.assertIn(found["note"], self.aged("in CLI"))

    def test_waits_on_operator_shows_the_running_pill_and_greys_the_row(self):
        for found in self.run_steps("waits", "tasks/operator", WAITS):
            self.assertIn(found["pill"], self.aged("RUNNING · in CLI"))
            self.assertEqual((found["state"], found["blocked"]), ("running", True))

    def test_the_tasks_list_shows_the_running_pill(self):
        for found in self.run_steps("tasks", "tasks/list", TASKS):
            self.assertIn(found["pill"], self.aged("RUNNING · in CLI"))
            self.assertEqual(found["state"], "running")

    def test_the_hub_refuses_the_release_while_the_mark_lives(self):
        digest = hashlib.sha256(COMMAND.encode()).hexdigest()
        self.assertEqual(self.approve([self.entry("operator", TASK, "", digest)], None)[0], 409)
        inbox = {item["id"]: item for item in self.snapshot()["inbox"]}
        self.assertEqual((inbox[TASK]["runnable"], inbox[TASK]["deniable"], inbox[TASK]["blocked_by"]), (False, False, "cli"))


if __name__ == "__main__":
    unittest.main()
