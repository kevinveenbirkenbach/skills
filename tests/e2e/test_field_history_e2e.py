"""Exercise requirement 141 in a browser: a sheet field and a one-line field recall their own history, the reject sheet shows the cloud."""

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

OUT = Path(os.environ.get("E2E_OUT", "/tmp/hub-141-shots"))
SHEET = """(async () => {@HELPERS@
  window.localStorage.removeItem("kvb-orchestrator.answers");
  window.localStorage.removeItem("kvb-orchestrator.answers.stream-search");
  const card = () => document.querySelector("#main .match-card.front");
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const sheet = () => document.getElementById("sheet");
  const key = (target, word, extra) => target.dispatchEvent(new KeyboardEvent("keydown", {key: word, bubbles: true, cancelable: true, ...extra}));
  const field = () => sheet().querySelector("textarea.match-feedback");
  document.activeElement.blur();
  key(document.body, "a");
  await until(field, 3000);
  field().value = "rebase onto main first";
  field().dispatchEvent(new Event("input", {bubbles: true}));
  sheet().querySelector(".match-feedback-reject").click();
  await sleep(700);
  document.activeElement.blur();
  key(document.body, "a");
  await until(field, 3000);
  const found = {cloud: all(".answer-cloud .answer-chip", sheet()).map((chip) => chip.dataset.answer), clock: Boolean(sheet().querySelector(".answer-recall"))};
  field().value = "";
  field().focus();
  key(field(), "ArrowUp");
  found.up = field().value;
  found.wide = document.documentElement.scrollWidth > innerWidth + 1;
  return found;
})()"""
LINE = """(async () => {@HELPERS@
  const search = () => document.querySelector('input[data-history="stream-search"]');
  if (!(await until(search, 8000))) {
    return {error: "no stream search"};
  }
  const key = (target, word, extra) => target.dispatchEvent(new KeyboardEvent("keydown", {key: word, bubbles: true, cancelable: true, ...extra}));
  search().focus();
  search().value = "kind:radio";
  search().dispatchEvent(new Event("input", {bubbles: true}));
  search().dispatchEvent(new Event("change", {bubbles: true}));
  search().value = "";
  search().dispatchEvent(new Event("input", {bubbles: true}));
  const frame = search().closest(".mic-line");
  const found = {clock: Boolean(frame && frame.querySelector(".answer-recall")), cloud: Boolean(frame && frame.parentElement.querySelector(".answer-cloud"))};
  key(search(), "ArrowUp");
  found.up = search().value;
  search().value = "";
  key(search(), "r", {ctrlKey: true});
  const list = await until(() => document.querySelector('.slash-list[aria-label="Earlier answers"]'), 2000);
  found.list = list ? all(".slash-option strong", list).map(text) : null;
  found.noReason = found.list ? !found.list.includes("rebase onto main first") : null;
  key(search(), "Escape");
  found.wide = document.documentElement.scrollWidth > innerWidth + 1;
  return found;
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestFieldHistory(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        self.write_council({"work/s1/claim.json": {"office": "work/s1", "session": "s1", "runtime": "claude", "name": "Skills session", "since": iso(now - 86400), "beat": now, "work": "match"}})
        for number in range(4):
            page = self.page(f"history{number}.html", "<!doctype html><title>p</title>")
            arguments = {**self.arguments(f"feat: history {number}", "", page), "worktree": f"/repo/.worktrees/feature/history-{number}", "branch": f"feature/history-{number}", "agent": "Skills"}
            with mock.patch.object(ledger, "stamp", return_value=iso(now - 600 + number)):
                result = self.tool("review_request", arguments)
            self.assertFalse(result["isError"], result)

    def test_chromium_recalls_a_sheet_field_and_a_one_line_field_by_kind_and_shows_the_reject_cloud_at_desktop_and_phone_width(self):
        for width, height in ((1920, 1080), (390, 844)):
            with self.subTest(width=width):
                url = f"http://localhost:{self.port}/?history{width}"
                steps = [
                    {"width": width, "height": height, "url": f"{url}#tasks/match", "wait": 1500, "probe": SHEET.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / f"chromium-sheet-{width}.png")},
                    {"width": width, "height": height, "url": f"{url}#stream", "wait": 1500, "probe": LINE.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / f"chromium-line-{width}.png")},
                ]
                data = self.drive(steps, None)
                (OUT / f"chromium-history-{width}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
                self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
                sheet, line = data["results"]
                self.assertNotIn("error", sheet, sheet)
                self.assertEqual((sheet["cloud"], sheet["clock"], sheet["up"], sheet["wide"]), (["rebase onto main first"], True, "rebase onto main first", False), sheet)
                self.assertNotIn("error", line, line)
                self.assertEqual((line["clock"], line["cloud"], line["up"], line["list"], line["noReason"], line["wide"]), (True, False, "kind:radio", ["kind:radio"], True, False), line)


if __name__ == "__main__":
    unittest.main()
