from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time  # nocheck: clean.clones -- stdlib imports every e2e spec needs before it puts tests/ on sys.path; no shared module can import them earlier
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import ASK

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-203-shots")))
COMMAND = "git show abcdef1 --stat"
REPLY = {"result": '{"picks": ["literal", "literal", "sha", "literal"], "reason": "A sha recurs; keep the rest fixed."}', "usage": {"input_tokens": 280, "output_tokens": 30}}
PROBE = """(async () => {@HELPERS@
  await screenShown(8000);
  const card = () => document.querySelector('#main .match-stack .match-card.front[data-kind="ask"]');
  if (!(await until(() => card() && card().querySelector("[data-allow-similar]"), 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  card().querySelector("[data-allow-similar]").click();
  if (!(await until(() => document.querySelector("#sheet .allow-describe .allow-spark"), 6000))) {
    return {error: "no sentence field"};
  }
  const field = document.querySelector("#sheet .allow-describe-text");
  field.value = "allow this with any commit";
  field.dispatchEvent(new Event("input", {bubbles: true}));
  document.querySelector("#sheet .allow-spark").click();
  const panel = document.querySelector("#sheet .allow-suggestion");
  const apply = () => panel.querySelector(".allow-use");
  if (!(await until(apply, 20000))) {
    return {error: text(panel).slice(0, 300)};
  }
  const found = {harness: document.querySelector('#sheet select[aria-label="Harness"]').value, model: document.querySelector('#sheet select[aria-label="Model"]').value,
    reply: text(panel.querySelector(".allow-suggestion-reason")), tokens: panel.title, shown: text(panel)};
  apply().click();
  await until(() => document.querySelectorAll("#sheet .allow-chip")[2].dataset.class === "sha", 3000);
  await sleep(600);
  found.chip = document.querySelectorAll("#sheet .allow-chip")[2].dataset.class;
  found.sentence = text(document.querySelector("#sheet .allow-sentence-line"));
  found.sign = Boolean(document.querySelector("#sheet [data-sign]"));
  found.open = !document.getElementById("sheet").hidden;
  return found;
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAllowAssistant(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def runner(self, method: str, path: str, payload: object | None = None) -> dict:
        _, _, body = self.call(method, path, None if payload is None else json.dumps(payload).encode(), {**self.local(), "Content-Type": "application/json"})
        return json.loads(body) if body else {}

    def fake_runner(self, stop: threading.Event) -> None:
        while not stop.is_set():
            for job in self.runner("GET", "/api/runner/jobs").get("jobs", []):
                if job.get("kind") == "assistant":
                    self.runner("POST", f"/api/runner/{job['id']}/claim", {})
                    self.runner("POST", f"/api/runner/{job['id']}/report", {"output": json.dumps(REPLY), "code": 0, "refused": False})
            time.sleep(0.3)

    def test_chromium_opens_the_assistant_applies_its_picks_and_still_needs_sign(self):
        OUT.mkdir(parents=True, exist_ok=True)
        self.claim("s1", "Skills")
        self.create_ask({**ASK, "command": COMMAND, "timeout": 3600})
        self.runner("POST", "/api/runner/harnesses", {"installed": ["claude-code"]})
        stop = threading.Event()
        worker = threading.Thread(target=self.fake_runner, args=(stop,), daemon=True)
        worker.start()
        self.addCleanup(stop.set)
        step = {"width": 1366, "height": 900, "url": f"http://localhost:{self.port}/?assist#tasks/match", "wait": 1500, "probe": PROBE.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-allow-assistant.png")}
        data = self.drive([step], self.authenticator())
        (OUT / "chromium-allow-assistant.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual((found["harness"], found["model"]), ("claude-code", "haiku"), found)
        self.assertIn("A sha recurs", found["reply"])
        self.assertEqual(found["tokens"], "310 tokens")
        self.assertNotIn("310", found["shown"])
        self.assertNotIn("literal", found["shown"])
        self.assertEqual(found["chip"], "sha")
        self.assertIn("‹sha›", found["sentence"])
        self.assertTrue(found["sign"] and found["open"], found)
        self.assertEqual(self.httpd.hub.rules.listed(), [])


if __name__ == "__main__":
    unittest.main()
