from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_e2e_browser import needs_chromium

URL = "https://github.com/infinito-nexus/core"
BRANCH = "feature/iam"
HEAD = "fd8dcb29" + "ab" * 16
PARENT = f"{'12' * 20} {'34' * 20}"
DIFF = [{"path": "conf.txt", "status": "M", "mode": "100644", "additions": 1, "deletions": 5, "patch": "@@ -1,7 +1,3 @@\n a\n-<<<<<<< walle\n-walle\n-=======\n-iam\n->>>>>>> iam\n+resolved\n c\n", "note": ""}]
PROBE = """(async () => {@HELPERS@
  const front = () => document.querySelector("#main .match-card.front[data-kind='commit']");
  if (!(await e2eWaits.until(front, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await rest();
  const card = front();
  const trust = card.querySelector(".match-head .commit-upstream");
  return {
    words: text(trust),
    bound: trust ? trust.getAttribute("title") : null,
    tone: trust ? trust.dataset.tone : null,
    shown: Boolean(trust && trust.getBoundingClientRect().width > 0),
    files: all(".match-file", card).map((file) => file.dataset.path),
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""


@needs_chromium
class TestMatchTrustLine(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        arguments = {**self.arguments("Merge IAM into WALL-E", "", self.page("trust.html", "<!doctype html><title>p</title>")), "agent": "Skills", "diff": DIFF, "parent": PARENT,
                     "view": "resolution", "upstream": f"{URL} {BRANCH} {HEAD}"}
        result = self.tool("review_request", arguments)
        self.assertFalse(result["isError"], result)

    def test_chromium_names_the_upstream_branch_and_head_the_merged_in_side_was_reviewed_through_at_every_width(self):
        base.OUT.mkdir(parents=True, exist_ok=True)
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?trust-{width}#tasks/match", "probe": PROBE.replace("@HELPERS@", base.HELPERS),
                  "shot": str(base.OUT / f"chromium-trust-line-{width}.png")} for width, height in base.WIDTHS]
        data = self.drive(steps, None)
        (base.OUT / "chromium-trust-line.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        self.assertEqual(len(data["results"]), len(base.WIDTHS), data)
        words = f"merge resolution only · second side counted as reviewed: in {URL} refs/heads/{BRANCH} {HEAD[:12]}"
        for (width, _), found in zip(base.WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual((found["words"], found["bound"], found["tone"], found["shown"]), (words, f"Bound by the review digest: {URL} {BRANCH} {HEAD}", "warn", True), found)
                self.assertEqual(found["files"], ["conf.txt"], found)
                self.assertFalse(found["wide"], found)


if __name__ == "__main__":
    unittest.main()
