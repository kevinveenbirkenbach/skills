from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_workbench_w4_e2e as w4
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-168-shots")))
MUTE = """(async () => {@HELPERS@
  const press = async () => {
    const event = new KeyboardEvent("keydown", {key: "M", shiftKey: true, bubbles: true, cancelable: true});
    document.body.dispatchEvent(event);
    await sleep(250);
    const opener = document.getElementById("tab-radio");
    const kept = JSON.parse(localStorage.getItem("kvb-orchestrator.radio") || "{}");
    return {prevented: event.defaultPrevented, muted: opener.dataset.muted, mode: kept.mode, back: localStorage.getItem("kvb-orchestrator.radio-unmute"), dim: getComputedStyle(opener).opacity};
  };
  if (!(await until(() => document.querySelector("#page-tools .res-overview"), 15000))) {
    return {error: text(document.getElementById("main"))};
  }
  if (document.activeElement && document.activeElement !== document.body) {
    document.activeElement.blur();
  }
  const before = document.getElementById("tab-radio").dataset.muted;
  const muted = await press();
  const unmuted = await press();
  return {before, muted, unmuted, violations: window.e2eViolations || null};
})()"""
KEPT = """
  const read = () => {
    const opener = document.getElementById("tab-radio");
    const kept = JSON.parse(localStorage.getItem("kvb-orchestrator.radio") || "{}");
    return {muted: opener.dataset.muted, mode: kept.mode, back: localStorage.getItem("kvb-orchestrator.radio-unmute"), dim: getComputedStyle(opener).opacity};
  };
  const shiftM = async () => {
    if (document.activeElement && document.activeElement !== document.body) {
      document.activeElement.blur();
    }
    document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "M", shiftKey: true, bubbles: true, cancelable: true}));
    await sleep(250);
    return read();
  };
  const ready = () => until(() => document.querySelector("#page-tools .res-overview") && document.getElementById("tab-radio"), 15000);
"""
QUIET = """(async () => {@HELPERS@@KEPT@
  if (!(await ready())) {
    return {error: text(document.getElementById("main"))};
  }
  localStorage.setItem("kvb-orchestrator.radio", JSON.stringify({...JSON.parse(localStorage.getItem("kvb-orchestrator.radio") || "{}"), mode: "quiet"}));
  return read();
})()"""
MUTED = """(async () => {@HELPERS@@KEPT@
  if (!(await ready())) {
    return {error: text(document.getElementById("main"))};
  }
  return {before: read(), muted: await shiftM()};
})()"""
RELOADED = """(async () => {@HELPERS@@KEPT@
  if (!(await ready())) {
    return {error: text(document.getElementById("main"))};
  }
  await sleep(300);
  return {reloaded: read(), unmuted: await shiftM(), violations: window.e2eViolations || null};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestRadioMute(HubCase):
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

    def test_shift_m_mutes_to_silence_and_back(self):
        step = {"width": 1366, "height": 768, "url": f"{self.page_url}?mute#resources", "wait": 1200, "probe": MUTE.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-1366-mute.png")}
        found = self.drive([step], None, init=w4.GUARD)["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["before"], "false")
        self.assertEqual({key: found["muted"][key] for key in ("prevented", "muted", "mode", "back")}, {"prevented": True, "muted": "true", "mode": "silence", "back": '"auto"'})
        self.assertLess(float(found["muted"]["dim"]), 1)
        self.assertEqual({key: found["unmuted"][key] for key in ("muted", "mode")}, {"muted": "false", "mode": "auto"})
        self.assertEqual(w4.quiet(found["violations"]), [])

    def test_shift_m_mute_survives_a_reload_and_a_second_press_restores_the_mode_before_it(self):
        steps = [
            {"width": 1366, "height": 768, "url": f"{self.page_url}?mute-seed#resources", "wait": 1200, "probe": QUIET.replace("@HELPERS@", base.HELPERS).replace("@KEPT@", KEPT)},
            {"width": 1366, "height": 768, "url": f"{self.page_url}?mute-on#resources", "wait": 1200, "probe": MUTED.replace("@HELPERS@", base.HELPERS).replace("@KEPT@", KEPT), "shot": str(OUT / "chromium-1366-muted.png")},
            {"width": 1366, "height": 768, "url": f"{self.page_url}?mute-reloaded#resources", "wait": 1200, "probe": RELOADED.replace("@HELPERS@", base.HELPERS).replace("@KEPT@", KEPT), "shot": str(OUT / "chromium-1366-muted-reloaded.png")},
        ]
        seeded, muted, reloaded = self.drive(steps, None, init=w4.GUARD)["results"]
        for found in (seeded, muted, reloaded):
            self.assertNotIn("error", found, found)
        self.assertEqual(seeded["mode"], "quiet", seeded)
        self.assertEqual((muted["before"]["muted"], muted["before"]["mode"]), ("false", "quiet"), muted)
        self.assertEqual({key: muted["muted"][key] for key in ("muted", "mode", "back")}, {"muted": "true", "mode": "silence", "back": '"quiet"'}, muted)
        self.assertEqual({key: reloaded["reloaded"][key] for key in ("muted", "mode", "back")}, {"muted": "true", "mode": "silence", "back": '"quiet"'}, reloaded)
        self.assertLess(float(reloaded["reloaded"]["dim"]), 1, reloaded)
        self.assertEqual({key: reloaded["unmuted"][key] for key in ("muted", "mode")}, {"muted": "false", "mode": "quiet"}, reloaded)
        self.assertEqual(w4.quiet(reloaded["violations"]), [])


if __name__ == "__main__":
    unittest.main()
