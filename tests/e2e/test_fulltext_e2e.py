"""Exercise requirement 158 in a browser: hover, select, Copy and Esc on a Match headline and a shortened path at 1920 and 390."""

from __future__ import annotations

import json
import os
import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import ASK

OUT = Path(os.environ.get("E2E_OUT", "/tmp/hub-158-fulltext-shots"))
WIDTHS = ((1920, 1080), (390, 844))
QUESTION = "Which of the two release plans should the hub follow? " + "Plan detail " * 95 + "and that is the end."
CWD = "/home/op/Repositories/github.com/example-organisation/a-repository-with-a-rather-long-name/worktrees/feature/tooltip"
PROBE = """(async () => {@HELPERS@
  const target = await until(() => document.querySelector(@SELECTOR@), 15000);
  if (!target) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  target.scrollIntoView({block: "center"});
  let copied = "";
  navigator.clipboard.writeText = async (value) => {
    copied = value;
  };
  const tip = () => document.getElementById("fulltext");
  const shown = () => tip() && !tip().hidden;
  target.dispatchEvent(new PointerEvent("pointerover", {bubbles: true, pointerType: "mouse"}));
  const early = shown();
  if (!(await until(shown, 2000))) {
    return {error: "no tooltip after hover"};
  }
  const body = tip().querySelector(".fulltext-body");
  const box = tip().getBoundingClientRect();
  const range = document.createRange();
  range.selectNodeContents(body);
  getSelection().removeAllRanges();
  getSelection().addRange(range);
  const selected = getSelection().toString().length;
  target.dispatchEvent(new PointerEvent("pointerout", {bubbles: true, pointerType: "mouse", relatedTarget: tip()}));
  tip().dispatchEvent(new PointerEvent("pointerover", {bubbles: true, pointerType: "mouse"}));
  tip().dispatchEvent(new PointerEvent("pointerenter", {pointerType: "mouse"}));
  await sleep(500);
  const stays = shown();
  tip().querySelector(".fulltext-copy").click();
  await sleep(100);
  const copyWord = text(tip().querySelector(".fulltext-copy"));
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  await sleep(100);
  const look = getComputedStyle(body);
  return {early, full: body.textContent, selected, copied, copyWord, stays, closed: !shown(), mono: look.fontFamily.toLowerCase().includes("mono"),
    inside: box.left >= 0 && box.top >= 0 && box.right <= innerWidth + 1 && box.bottom <= innerHeight + 1, width: box.width / innerWidth, title: target.getAttribute("title")};
})()"""


class FullTextCase(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    selector = ""
    name = ""

    def walk(self) -> list[dict]:
        OUT.mkdir(parents=True, exist_ok=True)
        local = f"http://localhost:{self.port}/"
        found = []
        for width, height in WIDTHS:
            steps = [{"width": width, "height": height, "url": f"{local}?{width}#tasks/match", "wait": 1500,
                      "probe": PROBE.replace("@HELPERS@", base.HELPERS).replace("@SELECTOR@", json.dumps(f"#main .match-card.front {self.selector}")),
                      "shot": str(OUT / f"chromium-{width}-{self.name}.png")}]
            data = self.drive(steps, self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
            (OUT / f"chromium-{width}-{self.name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
            self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
            found.append(data["results"][0])
        return found

    def check(self, result: dict, full: str, mono: bool) -> None:
        self.assertNotIn("error", result, result)
        self.assertFalse(result["early"], result)
        self.assertEqual(result["full"], full)
        self.assertEqual((result["selected"], result["copied"], result["copyWord"]), (len(full), full, "Copied"), result)
        self.assertEqual((result["stays"], result["closed"], result["inside"], result["mono"]), (True, True, True, mono), result)
        self.assertLessEqual(result["width"], 0.61, result)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestHeadlineTooltip(FullTextCase):
    selector = ".match-title"
    name = "headline"

    def setUp(self):
        super().setUp()
        self.claim("s4", "Stage session")
        status, _, body = self.post_json("/api/decisions", {"question": QUESTION, "options": [{"label": "Plan A", "description": "a"}, {"label": "Plan B", "description": "b"}], "session": "s4", "timeout": 3600, "multi": False}, self.local())
        self.assertEqual(status, 201, body)

    def test_chromium_shows_all_1200_characters_of_a_decision_headline_at_1920_and_390(self):
        self.assertGreaterEqual(len(QUESTION), 1200)
        for result in self.walk():
            self.check(result, QUESTION, False)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestPathTooltip(FullTextCase):
    selector = '.match-where[data-place="worktree"]'
    name = "path"

    def setUp(self):
        super().setUp()
        self.claim("s1", "Skills session")
        self.create_ask({**ASK, "cwd": CWD, "timeout": 3600})

    def test_chromium_shows_the_whole_worktree_path_in_monospace_at_1920_and_390(self):
        for result in self.walk():
            self.check(result, CWD, True)


if __name__ == "__main__":
    unittest.main()
