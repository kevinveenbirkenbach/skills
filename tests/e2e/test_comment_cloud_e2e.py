"""Exercise requirement 132 in a browser: rejects feed the answer cloud, its chips append, Forget drops one, ↑ and 🕘 recall."""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import iso
from kvb_orchestrator import ledger

OUT = Path(os.environ.get("E2E_OUT", "/tmp/hub-132-shots"))
TITLES = [f"feat: change {number}" for number in range(1, 5)]
ANSWERS = ["fix the gate first", "fix the gate first", "rebase onto main"]
FLOW = """(async () => {@HELPERS@
  window.localStorage.removeItem("kvb-orchestrator.answers");
  const card = () => document.querySelector("#main .match-card.front");
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const sheet = () => document.getElementById("sheet");
  const key = (target, word, extra) => target.dispatchEvent(new KeyboardEvent("keydown", {key: word, bubbles: true, cancelable: true, ...extra}));
  const settle = () => sleep(650);
  const field = () => sheet().querySelector("textarea.match-feedback");
  const cloud = () => sheet().querySelector(".answer-cloud");
  const chips = () => all(".answer-chip", sheet()).map((chip) => ({text: text(chip), step: chip.dataset.step, size: parseFloat(getComputedStyle(chip).fontSize), height: Math.round(chip.getBoundingClientRect().height)}));
  const type = (words) => {
    field().value = words;
    field().dispatchEvent(new Event("input", {bubbles: true}));
  };
  const found = {};
  for (const words of @ANSWERS@) {
    document.activeElement.blur();
    key(document.body, "a");
    if (!(await until(field, 3000))) {
      return {error: "no reject sheet", main: text(document.getElementById("main")).slice(0, 300)};
    }
    type(words);
    sheet().querySelector(".match-feedback-reject").click();
    await settle();
  }
  document.activeElement.blur();
  key(document.body, "a");
  await until(field, 3000);
  const box = cloud().getBoundingClientRect();
  const body = sheet().querySelector(".sheet-body, .sheet-box, [role=dialog]") || sheet();
  found.cloud = {chips: chips(), width: Math.round(box.width), body: Math.round(body.getBoundingClientRect().width), centred: getComputedStyle(cloud()).justifyContent,
    cap: parseFloat(getComputedStyle(cloud()).maxHeight) <= window.innerHeight * 0.4 + 1, scroll: getComputedStyle(cloud()).overflowY, page: document.documentElement.scrollWidth <= window.innerWidth};
  type("");
  all(".answer-chip", sheet())[0].click();
  all(".answer-chip", sheet())[1].click();
  found.appended = field().value;
  const forget = all(".answer-chip", sheet()).find((chip) => chip.dataset.answer === "rebase onto main");
  const spot = forget.getBoundingClientRect();
  forget.dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true, clientX: spot.left + 4, clientY: spot.top + 4}));
  const item = await until(() => all(".ctx-menu .ctx-item").find((node) => text(node.querySelector(".ctx-label")) === "Forget"), 2000);
  found.menu = Boolean(item);
  if (item) {
    item.click();
  }
  await sleep(200);
  found.forgot = chips().map((chip) => chip.text);
  type("");
  field().focus();
  key(field(), "ArrowUp");
  found.up = field().value;
  type("");
  const clock = sheet().querySelector(".answer-recall");
  found.clock = clock ? clock.getAttribute("aria-label") : null;
  if (clock) {
    clock.click();
  }
  const list = await until(() => document.querySelector('.slash-list[aria-label="Earlier answers"]'), 2000);
  found.list = list ? all(".slash-option strong", list).map(text) : null;
  if (list) {
    key(field(), "Enter");
  }
  found.picked = field().value;
  found.listGone = !document.querySelector(".slash-list");
  key(field(), "r", {ctrlKey: true});
  found.ctrlR = Boolean(document.querySelector('.slash-list[aria-label="Earlier answers"]'));
  key(field(), "Escape");
  found.decided = Number(text(document.querySelector("#main .match-tally")));
  return found;
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestCommentCloud(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        self.write_council({"work/s1/claim.json": {"office": "work/s1", "session": "s1", "runtime": "claude", "name": "Skills session", "since": iso(now - 86400), "beat": now, "work": "match"}})
        for number, title in enumerate(TITLES):
            page = self.page(f"cloud{number}.html", "<!doctype html><title>p</title>")
            arguments = {**self.arguments(title, "", page), "worktree": f"/repo/.worktrees/feature/cloud-{number}", "branch": f"feature/cloud-{number}", "agent": "Skills"}
            with mock.patch.object(ledger, "stamp", return_value=iso(now - 600 + number)):
                result = self.tool("review_request", arguments)
            self.assertFalse(result["isError"], result)

    def check(self, found: dict) -> None:
        """Args:
            found: what FLOW returned for one viewport.
        """
        self.assertNotIn("error", found, found)
        chips = found["cloud"]["chips"]
        self.assertEqual([(chip["text"], chip["step"]) for chip in chips], [("fix the gate first", "4"), ("rebase onto main", "1")], found)
        self.assertGreater(chips[0]["size"], chips[1]["size"], found)
        self.assertEqual(chips[0]["height"], chips[1]["height"], found)
        self.assertEqual(found["cloud"]["centred"], "center", found)
        self.assertLessEqual(abs(found["cloud"]["width"] - found["cloud"]["body"]), 48, found)
        self.assertEqual((found["cloud"]["cap"], found["cloud"]["scroll"], found["cloud"]["page"]), (True, "auto", True), found)
        self.assertEqual(found["appended"], "fix the gate first\nrebase onto main", found)
        self.assertTrue(found["menu"], found)
        self.assertEqual(found["forgot"], ["fix the gate first"], found)
        self.assertEqual(found["up"], "fix the gate first", found)
        self.assertEqual(found["clock"], "Earlier answers", found)
        self.assertEqual(found["list"], ["fix the gate first"], found)
        self.assertEqual((found["picked"], found["listGone"], found["ctrlR"]), ("fix the gate first", True, True), found)
        self.assertEqual(found["decided"], 3, found)

    def test_chromium_rejects_feed_the_cloud_chips_append_forget_drops_and_the_history_recalls_at_desktop_and_phone_width(self):
        flow = FLOW.replace("@HELPERS@", base.HELPERS).replace("@ANSWERS@", json.dumps(ANSWERS))
        for width, height in ((1366, 768), (390, 844)):
            with self.subTest(width=width):
                step = {"width": width, "height": height, "url": f"http://localhost:{self.port}/?cloud{width}#tasks/match", "wait": 1500, "probe": flow, "shot": str(OUT / f"chromium-cloud-{width}.png")}
                data = self.drive([step], None)
                (OUT / f"chromium-cloud-{width}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
                self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
                self.check(data["results"][0])


if __name__ == "__main__":
    unittest.main()
