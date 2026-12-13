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
from hub_case import HubCase
from hub_support import iso
from kvb_orchestrator import ledger

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-182-shots")))
PATCH = "@@ -1,1 +1,2 @@\n a\n+b"
FLOW = """(async () => {@HELPERS@
  const card = () => document.querySelector("#main .match-card.front");
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const files = () => all(".match-file", card()).map((node) => [node.dataset.path, node.open, Boolean(node.querySelector("table.diff")), node.dataset.mode || "", all("summary .fold-mark[data-mark]", node).map((mark) => mark.dataset.mark)]);
  const kind = card().dataset.kind;
  const before = files();
  location.hash = "#rules";
  const tabs = all("#flyout-rules button[data-sub-view]").map((node) => node.dataset.subView);
  if (!(await controlsTab("diffs"))) {
    return {error: "no Diffs sub-view", tabs};
  }
  const button = await until(() => document.querySelector(`.diff-kind[data-kind="${kind}"] button[data-mode="files"]`), 5000);
  const tip = button.title;
  button.click();
  await until(() => document.querySelector(`.diff-kind[data-kind="${kind}"] button[data-mode="files"][aria-pressed="true"]`), 5000);
  location.hash = "#tasks/match";
  await until(card, 8000);
  await sleep(500);
  return {kind, before, tip, after: files(), tabs};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestDiffsTab(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        self.write_council({"work/s1/claim.json": {"office": "work/s1", "session": "s1", "runtime": "claude", "name": "Skills session", "since": iso(now - 86400), "beat": now, "work": "match"}})
        diff = [{"path": path, "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": PATCH, "note": ""} for path in (".github/workflows/ci.yml", "docs/notes.md")]
        page = self.page("diffs.html", "<!doctype html><title>p</title>")
        arguments = {**self.arguments("ci: two files", "", page), "worktree": "/repo/.worktrees/feature/diffs", "branch": "feature/diffs", "agent": "Skills", "diff": diff}
        with mock.patch.object(ledger, "stamp", return_value=iso(now - 120)):
            result = self.tool("review_request", arguments)
        self.assertFalse(result["isError"], result)

    def test_chromium_opens_every_new_file_and_files_only_drops_every_patch_under_the_page_mark(self):
        step = {"width": 1366, "height": 900, "url": f"http://localhost:{self.port}/?diffs#tasks/match", "wait": 1500, "probe": FLOW.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-diffs-tab.png")}
        data = self.drive([step], None)
        (OUT / "chromium-diffs-tab.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertIn("diffs", found["tabs"], found)
        self.assertEqual(found["before"], [[".github/workflows/ci.yml", True, True, "", ["risky"]], ["docs/notes.md", True, True, "", []]], found)
        self.assertTrue(found["tip"].startswith("Files only:"), found)
        self.assertEqual([row[2:] for row in found["after"]], [[False, "files", ["risky", "rule"]], [False, "files", ["rule"]]], found)
        self.assertEqual(self.snapshot()["settings"]["diffs"][found["kind"]], "files")


if __name__ == "__main__":
    unittest.main()
