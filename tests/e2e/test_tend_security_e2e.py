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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "tend-security-shots")))
EVIDENCE = "code-scanning alert o/r#4: input sanitized at app.py:12 before the query"
KEEP = "Keep open: fix it"
DISMISS = "Dismiss as false positive"
PROBE = """(async () => {@HELPERS@
  const card = await until(() => document.querySelector("#main .match-card.front"), 8000);
  if (!card) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(300);
  const options = [...card.querySelectorAll("button.option")];
  return {
    kind: card.dataset.kind,
    words: text(card),
    options: options.map((button) => text(button.querySelector("strong") || button)),
    recommended: options.filter((button) => button.classList.contains("recommended")).map((button) => text(button.querySelector("strong") || button)),
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestTendSecurity(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        row = {"title": "gh api -X PATCH repos/o/r/code-scanning/alerts/4 -f state=dismissed -f 'dismissed_reason=false positive'", "workdir": work.name,
               "description": EVIDENCE, "check": "decision", "options": [{"label": KEEP, "description": ""}, {"label": DISMISS, "description": ""}],
               "recommended": KEEP, "roles": {"Skills": "A", "Operator": "R"}}
        self.write_council({"rasci.json": {"operator/dismiss-code-scanning-o-r-4": row}})

    def test_chromium_the_dismiss_card_shows_its_evidence_and_keeps_the_alert_open_first(self):
        OUT.mkdir(parents=True, exist_ok=True)
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?sec-{width}#tasks/match", "wait": 1500, "probe": PROBE.replace("@HELPERS@", base.HELPERS),
                  "shot": str(OUT / f"chromium-tend-security-{width}.png")} for width, height in base.WIDTHS]
        data = self.drive(steps, None)
        (OUT / "chromium-tend-security.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        for (width, _), found in zip(base.WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertIn("app.py:12", found["words"])
                self.assertEqual([option.strip() for option in found["options"]][:2], [KEEP, DISMISS], found)
                self.assertEqual([option.strip() for option in found["recommended"]], [KEEP], found)
                self.assertFalse(found["wide"], found)


if __name__ == "__main__":
    unittest.main()
