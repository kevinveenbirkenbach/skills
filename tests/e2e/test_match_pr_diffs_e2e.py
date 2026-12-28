from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from kvb_orchestrator import prdiffs

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-135-pr-diffs-shots")))
PIN = "abcdef1234567890abcdef1234567890abcdef12"
MOVED = "9f8e7d6c5b4a39281706f5e4d3c2b1a098765432"
COMMAND = f"gh pr merge 44 --repo a/b --match-head-commit {PIN}"
PATCH = "@@ -1,3 +1,3 @@\n import os\n-print('old')\n+print('a much longer line that the card has to scroll inside its own diff box, never the page itself')\n os.exit(0)"
FILES = [
    {"path": "src/app.py", "status": "M", "additions": 1, "deletions": 1, "patch": PATCH, "capped": False, "url": "https://github.com/a/b/pull/44/files#diff-app"},
    {"path": "data/huge.json", "status": "A", "additions": 900, "deletions": 0, "patch": "", "capped": True, "url": "https://github.com/a/b/pull/44/files#diff-huge"},
]
PROBE = """(async () => {@HELPERS@
  const shown = () => document.querySelector("#main .match-card.front[data-kind='command'] .match-pr-diff[data-pr='a/b#44']");
  if (!(await e2eWaits.until(shown, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await rest();
  const card = shown();
  const files = [...card.querySelectorAll(".match-file")];
  return {
    title: text(card.querySelector(".match-pr-title")),
    moved: text(card.querySelector(".match-pr-moved")),
    files: files.map((file) => file.dataset.path),
    added: card.querySelectorAll(".match-file tr.add").length,
    capped: [...card.querySelectorAll(".match-pr-capped a")].map((link) => link.getAttribute("href")),
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""

WAITING = """(async () => {@HELPERS@
  const line = () => document.querySelector("#main .match-card.front .match-pr-state[data-state='loading']");
  if (!(await e2eWaits.until(line, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const look = () => ({words: text(line()), turn: getComputedStyle(line().querySelector(".match-glass-face")).transform, sand: getComputedStyle(line().querySelector(".match-glass-top")).transform});
  const before = look();
  const after = await need("the next position of the hourglass", () => look().turn !== before.turn && look());
  const box = line().getBoundingClientRect();
  return {before, after, line: Math.round(box.height), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchPrDiffs(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        row = {"title": COMMAND, "workdir": work.name, "description": "merge the a/b PR", "check": "done", "roles": {"Skills": "A", "Operator": "R"}}
        self.write_council({"rasci.json": {"operator/merge-ab": row}})
        folder = self.kept / "github"
        folder.mkdir()
        stored = {"version": prdiffs.VERSION, "t": 1, "heads": {"a/b#44": {"base": "main", "sha": MOVED, "t": 1}}, "diffs": {f"a/b@main...{PIN}": {"files": FILES, "t": 1}}, "errors": {}}
        (folder / prdiffs.DIFFS_FILE).write_text(json.dumps(stored), encoding="utf-8")

    def test_chromium_shows_the_pinned_pr_diff_and_the_moved_head_at_every_width(self):
        OUT.mkdir(parents=True, exist_ok=True)
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?prdiff-{width}#tasks/match", "probe": PROBE.replace("@HELPERS@", base.HELPERS),
                  "shot": str(OUT / f"chromium-pr-diffs-{width}.png")} for width, height in base.WIDTHS]
        data = self.drive(steps, None)
        (OUT / "chromium-pr-diffs.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        self.assertEqual(len(data["results"]), len(base.WIDTHS), data)
        for (width, _), found in zip(base.WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertIn("a/b#44", found["title"])
                self.assertIn(f"main...{PIN[:7]}", found["title"])
                self.assertEqual(found["moved"], f"head moved to {MOVED[:7]}")
                self.assertEqual(found["files"], ["a/b#44/src/app.py", "a/b#44/data/huge.json"])
                self.assertEqual(found["added"], 1)
                self.assertEqual(found["capped"], ["https://github.com/a/b/pull/44/files#diff-huge"])
                self.assertFalse(found["wide"], found)

    def test_chromium_a_missing_diff_counts_down_beside_a_turning_hourglass(self):
        OUT.mkdir(parents=True, exist_ok=True)
        (self.kept / "github" / prdiffs.DIFFS_FILE).unlink()
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?prwait-{width}#tasks/match", "probe": WAITING.replace("@HELPERS@", base.HELPERS),
                  "shot": str(OUT / f"chromium-pr-wait-{width}.png")} for width, height in (base.WIDTHS[0], base.WIDTHS[-1])]
        for found in self.drive(steps, None)["results"]:
            self.assertNotIn("error", found, found)
            self.assertRegex(found["before"]["words"], r"^Diff loads (now|in [0-4]:[0-5][0-9] min)$")
            self.assertNotEqual((found["before"]["words"], found["before"]["turn"]), (found["after"]["words"], found["after"]["turn"]))
            self.assertNotEqual(found["before"]["turn"], found["after"]["turn"])
            self.assertFalse(found["wide"], found)


if __name__ == "__main__":
    unittest.main()
