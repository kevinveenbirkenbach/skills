"""Exercise requirement 105: the Resources Overview toggle, the step buttons and arrow keys with wrap, the keys ignored while a field has the focus, the move after unpicking the shown panel and a reload keeping the mode and the panel."""

from __future__ import annotations

import os
import shutil
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_workbench_w4_e2e as w4
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", "/tmp/hub-105-shots"))
READ = """
  const visible = () => all("#main .res-panel").filter((node) => !node.hidden && node.getBoundingClientRect().height > 0).map((node) => node.dataset.panel);
  const label = () => {
    const node = document.querySelector("#main .res-step-label");
    return node.hidden ? null : text(node);
  };
  const toggle = () => document.querySelector("#main .res-overview");
  const now = () => ({panels: visible(), label: label()});
  const press = async (name) => {
    document.querySelector(`#main .res-step[data-step="${name}"]`).click();
    await sleep(200);
    return now();
  };
  const arrow = async (target, name) => {
    const event = new KeyboardEvent("keydown", {key: name, bubbles: true, cancelable: true});
    target.dispatchEvent(event);
    await sleep(200);
    return {...now(), prevented: event.defaultPrevented};
  };
"""
SWITCH = """(async () => {@HELPERS@@READ@
  if (!(await until(() => document.querySelector('#main svg.res-chart[data-chart="hardware"]') && toggle(), 15000))) {
    return {error: text(document.getElementById("main"))};
  }
  const overview = {...now(), pressed: toggle().getAttribute("aria-pressed"), back: document.querySelector('#main .res-step[data-step="back"]').disabled};
  toggle().click();
  await until(() => visible().length === 1, 4000);
  const single = {...now(), pressed: toggle().getAttribute("aria-pressed")};
  const steps = [];
  for (const name of ["next", "next", "next", "back", "back"]) {
    steps.push(await press(name));
  }
  if (document.activeElement && document.activeElement !== document.body) {
    document.activeElement.blur();
  }
  const right = await arrow(document.body, "ArrowRight");
  const left = await arrow(document.body, "ArrowLeft");
  const panels = document.querySelector("#main .res-panels-menu");
  panels.querySelector("summary").click();
  const field = panels.querySelector('input[data-pick="accounts"]');
  field.focus();
  const typed = await arrow(field, "ArrowRight");
  panels.querySelector('input[data-pick="tokens"]').click();
  await sleep(200);
  const unpicked = now();
  panels.open = false;
  await sleep(800);
  return {overview, single, steps, right, left, typed, unpicked, wide: document.documentElement.scrollWidth > innerWidth + 1, violations: window.e2eViolations || null};
})()"""
RELOAD = """(async () => {@HELPERS@@READ@
  if (!(await until(() => toggle() && visible().length === 1, 15000))) {
    return {error: text(document.getElementById("main"))};
  }
  await sleep(500);
  const kept = {...now(), pressed: toggle().getAttribute("aria-pressed")};
  toggle().click();
  await until(() => visible().length > 1, 4000);
  const back = {...now(), pressed: toggle().getAttribute("aria-pressed")};
  await sleep(800);
  return {kept, back};
})()"""


def probe(source: str) -> str:
    return source.replace("@HELPERS@", base.HELPERS).replace("@READ@", READ)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestResourcesSwitcher(HubCase):
    drive = base.OrchestratorE2ECase.drive
    sample = w4.TestWorkbenchResources.sample

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = int(time.time())
        self.start = now - now % 60 - w4.ROWS * 60
        folder = self.kept / "resources"
        folder.mkdir()
        (folder / "samples.jsonl").write_text(self.jsonl([self.sample(index) for index in range(w4.ROWS)]), encoding="utf-8")
        (folder / "tokens.jsonl").write_text("", encoding="utf-8")
        self.page_url = f"http://localhost:{self.port}/"

    def step(self, width: int, height: int, name: str, source: str) -> dict:
        return {"width": width, "height": height, "url": f"{self.page_url}?{width}-{name}#resources", "wait": 1200, "probe": probe(source), "shot": str(OUT / f"chromium-{width}-{name}.png")}

    def test_overview_off_shows_one_panel_the_buttons_and_keys_step_with_wrap_a_field_keeps_its_keys_and_a_reload_keeps_the_mode(self):
        first, second = self.drive([self.step(1366, 768, "switch", SWITCH), {**self.step(1366, 768, "switch-kept", RELOAD), "wait": 1500}], None, init=w4.GUARD)["results"]
        self.assertNotIn("error", first, first)
        self.assertEqual(first["overview"], {"panels": ["resources-hardware", "resources-tokens", "resources-accounts"], "label": None, "pressed": "true", "back": True})
        self.assertEqual(first["single"], {"panels": ["resources-hardware"], "label": "Hardware 1/3", "pressed": "false"})
        self.assertEqual(first["steps"], [
            {"panels": ["resources-tokens"], "label": "Tokens 2/3"},
            {"panels": ["resources-accounts"], "label": "Accounts 3/3"},
            {"panels": ["resources-hardware"], "label": "Hardware 1/3"},
            {"panels": ["resources-accounts"], "label": "Accounts 3/3"},
            {"panels": ["resources-tokens"], "label": "Tokens 2/3"},
        ])
        self.assertEqual(first["right"], {"panels": ["resources-accounts"], "label": "Accounts 3/3", "prevented": True})
        self.assertEqual(first["left"], {"panels": ["resources-tokens"], "label": "Tokens 2/3", "prevented": True})
        self.assertEqual(first["typed"], {"panels": ["resources-tokens"], "label": "Tokens 2/3", "prevented": False})
        self.assertEqual(first["unpicked"], {"panels": ["resources-accounts"], "label": "Accounts 2/2"})
        self.assertFalse(first["wide"])
        self.assertEqual(w4.quiet(first["violations"]), [])
        self.assertNotIn("error", second, second)
        self.assertEqual(second["kept"], {"panels": ["resources-accounts"], "label": "Accounts 2/2", "pressed": "false"})
        self.assertEqual(second["back"], {"panels": ["resources-hardware", "resources-accounts"], "label": None, "pressed": "true"})


if __name__ == "__main__":
    unittest.main()
