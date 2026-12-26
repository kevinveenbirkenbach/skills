"""Requirement 183 in Chromium: Reject on a FAILED card in Match drops it at once as Drop (failed), without a sheet; the
release signs its dismissal with scope failed, operator.py dismiss takes the row off the register, and a reload shows
the card no more."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import REPO_ROOT
from kvb_orchestrator import batches
from kvb_orchestrator.register import REGISTER, failed_row, read_register
from kvb_orchestrator.skill_scripts import Scripts

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-183-failed-drop-shots")))
TASK = "operator/broke"
CARD = f"operator:{TASK}"
FLOW = """(async () => {@HELPERS@
  const posted = [];
  const send = window.fetch.bind(window);
  window.fetch = async (path, init) => {
    if (["/api/sign", "/api/inbox/approve"].includes(String(path))) {
      posted.push([String(path), JSON.parse(init.body).items.map((item) => [item.kind, item.target || null, item.id, item.scope || null])]);
    }
    return send(path, init);
  };
  const sheet = document.getElementById("sheet");
  let opened = false;
  new MutationObserver(() => {
    opened = opened || !sheet.hidden;
  }).observe(sheet, {attributes: true, attributeFilter: ["hidden"]});
  const card = () => document.querySelector("#main .match-card.front");
  const front = () => (card() ? card().dataset.card : null);
  if (!(await until(() => front() === "@CARD@", 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const stamp = card().querySelector(".match-stamp");
  const found = {stamp: stamp ? [text(stamp), stamp.dataset.stamp] : null};
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "a", bubbles: true, cancelable: true}));
  await until(() => front() !== "@CARD@", 3000);
  await sleep(300);
  found.sheet = opened;
  found.rows = all("#main .match-decision").map((row) => [row.dataset.card, row.dataset.verdict, text(row.querySelector(".match-verdict"))]);
  const shown = new Set(all("#toasts .toast"));
  document.querySelector("#main .match-release").click();
  found.toast = await until(() => all("#toasts .toast").filter((node) => !shown.has(node)).map(text).find((entry) => entry.startsWith("Release")), 15000);
  found.emptied = Boolean(await until(() => document.querySelector("#main .match-stack .empty"), 15000));
  found.posted = posted;
  return found;
})()"""
AGAIN = """(async () => {@HELPERS@
  await until(() => document.querySelector("#main .match-stack .empty, #main .match-card.front"), 8000);
  const response = await fetch("/api/match", {cache: "no-store"});
  const cards = (await response.json()).cards.map((card) => card.id);
  const front = document.querySelector("#main .match-card.front");
  return {cards, front: front ? front.dataset.card : null, empty: Boolean(document.querySelector("#main .match-stack .empty"))};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchFailedDrop(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        self.claim("s1", "Skills session")
        row = {"title": "git commit", "workdir": str(self.outside), "description": "commit", "check": "manual", "roles": {"Operator": "R"}}
        self.write_council({"rasci.json": {TASK: {**row, "status": "stopped", "failed": {"why": "exit 1", "where": "the console of hub job 8d71"}}}})
        home = self.state / "home"
        home.mkdir()
        self.scripts.run = Scripts(REPO_ROOT / "skills", self.council, home).run

    def still_failed(self) -> bool:
        row = read_register(self.council / REGISTER).get(TASK)
        return row is not None and failed_row(TASK, row)

    def test_chromium_reject_drops_a_failed_card_and_the_release_takes_it_off_for_good(self):
        OUT.mkdir(parents=True, exist_ok=True)
        flow = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?183#tasks/match", "wait": 1500, "probe": FLOW.replace("@HELPERS@", base.HELPERS).replace("@CARD@", CARD), "shot": str(OUT / "chromium-1366-dropped.png")}
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive([flow], self.authenticator())
            self.settle(lambda: not self.still_failed())
        again = self.drive([{"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?183-again#tasks/match", "wait": 1500, "probe": AGAIN.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-1366-again.png")}], None)
        (OUT / "chromium-failed-drop.json").write_text(json.dumps({"release": data, "again": again}, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["stamp"], ["FAILED", "failed"], found)
        self.assertFalse(found["sheet"], found)
        self.assertEqual(found["rows"], [[CARD, "drop", "Drop (failed)"]], found)
        self.assertNotIn("not possible", found["toast"], found)
        self.assertTrue(found["emptied"], found)
        self.assertEqual([path for path, _ in found["posted"]], ["/api/sign", "/api/inbox/approve"], found)
        self.assertEqual(found["posted"][1][1], [["dismiss", "operator", TASK, "failed"]], found)
        shown = again["results"][0]
        self.assertNotIn(CARD, shown["cards"], shown)
        self.assertEqual((shown["front"], shown["empty"]), (None, True), shown)
        self.assertFalse(self.still_failed())


if __name__ == "__main__":
    unittest.main()
