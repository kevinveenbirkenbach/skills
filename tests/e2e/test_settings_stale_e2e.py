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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-settings-stale-shots")))
PROBE = """(async () => {@HELPERS@
  const send = window.fetch.bind(window);
  const statuses = [];
  window.fetch = async (path, init) => {
    const answer = await send(path, init);
    if (String(path).startsWith("/api/settings")) {
      statuses.push([String(path), answer.status]);
    }
    return answer;
  };
  const tierOf = async () => (await (await send("/api/models", {credentials: "same-origin"})).json()).config.purposes["review-small"].tier;
  if (!(await until(() => document.getElementById("sub-rules-models"), 8000))) {
    return {error: "no models sub-view"};
  }
  document.getElementById("sub-rules-models").click();
  const form = () => document.querySelector("#main form.models-form");
  const tier = () => form() && form().elements["tier-review-small"];
  if (!(await until(tier, 8000))) {
    return {error: "no models form"};
  }
  const initial = tier().value;
  const staged = initial === "deep" ? "standard" : "deep";
  const fast = form().elements["model-codex-fast"].value;
  tier().value = staged;
  form().elements["model-codex-fast"].value = "bad name";
  form().requestSubmit();
  await until(() => statuses.length === 1, 8000);
  await until(() => !tier() || tier().value !== staged, 1500);
  const kept = [tier().value, form().elements["model-codex-fast"].value];
  const control = await tierOf();
  form().elements["model-codex-fast"].value = fast;
  const held = (await (await send("/api/state", {credentials: "same-origin"})).json()).settings;
  const other = await send("/api/settings", {method: "POST", credentials: "same-origin", headers: {"Content-Type": "application/json", "X-Kvb-Orchestrator": "1"},
    body: JSON.stringify({...held, bubbles: !held.bubbles, proof: null, base: held})});
  form().requestSubmit();
  await until(() => statuses.length === 2, 8000);
  await until(() => tier() && tier().value === initial, 8000);
  return {initial, staged, kept, control, other: other.status, statuses, dropped: tier() && tier().value, after: await tierOf()};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestSettingsStale(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def test_chromium_keeps_staged_values_on_a_refused_save_and_drops_them_on_a_stale_one(self):
        OUT.mkdir(parents=True, exist_ok=True)
        step = {"width": 1366, "height": 900, "url": f"http://{self.host}/#rules", "wait": 0, "probe": PROBE.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-settings-stale.png")}
        data = self.drive([step], None)
        (OUT / "chromium-settings-stale.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["statuses"], [["/api/settings/sign", 400], ["/api/settings/sign", 409]], found)
        self.assertEqual(found["kept"], [found["staged"], "bad name"], found)
        self.assertEqual((found["control"], found["other"], found["dropped"], found["after"]), (found["initial"], 200, found["initial"], found["initial"]), found)
        self.assertEqual(self.httpd.hub.settings.get()["models"]["purposes"]["review-small"]["tier"], found["initial"])


if __name__ == "__main__":
    unittest.main()
