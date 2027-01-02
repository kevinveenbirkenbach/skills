from __future__ import annotations

import json
import os
import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import _probe_files
import hub_e2e_kit as base
from kvb_orchestrator.foldreasons import REASONS
from kvb_orchestrator.seen import SEEN
from test_seen_hunks_e2e import review_page, signed_in_browser

WORKTREE = "/repo/.worktrees/feature/fold-reasons"
PATCH = "@@ -1 +1 @@\n-old\n+new"
DIFF = [
    {"path": "app.py", "status": "M", "mode": "100644", "additions": 1, "deletions": 1, "patch": PATCH, "note": ""},
    *({"path": path, "status": "B", "mode": "100644", "additions": 0, "deletions": 0, "patch": "", "note": f"binary changed, 10 bytes, sha256 {'0123456789abcdef' * 4}"} for path in ("font.woff2", "logo.png")),
]
WHOLE_PATCH = [WORKTREE, "app.py", "whole", "100644", PATCH]
WIDTHS = ((1366, 768), (390, 844))
UNPICTURED = "Not shown: this card holds no picture of the file."


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestFoldReasons(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        earlier = self.tool("review_request", {**self.arguments("fix(store) earlier", "", self.page("earlier.html", review_page())), "worktree": WORKTREE, "branch": "feature/fold-reasons", "agent": "Skills session", "diff": DIFF[:1]})
        self.assertFalse(earlier["isError"], earlier)
        self.httpd.hub.remember_hunks("review", earlier["structuredContent"]["id"], "fix(store) earlier", SEEN)
        result = self.tool("review_request", {**self.arguments("feat: fold reasons", "", self.page("fold.html", review_page())), "worktree": WORKTREE, "branch": "feature/fold-reasons", "agent": "Skills session", "diff": DIFF})
        self.assertFalse(result["isError"], result)
        self.review = result["structuredContent"]["id"]

    def steps(self) -> list[dict]:
        local = f"http://localhost:{self.port}/"
        ref = f"review:{self.review}"
        views = (("tasks", "#stream/inbox", f'#main .inbox-list > li[data-ref="{ref}"]', False, False),
                 ("match", "#tasks/match", f'#main .match-card.front[data-card="{ref}"]', False, True))
        return [{"width": width, "height": height, "url": f"{local}?{view}{width}{hash_}", "probe": _probe_files.filed("fold_reasons", scope=scope, ref=ref, opens=opens, peeks=peeks), "shot": self.shot(f"chromium-{width}-fold-reasons-{view}")}
                for view, hash_, scope, opens, peeks in views for width, height in WIDTHS]

    def test_chromium_a_binary_file_shows_the_info_mark_a_picture_the_card_lacks_its_reason_and_a_signed_file_the_receipt_that_opens_its_audit_rows(self):
        data = self.drive(self.steps(), None, init=signed_in_browser(WHOLE_PATCH))
        (base.OUT / "chromium-fold-reasons.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        for result in data["results"]:
            with self.subTest(result=result):
                self.assertNotIn("error", result, result)
                self.assertEqual(result["binary"], [{"tag": "span", "mark": "binary", "shows": "ℹ️", "tip": REASONS["binary"]}])
                self.assertEqual((result["picture"], result["reasons"]), (UNPICTURED, 1))
                [signed] = result["signed"]
                self.assertEqual((signed["tag"], signed["mark"], signed["shows"]), ("button", "signed", "🧾"))
                self.assertIn(REASONS["signed"], signed["tip"])
                self.assertEqual(result["sheet"], "Audit: app.py")
                self.assertEqual([row["action"] for row in result["rows"]], ["seen"])
                self.assertIn("operator", result["rows"][0]["text"])
                self.assertIn("fix(store) earlier", result["rows"][0]["text"])
                self.assertFalse(result["wide"])
        self.assertEqual(len({json.dumps([result["binary"], result["signed"]]) for result in data["results"]}), 1)


if __name__ == "__main__":
    unittest.main()
