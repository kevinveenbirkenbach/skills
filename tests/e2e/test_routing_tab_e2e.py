from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import _probe_files as probe_files
import hub_e2e_kit as base
from hub_case import HubCase
from kvb_orchestrator import routing

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-332-shots")))
ROUTE_PY = HERE.parents[1] / "skills" / "kvb-org-route" / "scripts" / "route.py"
KEPT = {"tier-lookup": "balanced", "tier-speech": "fast", "small-effort-review-lens": "high", "place-judgement": "local", "job-verify": "vm", "routing-mode": "parallel", "routing-lanes": "3", "agent-mode-Stage": "serial", "package-tier-t1": "deep"}
PROBE = """(async () => {@HELPERS@
  if (!(await controlsTab("rules/routing"))) return {error: "no routing leaf"};
  await rest();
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
  const columns = form().querySelectorAll(".routing-matrix thead th").length;
  const lookupPlace = (await (await fetch("/api/routing", {credentials: "same-origin"})).json()).defaults.lookup.agent;
  form().querySelector('select[name="tier-lookup"]').value = "balanced";
  form().querySelector('select[name="place-lookup"]').value = lookupPlace;
  form().querySelector('select[name="tier-speech"]').value = "fast";
  form().querySelector('select[name="small-effort-review-lens"]').value = "high";
  form().querySelector('select[name="place-judgement"]').value = "local";
  form().querySelector('select[name="job-verify"]').value = "vm";
  form().querySelector('select[name="routing-mode"]').value = "parallel";
  form().querySelector('input[name="routing-lanes"]').value = "3";
  const add = (label, name) => {
    form().querySelector(`input[aria-label="New ${label}"]`).value = name;
    [...form().querySelectorAll("button")].find((button) => button.textContent === `Add ${label}`).click();
  };
  add("profile", "Stage");
  add("profile", "Bare");
  add("package", "t1");
  add("package", "t2");
  const kept = [form().querySelector('select[name="tier-lookup"]').value, form().querySelector('select[name="routing-mode"]').value, weights()];
  form().querySelector('select[name="agent-mode-Stage"]').value = "serial";
  form().querySelector('select[name="package-tier-t1"]').value = "deep";
  const pin = form().querySelector('input[name="pin-lookup"]');
  pin.value = "vim:x";
  pin.dispatchEvent(new Event("input"));
  const refused = pin.validationMessage;
  pin.value = "";
  pin.dispatchEvent(new Event("input"));
  const edited = form();
  edited.requestSubmit();
  const stored = async () => (await (await fetch("/api/routing", {credentials: "same-origin"})).json()).setting;
  const setting = await needWithin(15000, "the stored setting of Stage", async () => {
    const kept = await stored();
    return Object.keys(kept.agents).length && kept;
  });
  const lanes = await needWithin(30000, "the form drawn again with the lanes Stage inherits from the saved setting", () => {
    const {placeholder} = form().querySelector('input[name="agent-lanes-Stage"]');
    return form() !== edited && placeholder !== "- (general)" && placeholder;
  });
  const packageMode = form().querySelector('select[name="package-mode-t1"] option[value=""]').textContent;
  return {before, corner, dragged, matrix, columns, kept, refused, setting, lanes, packageMode, lookupPlace, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()""".replace("@HELPERS@", base.HELPERS)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestRoutingTab(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def resolved(self) -> str:
        env = {"AGENTS_COUNCIL_ROOT": str(self.council), "SUBAGENT_MODEL_LOG": str(self.kept / "subagent-model.jsonl"), "HOME": str(self.council.parent)}
        done = subprocess.run([sys.executable, "-I", str(ROUTE_PY), "resolve", "lookup", "--harness", "claude-code"], capture_output=True, text=True, env=env, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_chromium_drags_the_point_edits_cells_keeps_one_set_to_its_default_sets_agent_and_package_overrides_signs_and_reads_the_effective_source(self):
        OUT.mkdir(parents=True, exist_ok=True)
        step = {"width": 1366, "height": 900, "url": f"http://localhost:{self.port}/?routing#rules", "probe": PROBE, "shot": str(OUT / "chromium-routing-tab.png")}
        again = f"(async () => {{{base.HELPERS}return ({probe_files.source('routing_again')})({json.dumps({'names': list(KEPT)})}, {{until, rest, controlsTab}});}})()"
        before = self.resolved()
        data = self.drive([step, {**step, "url": f"http://localhost:{self.port}/?routing-again#rules", "probe": again, "shot": str(OUT / "chromium-routing-again.png")}], self.authenticator())
        (OUT / "chromium-routing-tab.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["before"], {"quality": 50, "speed": 20, "tokens": 30})
        self.assertEqual(found["corner"], {"quality": 0, "speed": 100, "tokens": 0})
        self.assertEqual(sum(found["dragged"].values()), 100)
        self.assertLessEqual(max(abs(found["dragged"][key] - value) for key, value in {"quality": 50, "speed": 20, "tokens": 30}.items()), 1, found["dragged"])
        self.assertTrue(all(cells == found["columns"] - 1 for _, cells in found["matrix"]), found["matrix"])
        shipped = json.loads((HERE.parents[1] / "skills" / "kvb-org-route" / "matrix.json").read_text(encoding="utf-8"))["classes"]
        self.assertEqual([name for name, _ in found["matrix"]], [name for name in [*shipped, *routing.INTERNAL] for _ in range(2 if name == routing.REVIEW else 1)])
        self.assertEqual(found["kept"], ["balanced", "parallel", found["dragged"]])
        self.assertIn("vim has no adapter", found["refused"])
        setting = found["setting"]
        self.assertEqual((setting["general"]["mode"], setting["general"]["lanes"], setting["general"]["point"]), ("parallel", 3, found["dragged"]))
        self.assertEqual(found["lookupPlace"], shipped["lookup"]["agent"])
        self.assertEqual(setting["general"]["classes"], {"lookup": {"tier": "balanced", "agent": found["lookupPlace"]}, "speech": {"tier": "fast"}, "review-lens": {"small": {"effort": "high"}},
                                                         "judgement": {"agent": "local"}, "verify": {"job": "vm"}})
        self.assertEqual((setting["agents"], setting["packages"]), ({"Stage": {"mode": "serial"}}, {"t1": {"tier": "deep"}}))
        self.assertEqual(found["lanes"], "3 (general)")
        self.assertEqual(found["packageMode"], "inherit: parallel (general)")
        self.assertFalse(found["wide"], found)
        mirrored = json.loads((self.council / "routing.json").read_text(encoding="utf-8"))
        self.assertEqual(mirrored, setting)
        self.assertEqual(data["results"][1], KEPT)
        self.assertNotIn("tier balanced (general)", before)
        self.assertIn("tier balanced (general)", self.resolved())


if __name__ == "__main__":
    unittest.main()
