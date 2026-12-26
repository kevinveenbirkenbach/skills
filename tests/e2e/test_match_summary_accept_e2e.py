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

import test_match_release_card_e2e as deck
from kvb_orchestrator import batches

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-summary-accept-shots")))
WALK = """(async () => {@HELPERS@@CARD@@STEPS@
  if (location.hash !== "#tasks/match") {
    location.hash = "#tasks/match";
  }
  await screenShown(8000);
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  for (let tries = 0; tries < 10 && card().dataset.card !== "@COMMIT@"; tries += 1) {
    const id = card().dataset.card;
    key("q");
    await until(() => card() && card().dataset.card !== id, 3000);
    await sleep(200);
  }
  if (card().dataset.card !== "@COMMIT@") {
    return {error: "Q never brought the commit card"};
  }
  await sleep(600);
  const shifted = (name) => document.body.dispatchEvent(new KeyboardEvent("keydown", {key: name, shiftKey: true, bubbles: true, cancelable: true}));
  const accept = () => document.querySelector("#main .match-stack .match-actions .match-accept");
  const look = () => ({summary: card().dataset.summary || null, front: card().dataset.card, disabled: accept().disabled, seen: accept().dataset.seen || null,
    ready: accept().hasAttribute("data-ready"), verdicts: all(".match-focus-row", card()).map((row) => row.dataset.verdict)});
  document.activeElement.blur();
  key("e");
  await until(() => card() && card().dataset.focus === "true", 3000);
  await sleep(700);
  const files = all(".match-focus-stream > .match-file", card()).length;
  for (let step = 0; step < files; step += 1) {
    key("@WALK@");
    if (@GAP@) {
      await sleep(@GAP@);
    }
  }
  await sleep(900);
  const found = {files, summary: look()};
  @AFTER@
  return found;
})()"""
SPACE = """key(" ");
  await until(() => card() && card().dataset.card !== "@COMMIT@", 3000);
  found.space = {front: card() ? card().dataset.card : null, focus: document.querySelector("#main .match-stack").dataset.focus};"""
TABS = """key("Tab");
  await sleep(500);
  found.tab = look();
  shifted("Tab");
  await sleep(500);
  found.untab = look();
  key("Tab");
  await sleep(500);
  found.again = look();
  key("Tab");
  await until(() => card() && card().dataset.card !== "@COMMIT@", 3000);
  found.accepted = card() ? card().dataset.card : null;"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchSummaryAccept(deck.ReleaseDeck):
    def walk(self, name: str, walk: str, gap: int, after: str) -> dict:
        """Args:
            name: the shot and json name.
            walk: the key that turns each file page, d to judge it fine or s to step on without a verdict.
            gap: milliseconds between two presses, 0 for every press in one task, before any frame.
            after: the script run on the summary page.

        Returns:
            What WALK found.
        """
        OUT.mkdir(parents=True, exist_ok=True)
        script = WALK.replace("@WALK@", walk).replace("@GAP@", str(gap)).replace("@AFTER@", after)
        step = {"width": 1366, "height": 900, "url": f"{self.base}?{name}#tasks/match", "wait": 1500, "shot": str(OUT / f"chromium-{name}.png"), "probe": deck.probe(script, commit=f"review:{self.commit}")}
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive([step], self.authenticator(), init=deck.INIT)
        (OUT / f"chromium-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error and "403" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        return found

    def test_chromium_space_on_the_summary_accepts_after_d_presses_faster_than_a_frame_without_the_card_view(self):
        found = self.walk("space-fast", "d", 0, SPACE)
        commit = f"review:{self.commit}"
        self.assertEqual(found["summary"], {"summary": "true", "front": commit, "disabled": False, "seen": "all", "ready": False, "verdicts": ["fine"] * found["files"]}, found)
        self.assertNotEqual(found["space"]["front"], commit, found)

    def test_chromium_on_the_summary_tab_releases_the_read_files_shift_tab_takes_it_back_and_tab_again_accepts(self):
        found = self.walk("tab-tab", "s", 400, TABS)
        commit = f"review:{self.commit}"
        files = found["files"]
        unready = {"summary": "true", "front": commit, "disabled": False, "seen": "all", "ready": False, "verdicts": ["open"] * files}
        ready = {**unready, "ready": True, "verdicts": ["fine"] * files}
        self.assertEqual((found["summary"], found["tab"], found["untab"], found["again"]), (unready, ready, unready, ready), found)
        self.assertNotEqual(found["accepted"], commit, found)


if __name__ == "__main__":
    unittest.main()
