from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import match_deck_kit as deck_kit
from hub_case import HubCase
from hub_support import iso
from kvb_orchestrator import ledger

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-scroll-stays-shots")))
MARK = hashlib.sha256(b"scroll-stays").hexdigest()
PROBE = """(async () => {@HELPERS@
  const card = () => document.querySelector("#main .match-deck .match-card.front");
  const stack = () => document.querySelector("#main .match-stack");
@WALK@@ASK@
  const body = () => card().querySelector(".match-focus-body");
  const look = () => ({page: card().dataset.page, top: Math.round(body().scrollTop), max: body().scrollHeight - body().clientHeight});
  if (!(await until(() => card() && card().dataset.card === "@CARD@", 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const found = {};
  if (!(await turnTo("e", 0)) || !(await turnTo("s", 1))) {
    return {error: `no file mode: ${JSON.stringify(card() && card().dataset)}`};
  }
  await sleep(400);
  found.placed = look();
  const drawn = body();
  for (let step = 0; step < 6; step += 1) {
    drawn.dispatchEvent(new WheelEvent("wheel", {deltaY: 100, bubbles: true, cancelable: true}));
    drawn.scrollTop += 100;
    await sleep(60);
  }
  await sleep(1500);
  found.wheeled = look();
  await askOpened("@MARK@");
  found.redrawn = Boolean(await until(() => card() && card().dataset.card === "@CARD@" && body() !== drawn, 30000));
  await sleep(1500);
  found.after = look();
  deckKey("e");
  await until(() => stack().dataset.focus === "false", 3000);
  return found;
})()"""


def patch(lines: int) -> str:
    """Args:
        lines: the context lines of the file.

    Returns:
        A one-hunk patch of the lines with one added line after line 3.
    """
    rows = [f"@@ -1,{lines} +1,{lines + 1} @@"] + [f" line {number}" for number in range(1, lines + 1)]
    rows.insert(4, "+added line")
    return "\n".join(rows)


def plain(path: str, lines: int) -> dict:
    """Args:
        path: the file's path.
        lines: its context lines.

    Returns:
        A diff file of one hunk.
    """
    return {"path": path, "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": patch(lines), "note": ""}


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchScrollStays(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.now = time.time()
        self.write_council({"work/s1/claim.json": {"office": "work/s1", "session": "s1", "runtime": "claude", "name": "Skills session", "since": iso(self.now - 86400), "beat": self.now, "work": "match"}})
        self.html = self.page("scroll.html", "<!doctype html><title>p</title>")
        self.front = self.review("feat: long last", "feature/scroll-a", [plain("src/a1.py", 300), plain("tests/test_a2.py", 600)], self.now - 300)

    def review(self, title: str, branch: str, diff: list[dict], born: float) -> str:
        """Args:
            title: the review's title.
            branch: its branch, one per card so no review supersedes another.
            diff: its files.
            born: when it was requested, which orders the deck.

        Returns:
            Its Match card id.
        """
        with mock.patch.object(ledger, "stamp", return_value=iso(born)):
            result = self.tool("review_request", {**self.arguments(title, "", self.html), **self.branched(branch), "agent": "Skills", "diff": diff})
        self.assertFalse(result["isError"], result)
        return f"review:{result['structuredContent']['id']}"

    def test_chromium_keeps_the_hand_scrolled_place_on_the_last_file_through_a_redraw(self):
        flow = PROBE.replace("@HELPERS@", base.HELPERS).replace("@WALK@", deck_kit.WALK).replace("@ASK@", deck_kit.ASK_OPENED).replace("@CARD@", self.front).replace("@MARK@", MARK)
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?scroll#tasks/match", "wait": 1500, "probe": flow, "shot": str(OUT / "chromium-scroll.png")}
        arrive = lambda: self.review("feat: arrives", "feature/scroll-b", [plain("src/b1.py", 20)], self.now - 100)
        with deck_kit.on_opened_ask(self.httpd.hub, MARK, arrive):
            data = self.drive([step], None)
        (OUT / "chromium-scroll.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertTrue(found["redrawn"], found)
        self.assertGreater(found["wheeled"]["top"], found["placed"]["top"] + 300, found)
        self.assertEqual(found["wheeled"]["page"], "1", found)
        self.assertEqual(found["after"]["page"], "1", found)
        self.assertLessEqual(abs(found["after"]["top"] - found["wheeled"]["top"]), 2, found)


if __name__ == "__main__":
    unittest.main()
