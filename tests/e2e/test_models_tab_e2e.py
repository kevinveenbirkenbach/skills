from __future__ import annotations

import dataclasses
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
import test_workbench_w4_e2e as w4
from hub_case import HubCase
from hub_support import server

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-213-shots")))
OPENED = """(async () => {@HELPERS@
  if (!(await until(() => document.getElementById("sub-rules-models"), 8000))) return {error: "no models sub-view"};
  document.getElementById("sub-rules-models").click();
  const restage = async () => {
    (await untilPaged(() => document.querySelector('#main select[name="tier-review-small"]'), 8000)).value = "standard";
    document.querySelector("#main form.models-form").requestSubmit();
  };
"""
PROBE = OPENED + """  const config = async () => (await (await fetch("/api/models", {credentials: "same-origin"})).json()).config.purposes["review-small"];
  const matrix = () => document.querySelector("#main .models-matrix");
  if (!(await until(matrix, 8000))) return {error: "no models matrix"};
  const purposes = [...matrix().querySelectorAll("tbody tr")].map((row) => row.dataset.purpose);
  const harnesses = [...matrix().querySelectorAll("thead th")].slice(3).map((cell) => cell.textContent);
  const lookup = matrix().querySelector('tr[data-purpose="lookup"] td[data-harness="claude-code"]').textContent;
  const before = (await pagedAll(() => all("#main .models-deviation").map((node) => [node.dataset.purpose, node.dataset.source]))).length;
  await restage();
  const deviation = () => document.querySelector('#main .models-deviation[data-source="review lenses small.reviewer"]');
  await untilPaged(deviation, 8000);
  const saved = await config();
  const adopt = deviation() && deviation().querySelector("button");
  const enabled = Boolean(adopt && !adopt.disabled);
  if (adopt) adopt.click();
  await until(() => !deviation(), 8000);
  const gone = !(await untilPaged(deviation, 1000));
  return {purposes, harnesses, lookup, before, saved, enabled, adopted: await config(), gone, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
ADOPT = OPENED + """  const row = (purpose) => document.querySelector(`#main .models-deviation[data-purpose="${purpose}"]`);
  const languageRow = await untilPaged(() => row("language"), 8000);
  if (!languageRow) return {error: "no language deviation"};
  const language = languageRow.querySelectorAll("button").length;
  await restage();
  const reviewRow = await untilPaged(() => row("review-small"), 8000);
  if (!reviewRow) return {error: "no review-small deviation"};
  return {language, review: reviewRow.querySelectorAll("button").length};
})()"""
PROBE, ADOPT = (template.replace("@HELPERS@", base.HELPERS) for template in (PROBE, ADOPT))


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestModelsTab(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        self.base = f"http://{self.host}/"

    def test_chromium_shows_the_matrix_saves_a_tier_and_adopts_the_deviation(self):
        OUT.mkdir(parents=True, exist_ok=True)
        step = {"width": 1366, "height": 900, "url": f"{self.base}#rules", "wait": 1500, "probe": PROBE, "shot": str(OUT / "chromium-models-tab.png")}
        data = self.drive([step], None, init=w4.GUARD)
        (OUT / "chromium-models-tab.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["purposes"], ["lookup", "mechanical-edit", "judgement", "review-small", "review-full", "score-fill", "language", "speech"])
        self.assertEqual(found["harnesses"], ["claude-code", "codex", "hermes", "openclaw", "n8n"])
        self.assertEqual(found["lookup"], "haiku")
        self.assertEqual(found["before"], 0)
        self.assertEqual(found["saved"], {"tier": "standard", "effort": "low"})
        self.assertTrue(found["enabled"], found)
        self.assertEqual(found["adopted"], {"tier": "fast", "effort": "low"})
        self.assertTrue(found["gone"], found)
        self.assertFalse(found["wide"], found)
        mirrored = json.loads((self.council / "models.json").read_text(encoding="utf-8"))
        self.assertEqual(mirrored["resolved"]["review-small"]["claude-code"]["model"], "haiku")

    def test_chromium_draws_no_adopt_for_the_deviating_language_row_but_one_for_a_deviating_review_row(self):
        self.httpd.hub = dataclasses.replace(self.httpd.hub, model=server.Model(url="", model="qwen3", key=""))
        found = self.drive([{"width": 1366, "height": 900, "url": f"{self.base}#rules", "wait": 0, "probe": ADOPT}], None, init=w4.GUARD)["results"][0]
        self.assertEqual(found, {"language": 0, "review": 1})


if __name__ == "__main__":
    unittest.main()
