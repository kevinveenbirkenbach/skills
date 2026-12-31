from __future__ import annotations

import json

import _probe_files
import hub_e2e_kit as base
from hub_case import HubCase
from test_undrawn_commit_e2e import needs_chromium

ROW = "operator/ship"


@needs_chromium
class TestLongReason(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def test_chromium_holds_a_reason_of_forty_lines_in_eight(self):
        base.OUT.mkdir(parents=True, exist_ok=True)
        reason = "\n\n".join(f"line {number}" for number in range(1, 41))
        self.write_council({"rasci.json": {ROW: {"title": "make ship", "workdir": str(self.council), "description": reason, "check": "manual", "status": "queued", "roles": {"Skills": "A", "Operator": "R"}}}})
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?reason-{width}#tasks/match", "probe": _probe_files.filed("long_reason", ref=f"operator:{ROW}"),
                  "shot": str(base.OUT / f"chromium-{width}-long-reason.png")} for width, height in base.WIDTHS]
        data = self.drive(steps, None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [], json.dumps(data["errors"]))
        for found in data["results"]:
            with self.subTest(found=found):
                self.assertNotIn("error", found)
                self.assertLessEqual(found["lines"], 8.1)
                self.assertGreater(found["whole"], 20)
                self.assertEqual((found["last"], found["scrolls"], found["wide"]), (True, True, False))
