from __future__ import annotations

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
import test_home_dashboard_e2e as dash
from hub_case import HubCase
from hub_support import iso
from kvb_orchestrator import ledger

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-246-shots")))
FIRST = [f"src/f{number}.py" for number in range(1, 5)]
SECOND = [f"lib/g{number}.py" for number in range(1, 4)]
FLOW = """(async () => {@HELPERS@@HOME_KIT@
  const card = () => document.querySelector("#main .match-card.front");
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(300);
  const stack = () => document.querySelector("#main .match-stack");
  const key = (word) => document.body.dispatchEvent(new KeyboardEvent("keydown", {key: word, bubbles: true, cancelable: true}));
  const words = () => (card() && card().querySelector(".match-page-words") ? text(card().querySelector(".match-page-words")) : null);
  const dots = () => (card() ? all(".match-dot", card()).map((dot) => dot.dataset.verdict) : []);
  const mode = () => ({focus: stack().dataset.focus, front: card() ? card().dataset.card : null, words: words()});
  const stroke = async (word) => {
    key(word);
    await sleep(350);
    return mode();
  };
  document.activeElement.blur();
  const found = {start: mode()};
  found.eOpen = await stroke("e");
  found.eClose = await stroke("e");
  found.enterOpen = await stroke("Enter");
  found.escClose = await stroke("Escape");
  await stroke("e");
  await stroke("d");
  found.judged = {words: words(), dots: dots()};
  await stroke("Backspace");
  found.takenBack = {words: words(), dots: dots()};
  await stroke("PageDown");
  found.skipped = {words: words(), dots: dots()};
  key("s");
  await until(() => (words() || "").startsWith("3/"), 4000);
  found.sNext = mode();
  key("w");
  await until(() => (words() || "").startsWith("2/"), 4000);
  found.wBack = mode();
  found.wClose = await stroke("e");
  await ViewStore.update("home.pins", () => [{kind: "panel", id: "tasks/match", w: 12, h: 8}]);
  await go("#home");
  const matchTile = await until(() => tile("panel:tasks/match"), 8000);
  if (!matchTile || !(await until(() => matchTile.querySelector(".match-card.front"), 6000))) {
    return {...found, error: "no Match tile on Home"};
  }
  document.activeElement.blur();
  const tileFocus = () => matchTile.querySelector(".match-stack").dataset.focus;
  key("e");
  await until(() => tileFocus() === "true", 3000);
  found.homeOpen = {focus: tileFocus(), words: matchTile.querySelector(".match-page-words") ? text(matchTile.querySelector(".match-page-words")) : null};
  key("e");
  await until(() => tileFocus() === "false", 3000);
  found.homeClose = tileFocus();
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


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchEKey(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def review(self, title: str, branch: str, files: list[str], age: float) -> str:
        """Args:
            title: the commit title of the card.
            branch: its branch, one per card so neither supersedes the other.
            files: the paths of its diff.
            age: seconds since it was asked, the older card first in the deck.

        Returns:
            The card id, review:<id>.
        """
        diff = [{"path": path, "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": patch(6), "note": ""} for path in files]
        page = self.page(f"{branch.replace('/', '-')}.html", "<!doctype html><title>p</title>")
        arguments = {**self.arguments(title, "", page), **self.branched(branch), "agent": "Skills", "diff": diff}
        with mock.patch.object(ledger, "stamp", return_value=iso(time.time() - age)):
            result = self.tool("review_request", arguments)
        self.assertFalse(result["isError"], result)
        return f"review:{result['structuredContent']['id']}"

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        self.write_council({"work/s1/claim.json": {"office": "work/s1", "session": "s1", "runtime": "claude", "name": "Skills session", "since": iso(now - 86400), "beat": now, "work": "match"}})
        self.first = self.review("feat: four files", "feature/e-one", FIRST, 240)
        self.second = self.review("feat: three files", "feature/e-two", SECOND, 120)

    def check(self, found: dict) -> None:
        """Args:
            found: what FLOW returned for one viewport.
        """
        self.assertNotIn("error", found, found)
        first = found["start"]["front"]
        self.assertIn(first, (self.first, self.second), found)
        files = {self.first: FIRST, self.second: SECOND}
        opened = f"1/{len(files[first])} {files[first][0]}"
        self.assertEqual(found["start"], {"focus": "false", "front": first, "words": None}, found)
        self.assertEqual(found["eOpen"], {"focus": "true", "front": first, "words": opened}, found)
        self.assertEqual(found["eClose"], {"focus": "false", "front": first, "words": None}, found)
        self.assertEqual(found["enterOpen"], {"focus": "true", "front": first, "words": opened}, found)
        self.assertEqual(found["escClose"], {"focus": "false", "front": first, "words": None}, found)
        count = len(files[first])
        self.assertEqual(found["judged"], {"words": f"2/{count} {files[first][1]}", "dots": ["fine", *["open"] * (count - 1), "summary"]}, found)
        self.assertEqual(found["takenBack"], {"words": opened, "dots": [*["open"] * count, "summary"]}, found)
        self.assertEqual(found["skipped"], {"words": f"2/{count} {files[first][1]}", "dots": [*["open"] * count, "summary"]}, found)
        self.assertEqual(found["sNext"], {"focus": "true", "front": first, "words": f"3/{count} {files[first][2]}"}, found)
        self.assertEqual(found["wBack"], {"focus": "true", "front": first, "words": f"2/{count} {files[first][1]}"}, found)
        self.assertEqual(found["wClose"], {"focus": "false", "front": first, "words": None}, found)
        self.assertEqual(found["homeOpen"]["focus"], "true", found)
        self.assertRegex(found["homeOpen"]["words"] or "", r"^1/\d+ ", found)
        self.assertEqual(found["homeClose"], "false", found)

    def test_chromium_e_toggles_file_mode_w_s_step_its_files_on_the_match_screen_and_the_home_tile(self):
        flow = FLOW.replace("@HELPERS@", base.HELPERS).replace("@HOME_KIT@", dash.HOME)
        for width, height in ((1366, 768), (390, 844)):
            with self.subTest(width=width):
                step = {"width": width, "height": height, "url": f"http://localhost:{self.port}/?ekey{width}#tasks/match", "wait": 1500, "probe": flow, "shot": str(OUT / f"chromium-e-key-{width}.png")}
                data = self.drive([step], None)
                (OUT / f"chromium-e-key-{width}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
                self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
                self.check(data["results"][0])


if __name__ == "__main__":
    unittest.main()
