"""One page shows the review runs (351), the failed rows (455) and the backlog (497) without a reload."""

from __future__ import annotations

import json
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import _review_runs_fake as fake
import hub_e2e_kit as base
from hub_case import HubCase
from hub_e2e_browser import needs_chromium, shots

OUT = shots("hub-page-parts-shots")
WALK = (HERE / "page_parts_walk.js").read_text(encoding="utf-8")
POINT = {"kind": "issue", "group": "issue", "area": "cart", "private": False}


@needs_chromium
class TestPageParts(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = int(time.time())
        fake.install(self, now)
        failed = {"title": "true", "status": "done", "workdir": str(self.outside), "description": "d", "check": "done", "roles": {"Skills": "A", "Operator": "R"}, "failures": [{"ts": now - 60, "word": "remote changed", "agents": ["Skills"]}]}
        self.write_council({"rasci.json": {"operator/push": failed}})
        folder = self.kept / "github"
        folder.mkdir(exist_ok=True)
        points = [{**POINT, "id": f"issue:o/shop:{number}", "number": number, "title": f"Wish {number}"} for number in (1, 2)]
        (folder / "backlog.json").write_text(json.dumps({"version": 1, "t": now, "checked": now, "points": points}), encoding="utf-8")

    def test_the_queue_the_operator_rows_and_the_board_draw_their_new_parts_after_each_other(self):
        for width, height in ((1280, 900), (390, 844)):
            with self.subTest(width=width):
                step = {"width": width, "height": height, "url": f"http://{self.host}/?parts-{width}#tasks/queue", "probe": WALK.replace("HELPERS;", base.HELPERS), "shot": str(OUT / f"board-{width}.png")}
                data = self.drive([step], None)
                self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
                self.assertEqual(data["results"], [{
                    "reviews": {"agents": ["Ann", "Bob"], "borders": "collapse"},
                    "failed": "1 remote changed",
                    "backlog": {"areas": ["cart", "cart"], "most": "45%"},
                    "loads": 1,
                }])


if __name__ == "__main__":
    unittest.main()
