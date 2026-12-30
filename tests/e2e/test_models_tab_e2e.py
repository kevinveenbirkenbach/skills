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
from kvb_orchestrator import routing

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-213-shots")))
OPENED = """(async () => {@HELPERS@
  if (!(await until(() => document.getElementById("sub-rules-models"), 8000))) return {error: "no models sub-view"};
  document.getElementById("sub-rules-models").click();
  const matrix = () => document.querySelector("#main .models-matrix");
  if (!(await until(matrix, 8000))) return {error: "no models matrix"};
"""
PROBE = OPENED + """  const config = async () => (await (await fetch("/api/models", {credentials: "same-origin"})).json()).config.tiers.litellm.deep;
  const purposes = await pagedAll(() => all("tbody tr", matrix()).map((row) => row.dataset.purpose));
  const harnesses = [...matrix().querySelectorAll("thead th")].slice(3).map((cell) => cell.textContent);
  const cell = (purpose, harness) => matrix() && matrix().querySelector(`tr[data-purpose="${purpose}"] td[data-harness="${harness}"]`);
  const lookup = cell("lookup", "claude-code").textContent;
  const fields = matrix().querySelectorAll("select, input").length;
  const before = (await pagedAll(() => all("#main .models-deviation").map((node) => [node.dataset.purpose, node.dataset.source]))).length;
  (await untilPaged(() => document.querySelector('#main input[name="model-litellm-deep"]'), 8000)).value = "ollama/qwen3";
  document.querySelector("#main form.models-form").requestSubmit();
  const derived = await untilPaged(() => cell("judgement", "hermes") && cell("judgement", "hermes").textContent === "kvb-deep" && cell("judgement", "hermes"), 8000);
  return {purposes, harnesses, lookup, fields, before, derived: Boolean(derived), saved: await config(), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
DEVIATION = OPENED + """  const row = await untilPaged(() => document.querySelector('#main .models-deviation[data-purpose="language"]'), 8000);
  if (!row) return {error: "no language deviation"};
  return {buttons: row.querySelectorAll("button").length, matrixFields: matrix().querySelectorAll("select, input").length};
})()"""
ADOPT = OPENED + """  const row = await untilPaged(() => document.querySelector('#main .models-deviation[data-purpose="lookup"]'), 8000);
  if (!row) return {error: "no lookup deviation"};
  const stored = async () => (await (await fetch("/api/routing", {credentials: "same-origin"})).json()).setting.general.classes;
  const before = JSON.stringify(await stored());
  [...row.querySelectorAll("button")].find((button) => button.textContent === "Adopt").click();
  const classes = await needWithin(15000, "the stored work classes without the adopted keys", async () => {
    const now = await stored();
    return JSON.stringify(now) !== before && now;
  });
  return {before: JSON.parse(before), classes};
})()"""
PROBE, DEVIATION, ADOPT = (template.replace("@HELPERS@", base.HELPERS) for template in (PROBE, DEVIATION, ADOPT))


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestModelsTab(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        self.base = f"http://{self.host}/"

    def test_chromium_shows_the_purposes_derived_from_the_work_classes_read_only_and_saves_the_tier_table(self):
        OUT.mkdir(parents=True, exist_ok=True)
        step = {"width": 1366, "height": 900, "url": f"{self.base}#rules", "probe": PROBE, "shot": str(OUT / "chromium-models-tab.png")}
        data = self.drive([step], None, init=w4.GUARD)
        (OUT / "chromium-models-tab.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        matrix = json.loads((HERE.parents[1] / "skills" / "kvb-org-route" / "matrix.json").read_text(encoding="utf-8"))
        self.assertEqual(found["purposes"], list(routing.work_purposes(routing.class_cells(matrix, {}))))
        self.assertEqual(found["harnesses"], ["claude-code", "codex", "hermes", "openclaw", "gemini-cli", "n8n"])
        self.assertEqual(found["lookup"], "haiku")
        self.assertEqual((found["fields"], found["before"]), (0, 0))
        self.assertTrue(found["derived"], found)
        self.assertEqual(found["saved"], "ollama/qwen3")
        self.assertFalse(found["wide"], found)
        mirrored = json.loads((self.council / "models.json").read_text(encoding="utf-8"))
        self.assertEqual(mirrored["resolved"]["judgement"]["hermes"]["model"], "kvb-deep")

    def test_chromium_lists_a_deviating_source_without_an_edit_action_on_the_read_only_matrix(self):
        self.httpd.hub = dataclasses.replace(self.httpd.hub, model=server.Model(url="", model="qwen3", key=""))
        found = self.drive([{"width": 1366, "height": 900, "url": f"{self.base}#rules", "probe": DEVIATION}], None, init=w4.GUARD)["results"][0]
        self.assertEqual(found, {"buttons": 0, "matrixFields": 0})

    def test_chromium_adopts_a_deviating_matrix_source_by_unsetting_the_keys_it_shares_with_the_matrix(self):
        hub = self.httpd.hub
        saved = hub.settings.get()
        hub.settings.put({**saved, "routing": {**saved["routing"], "general": {**saved["routing"]["general"], "classes": {"lookup": {"tier": "balanced"}}}}}, saved)
        hub.mirror_models()
        data = self.drive([{"width": 1366, "height": 900, "url": f"http://localhost:{self.port}/#rules", "probe": ADOPT}], self.authenticator())
        self.assertEqual(data["errors"], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual((found["before"], found["classes"]), ({"lookup": {"tier": "balanced"}}, {}))
        self.assertFalse([row for row in hub.discovered() if row["purpose"] == "lookup" and row["deviates"]])


if __name__ == "__main__":
    unittest.main()
