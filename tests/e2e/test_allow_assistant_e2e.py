from __future__ import annotations

import json
import os
import shutil
import unittest

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import ASK, CARD_READY, AssistantRunner, shots_dir

OUT = shots_dir("hub-203-shots")
COMMAND = "git show abcdef1 --stat"
RESULT = '{"picks": ["literal", "literal", "sha", "literal"], "reason": "A sha recurs; keep the rest fixed."}'
PROBE = """(async () => {@HELPERS@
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
class TestAllowAssistant(AssistantRunner, HubCase):
    result = RESULT
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def test_chromium_opens_the_assistant_applies_its_picks_and_still_needs_sign(self):
        self.claim("s1", "Skills")
        self.create_ask({**ASK, "command": COMMAND, "timeout": 3600})
        self.start_assistant()
        step = {"width": 1366, "height": 900, "url": f"http://localhost:{self.port}/?assist#tasks/match", "wait": 1500, "probe": PROBE.replace("@HELPERS@", base.HELPERS + CARD_READY), "shot": str(OUT / "chromium-allow-assistant.png")}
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
