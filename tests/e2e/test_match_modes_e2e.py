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
import match_deck_kit as deck_kit
from hub_case import HubCase
from hub_support import iso
from kvb_orchestrator import ledger

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-246-modes-shots")))
WIDTHS = ((1366, 768), (390, 844))
COMMON = """
  const card = () => document.querySelector("#main .match-deck .match-card.front");
  const stack = () => document.querySelector("#main .match-stack");
  const tally = () => text(document.querySelector(".match-tally"));
  const key = (word, repeat) => {
    if (document.activeElement && document.activeElement !== document.body) {
      document.activeElement.blur();
    }
    return document.body.dispatchEvent(new KeyboardEvent("keydown", {key: word, repeat: Boolean(repeat), bubbles: true, cancelable: true}));
  };
  const chip = () => (card() ? card().querySelector(".match-mode") : null);
  const view = () => ({focus: stack().dataset.focus, front: card() ? card().dataset.card : null, page: card() ? card().dataset.page || null : null, summary: card() ? card().dataset.summary || null : null, chip: chip() ? chip().getAttribute("aria-label") : null});
  const press = async (word, done, repeat) => {
    key(word, repeat);
    await until(() => card() && !card().dataset.fly && done(view()) && pageSeen(card().dataset.page), 3000);
    return view();
  };
""" + deck_kit.WALK
CARDS = """(async () => {@HELPERS@@COMMON@
  if (!(await until(() => card() && card().dataset.card === "@A@", 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const found = {start: view(), walk: []};
  for (const [word, id] of [["s", "@B@"], ["s", "@C@"], ["w", "@B@"], ["w", "@A@"]]) {
    found.walk.push([word, (await press(word, (now) => now.front === id)).front, view().focus]);
  }
  found.tally = tally();
  return found;
})()"""
KEEP = """(async () => {@HELPERS@@COMMON@
  const found = {};
  await press("e", (now) => now.focus === "true");
  await press("s", (now) => now.page === "1");
  await press("s", (now) => now.page === "2");
  const body = () => card().querySelector(".match-focus-body");
  await sleep(300);
  body().scrollTop += 240;
  await sleep(300);
  found.before = {...view(), top: Math.round(body().scrollTop)};
  window.dispatchEvent(new Event("blur"));
  Object.defineProperty(document, "visibilityState", {configurable: true, get: () => "hidden"});
  document.dispatchEvent(new Event("visibilitychange"));
  await sleep(800);
  delete document.visibilityState;
  document.dispatchEvent(new Event("visibilitychange"));
  window.dispatchEvent(new Event("focus"));
  await sleep(1500);
  found.after = {...view(), top: Math.round(body().scrollTop)};
  await press("e", (now) => now.focus === "false");
  return found;
})()"""
FILES = """(async () => {@HELPERS@@COMMON@
  const found = {};
  found.e = await press("e", (now) => now.focus === "true");
  found.s = (await press("s", (now) => now.page === "1")).page;
  found.w = (await press("w", (now) => now.page === "0")).page;
  found.back = await press("e", (now) => now.focus === "false");
  found.enter = await press("Enter", (now) => now.focus === "true");
  for (let step = 0; step < 6; step += 1) {
    const page = view().page;
    await press("d", (now) => now.page !== page || now.summary === "true", step > 0);
  }
  found.held = view();
  await sleep(800);
  found.stays = view();
  found.hint = text(card().querySelector(".match-space-hint"));
  found.tally = tally();
  return found;
})()"""
SPACE = """(async () => {@HELPERS@@COMMON@
  const found = {};
  key(" ", true);
  await sleep(0);
  found.heldSpace = {tally: tally(), front: view().front};
  found.next = await press(" ", (now) => now.front === "@B@" && now.focus === "true");
  found.tally = tally();
  return found;
})()"""
BARE = """(async () => {@HELPERS@@COMMON@
  const found = {};
  for (let step = 0; step < 3; step += 1) {
    const page = view().page;
    await press("d", (now) => now.page !== page || now.summary === "true");
  }
  found.summary = view();
  found.bare = await press(" ", (now) => now.front === "@C@");
  found.tally = tally();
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


def plain(path: str, lines: int = 40) -> dict:
    return {"path": path, "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": patch(lines), "note": ""}


def probe(template: str, **values: str) -> str:
    found = template.replace("@HELPERS@", base.HELPERS).replace("@COMMON@", COMMON)
    for name, value in values.items():
        found = found.replace(f"@{name}@", value)
    return found


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchModes(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        self.write_council({"work/s1/claim.json": {"office": "work/s1", "session": "s1", "runtime": "claude", "name": "Skills session", "since": iso(now - 86400), "beat": now, "work": "match"}})
        page = self.page("modes.html", "<!doctype html><title>p</title>")
        self.a = self.review("feat: modes A", "feature/modes-a", [plain("src/a1.py"), plain("src/a2.py"), plain("src/a3.py", 600)], page, now - 300)
        self.b = self.review("feat: modes B", "feature/modes-b", [plain("src/b1.py"), plain("src/b2.py")], page, now - 200)
        self.c = f"decision:{self.decision('Merge now')}"

    def review(self, title: str, branch: str, diff: list[dict], page: str, born: float) -> str:
        """Args:
            title: the review's title.
            branch: its branch, one per card so no review supersedes another.
            diff: its files.
            page: its review page.
            born: when it was requested, which orders the deck.

        Returns:
            Its Match card id.
        """
        with mock.patch.object(ledger, "stamp", return_value=iso(born)):
            result = self.tool("review_request", {**self.arguments(title, "", page), **self.branched(branch), "agent": "Skills", "diff": diff})
        self.assertFalse(result["isError"], result)
        return f"review:{result['structuredContent']['id']}"

    def steps(self, width: int, height: int) -> list[dict]:
        ids = {"A": self.a, "B": self.b, "C": self.c}
        shot = str(OUT / f"chromium-{width}")
        return [
            {"width": width, "height": height, "url": f"http://localhost:{self.port}/?modes{width}#tasks/match", "wait": 1500, "probe": probe(CARDS, **ids), "shot": f"{shot}-card-mode.png"},
            {"width": width, "height": height, "url": None, "wait": 0, "probe": probe(KEEP, **ids), "shot": f"{shot}-passkey-kept.png"},
            {"width": width, "height": height, "url": None, "wait": 0, "probe": probe(FILES, **ids), "shot": f"{shot}-summary.png"},
            {"width": width, "height": height, "url": None, "wait": 0, "probe": probe(SPACE, **ids), "shot": f"{shot}-file-mode.png"},
            {"width": width, "height": height, "url": None, "wait": 0, "probe": probe(BARE, **ids), "shot": f"{shot}-bare-card.png"},
        ]

    def check(self, results: list[dict]) -> None:
        """Args:
            results: what the five probes returned for one viewport.
        """
        cards, kept, files, space, bare = results
        for found in results:
            self.assertNotIn("error", found, found)
        self.assertEqual((kept["before"]["focus"], kept["before"]["front"], kept["before"]["page"], kept["before"]["chip"]), ("true", self.a, "2", "File mode"), kept)
        self.assertGreater(kept["before"]["top"], 0, kept)
        self.assertEqual({**kept["after"], "top": 0}, {**kept["before"], "top": 0}, kept)
        self.assertLessEqual(abs(kept["after"]["top"] - kept["before"]["top"]), 2, kept)
        self.assertEqual(cards["start"], {"focus": "false", "front": self.a, "page": None, "summary": None, "chip": "Card mode"}, cards)
        self.assertEqual(cards["walk"], [["s", self.b, "false"], ["s", self.c, "false"], ["w", self.b, "false"], ["w", self.a, "false"]], cards)
        self.assertEqual(cards["tally"], "0", cards)
        self.assertEqual(files["e"], {"focus": "true", "front": self.a, "page": "0", "summary": None, "chip": "File mode"}, files)
        self.assertEqual((files["s"], files["w"]), ("1", "0"), files)
        self.assertEqual(files["back"], {"focus": "false", "front": self.a, "page": None, "summary": None, "chip": "Card mode"}, files)
        self.assertEqual(files["enter"]["focus"], "true", files)
        self.assertEqual(files["held"], {"focus": "true", "front": self.a, "page": "3", "summary": "true", "chip": "File mode"}, files)
        self.assertEqual(files["stays"], files["held"], files)
        self.assertEqual(files["hint"], "Space accepts", files)
        self.assertEqual(files["tally"], "0", files)
        self.assertEqual(space["heldSpace"], {"tally": "0", "front": self.a}, space)
        self.assertEqual(space["next"], {"focus": "true", "front": self.b, "page": "0", "summary": None, "chip": "File mode"}, space)
        self.assertEqual(space["tally"], "1", space)
        self.assertEqual(bare["summary"]["summary"], "true", bare)
        self.assertEqual((bare["bare"]["focus"], bare["bare"]["front"], bare["bare"]["chip"]), ("false", self.c, "Card mode"), bare)
        self.assertEqual(bare["tally"], "2", bare)

    def test_chromium_switches_modes_walks_cards_and_files_and_accepts_on_a_fresh_space_at_desktop_and_phone_width(self):
        for width, height in WIDTHS:
            with self.subTest(width=width):
                data = self.drive(self.steps(width, height), None)
                (OUT / f"chromium-modes-{width}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
                self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
                self.check(data["results"])


if __name__ == "__main__":
    unittest.main()
