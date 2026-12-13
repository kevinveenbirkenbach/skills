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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-332-shots")))
PROBE = """(async () => {@HELPERS@
  if (!(await controlsTab("rules/routing"))) return {error: "no routing leaf"};
  const form = () => document.querySelector("#main form.routing-form");
  if (!(await until(form, 8000))) return {error: "no routing form"};
  const weights = () => Object.fromEntries([...form().querySelectorAll(".routing-weights output")].map((node) => [node.name.replace("weight-", ""), Number(node.textContent)]));
  const drag = (type, x, y) => {
    const svg = form().querySelector(".routing-triangle");
    const box = svg.getBoundingClientRect();
    const scale = box.width / 240;
    svg.dispatchEvent(new PointerEvent(type, {clientX: box.left + x * scale, clientY: box.top + (y + 6) * scale, pointerId: 1, bubbles: true}));
  };
  const before = weights();
  drag("pointerdown", 14, 196);
  const corner = weights();
  drag("pointermove", 130.6, 105);
  drag("pointerup", 130.6, 105);
  const dragged = weights();
  const matrix = [...form().querySelectorAll(".routing-matrix tbody tr")].map((row) => [row.dataset.class, row.querySelectorAll("td").length]);
  form().querySelector('select[name="tier-lookup"]').value = "balanced";
  form().querySelector('select[name="routing-mode"]').value = "parallel";
  form().querySelector('input[name="routing-lanes"]').value = "3";
  const add = (label, name) => {
    form().querySelector(`input[aria-label="New ${label}"]`).value = name;
    [...form().querySelectorAll("button")].find((button) => button.textContent === `Add ${label}`).click();
  };
  add("profile", "Stage");
  add("package", "t1");
  const kept = [form().querySelector('select[name="tier-lookup"]').value, form().querySelector('select[name="routing-mode"]').value, weights()];
  form().querySelector('select[name="agent-mode-Stage"]').value = "serial";
  form().querySelector('select[name="package-tier-t1"]').value = "deep";
  const pin = form().querySelector('input[name="pin-lookup"]');
  pin.value = "vim:x";
  pin.dispatchEvent(new Event("input"));
  const refused = pin.validationMessage;
  pin.value = "";
  pin.dispatchEvent(new Event("input"));
  form().requestSubmit();
  const stored = async () => (await (await fetch("/api/routing", {credentials: "same-origin"})).json()).setting;
  let setting = await stored();
  for (let tries = 0; tries < 60 && !Object.keys(setting.agents).length; tries += 1) {
    await sleep(250);
    setting = await stored();
  }
  await until(() => form() && form().querySelector('tr[data-agent="Stage"]'), 8000);
  const lanes = form().querySelector('input[name="agent-lanes-Stage"]').placeholder;
  const packageMode = form().querySelector('select[name="package-mode-t1"] option[value=""]').textContent;
  return {before, corner, dragged, matrix, kept, refused, setting, lanes, packageMode, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()""".replace("@HELPERS@", base.HELPERS)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestRoutingTab(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def test_chromium_drags_the_point_edits_a_cell_sets_agent_and_package_overrides_signs_and_reads_the_effective_source(self):
        OUT.mkdir(parents=True, exist_ok=True)
        step = {"width": 1366, "height": 900, "url": f"http://localhost:{self.port}/?routing#rules", "wait": 1500, "probe": PROBE, "shot": str(OUT / "chromium-routing-tab.png")}
        data = self.drive([step], self.authenticator())
        (OUT / "chromium-routing-tab.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["before"], {"quality": 50, "speed": 20, "tokens": 30})
        self.assertEqual(found["corner"], {"quality": 0, "speed": 100, "tokens": 0})
        self.assertEqual(sum(found["dragged"].values()), 100)
        self.assertLessEqual(max(abs(found["dragged"][key] - value) for key, value in {"quality": 50, "speed": 20, "tokens": 30}.items()), 1, found["dragged"])
        self.assertTrue(all(cells == 7 for _, cells in found["matrix"]), found["matrix"])
        self.assertEqual(found["kept"], ["balanced", "parallel", found["dragged"]])
        self.assertIn("vim has no adapter", found["refused"])
        setting = found["setting"]
        self.assertEqual((setting["general"]["mode"], setting["general"]["lanes"], setting["general"]["point"]), ("parallel", 3, found["dragged"]))
        self.assertEqual(setting["general"]["classes"]["lookup"]["tier"], "balanced")
        self.assertEqual((setting["agents"], setting["packages"]), ({"Stage": {"mode": "serial"}}, {"t1": {"tier": "deep"}}))
        self.assertEqual(found["lanes"], "3 (general)")
        self.assertEqual(found["packageMode"], "inherit: parallel (general)")
        self.assertFalse(found["wide"], found)
        mirrored = json.loads((self.council / "routing.json").read_text(encoding="utf-8"))
        self.assertEqual(mirrored, setting)


if __name__ == "__main__":
    unittest.main()
