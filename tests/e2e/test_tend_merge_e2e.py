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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "tend-merge-shots")))
COMMAND = "gh pr merge 5 --repo o/r --merge"
EVIDENCE = ["lint: ruff: All checks passed!", "e2e: ✓ tests/e2e/test_x.py::test_y"]
REASON = f"Merge o/r#5: gate green, threads resolved, review stamp on the head. Checks: {'; '.join(EVIDENCE)}"
PROBE = """(async () => {@HELPERS@
  const card = await until(() => document.querySelector("#main .match-card.front[data-kind='command']"), 8000);
  if (!card) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(300);
  return {
    words: text(card),
    chips: [...card.querySelectorAll("a.match-pr-link")].map((link) => text(link)),
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestTendMerge(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        row = {"title": COMMAND, "workdir": work.name, "description": REASON, "check": "manual", "roles": {"Skills": "A", "Operator": "R"}}
        self.write_council({"rasci.json": {"operator/merge-o-r-5": row}})

    def test_chromium_the_merge_card_names_each_check_with_its_evidence_at_every_width(self):
        OUT.mkdir(parents=True, exist_ok=True)
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?merge-{width}#tasks/match", "wait": 1500, "probe": PROBE.replace("@HELPERS@", base.HELPERS),
                  "shot": str(OUT / f"chromium-tend-merge-{width}.png")} for width, height in base.WIDTHS]
        data = self.drive(steps, None)
        (OUT / "chromium-tend-merge.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        for (width, _), found in zip(base.WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertIn(COMMAND, found["words"])
                for line in EVIDENCE:
                    self.assertIn(line, found["words"])
                self.assertEqual(found["chips"], ["o/r#5"], found)
                self.assertFalse(found["wide"], found)


if __name__ == "__main__":
    unittest.main()
