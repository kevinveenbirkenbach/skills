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
import test_workbench_w4_e2e as w4
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-205-shots")))
PROBE = """(async () => {@HELPERS@
  if (!(await queuePage())) return {error: "no Tasks › Queue"};
  const tab = () => document.querySelector(`${QUEUE_PAGE} .queue-subs [data-sub="settings"]`);
  if (!(await until(tab, 8000))) return {error: "no queue sub tabs"};
  tab().click();
  const form = () => document.querySelector("form.agent-feedback");
  if (!(await untilPaged(form, 8000))) return {error: "no agent feedback form"};
  const select = (outcome, key) => form().querySelector(`select[name="feedback-${outcome}-${key}"]`);
  const before = ["success", "failure", "cancel"].map((outcome) => [select(outcome, "channel").value, select(outcome, "content").value]);
  select("success", "channel").value = "off";
  select("cancel", "content").value = "note";
  form().requestSubmit();
  await sleep(1500);
  const saved = await (await fetch("/api/state", {credentials: "same-origin"})).json();
  return {before, legends: [...form().querySelectorAll("legend")].map((node) => node.textContent), saved: saved.settings.feedback};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAgentFeedback(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        self.base = f"http://{self.host}/"

    def test_chromium_saves_the_agent_feedback_section_and_mirrors_it_for_operator(self):
        OUT.mkdir(parents=True, exist_ok=True)
        step = {"width": 1366, "height": 900, "url": f"{self.base}#tasks/queue", "wait": 1500, "probe": PROBE.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-agent-feedback.png")}
        data = self.drive([step], None, init=w4.GUARD)
        (OUT / "chromium-agent-feedback.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["before"], [["post", "code"], ["call", "code"], ["call", "code"]])
        self.assertEqual(found["legends"], ["✅ Success", "❌ Failure", "🚫 Cancel"])
        chosen = {"success": {"channel": "off", "content": "code"}, "failure": {"channel": "call", "content": "code"}, "cancel": {"channel": "call", "content": "note"}}
        self.assertEqual(found["saved"], chosen)
        self.assertEqual(json.loads((self.council / "feedback.json").read_text(encoding="utf-8")), chosen)


if __name__ == "__main__":
    unittest.main()
