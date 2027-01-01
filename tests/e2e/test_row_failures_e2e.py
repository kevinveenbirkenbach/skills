"""Waits on Operator shows how many rows failed per week and agent, and why (requirement 455)."""

from __future__ import annotations

import datetime
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_e2e_browser import needs_chromium, shots

OUT = shots("hub-455-row-failures-shots")
SIZES = ((1920, 1080), (390, 844))
READ = """(async () => {@HELPERS@
  const fold = () => document.querySelector("#main details.inbox-failed");
  if (!(await until(fold, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const shut = !fold().open;
  fold().querySelector("summary").click();
  await rest();
  fold().scrollIntoView();
  const lines = all("tr", fold()).map((row) => all("th, td", row).map(text));
  const cut = all("th, td", fold()).filter((cell) => cell.scrollWidth > cell.clientWidth + 1).map(text);
  return {shut, open: fold().open, summary: text(fold().querySelector("summary")), lines, cut, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


def failed(day: str, word: str, agent: str) -> dict:
    return {"ts": int(datetime.datetime.fromisoformat(f"{day}T12:00:00+00:00").timestamp()), "word": word, "agents": [agent]}


@needs_chromium
class TestRowFailures(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        rows = {
            "operator/push": [failed("2026-12-21", "remote changed", "Skills"), failed("2026-12-22", "remote changed", "Skills"), failed("2026-12-22", "right missing", "Skills")],
            "operator/deploy": [failed("2026-12-23", "program failed", "Infrastructure"), failed("2026-12-15", "check missed it", "Skills")],
        }
        self.write_council({"rasci.json": {task: {"title": "true", "status": "done", "workdir": str(self.outside), "description": "d", "check": "done", "roles": {"Skills": "A", "Operator": "R"}, "failures": found} for task, found in rows.items()}})
        self.base = f"http://{self.host}/"

    def test_chromium_opens_the_failed_rows_per_week_at_1920_and_390(self):
        probe = READ.replace("@HELPERS@", base.HELPERS)
        steps = [{"width": width, "height": height, "url": f"{self.base}?{width}#tasks/operator", "probe": probe, "shot": str(OUT / f"chromium-{width}.png")} for width, height in SIZES]
        data = self.drive(steps, None)
        (OUT / "chromium.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (width, _), found in zip(SIZES, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual((found["shut"], found["open"], found["cut"], found["wide"]), (True, True, [], False), found)
                self.assertEqual(found["summary"], "Failed rows per week (newest 2026-W52, 2 agents)")
                self.assertEqual(found["lines"], [
                    ["Week", "Agent", "Failed", "Why"], ["2026-W52", "Infrastructure", "1", "1 program failed"], ["2026-W52", "Skills", "3", "2 remote changed, 1 right missing"], ["2026-W51", "Skills", "1", "1 check missed it"],
                ])


if __name__ == "__main__":
    unittest.main()
