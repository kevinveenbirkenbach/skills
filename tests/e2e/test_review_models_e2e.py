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
from kvb_orchestrator.reviewmodels import DEFAULTS

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-159-review-models-shots")))
WIDTHS = ((1920, 1080), (390, 844))
EDIT = """(async () => {@HELPERS@
  const section = await untilPaged(() => document.querySelector("#main form.hub-rules .review-models"), 8000);
  if (!section) {
    return {error: "no review section in the hub rules"};
  }
  const harness = section.querySelector(".review-harness");
  const before = {harnesses: [...harness.options].map((option) => option.value), rows: all(".review-row:not(.review-head) [role=rowheader]", section).map(text),
    small: section.querySelector('select[data-tier="small"][data-lens="reviewer"]').value, standards: section.querySelector('select[data-tier="full"][data-lens="standards"]').value};
  harness.value = "codex";
  harness.dispatchEvent(new Event("change", {bubbles: true}));
  const models = section.querySelector(".review-model-list");
  models.value = "codex-a, codex-b";
  models.dispatchEvent(new Event("change", {bubbles: true}));
  const pick = section.querySelector('select[data-tier="full"][data-lens="standards"]');
  pick.value = "codex-a";
  pick.dispatchEvent(new Event("change", {bubbles: true}));
  section.scrollIntoView();
  const box = section.getBoundingClientRect();
  const sheet = section.closest("form");
  const wide = sheet ? sheet.scrollWidth > sheet.clientWidth + 1 : true;
  sheet.querySelector('button[type="submit"]').click();
  const saved = await until(() => text(document.body).includes("Hub rules saved"), 8000);
  return {before, options: [...pick.options].map((option) => option.value), saved: Boolean(saved), inside: box.left >= 0 && box.right <= innerWidth + 1, wide};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestReviewModels(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def test_chromium_edits_a_codex_model_per_lens_and_the_hub_stores_it_at_1920_and_390(self):
        OUT.mkdir(parents=True, exist_ok=True)
        local = f"http://localhost:{self.port}/"
        preset = DEFAULTS["harnesses"]["claude-code"]["lenses"]
        for width, height in WIDTHS:
            with self.subTest(width=width):
                steps = [{"width": width, "height": height, "url": f"{local}?{width}#rules/rules/dialogs", "wait": 1200, "probe": EDIT.replace("@HELPERS@", base.HELPERS),
                          "shot": str(OUT / f"chromium-{width}-review-models.png")}]
                data = self.drive(steps, self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
                (OUT / f"chromium-{width}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
                self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
                found = data["results"][0]
                self.assertNotIn("error", found, found)
                self.assertEqual(found["before"]["harnesses"], ["claude-code", "codex", "gemini-cli"], found)
                self.assertEqual((found["before"]["small"], found["before"]["standards"]), (preset["small"]["reviewer"], preset["full"]["standards"]), found)
                self.assertEqual(found["options"], ["", "codex-a", "codex-b"], found)
                self.assertEqual((found["saved"], found["inside"], found["wide"]), (True, True, False), found)
                review = self.httpd.hub.settings.get()["review"]
                self.assertEqual(review["harnesses"]["codex"], {"models": ["codex-a", "codex-b"], "lenses": {"full": {"standards": "codex-a"}}})


if __name__ == "__main__":
    unittest.main()
