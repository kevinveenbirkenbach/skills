from __future__ import annotations

import json
import os
import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import tempfile

import hub_e2e_kit as base
import hub_support
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-271-shots")))
WIDTH, HEIGHT = 1366, 768
TAKES = ["first take", "second take"]
STUB = """() => {
  const takes = @TAKES@;
  const fetched = window.fetch.bind(window);
  window.__takes = {posted: 0};
  window.fetch = (path, init) => {
    if (String(path) !== "/api/stt") {
      return fetched(path, init);
    }
    const text = takes[window.__takes.posted % takes.length];
    window.__takes.posted += 1;
    return Promise.resolve(new Response(JSON.stringify({text}), {status: 200, headers: {"Content-Type": "application/json"}}));
  };
}"""
TWO_TAKES = """(async () => {@HELPERS@
  const micOf = (field) => (field && field.id ? document.querySelector(`button.mic[aria-controls="${CSS.escape(field.id)}"]`) : null);
  const other = () => document.querySelector('#main textarea[aria-label^="Other answer to "]');
  const composer = () => document.querySelector('#main .radio-page textarea[aria-label="Message"]');
  const take = async (find) => {
    const field = await e2eWaits.until(() => micOf(find()) && find(), 15000);
    field.scrollIntoView({block: "center"});
    field.focus();
    field.select();
    const posted = window.__takes.posted;
    micOf(field).click();
    if (!(await until(() => micOf(find()) && micOf(find()).getAttribute("aria-pressed") === "true", 8000))) {
      return {error: "no recording", title: micOf(find()) ? micOf(find()).title : null};
    }
    await need("the first second of the recording", () => /^Recording [1-9]/.test(text(document.getElementById("mic-live"))));
    micOf(find()).click();
    await until(() => window.__takes.posted > posted && micOf(find()) && micOf(find()).dataset.rec === "idle", 20000);
    await rest();
    return find().value;
  };
  const takes = async (find) => {
    const field = await until(find, 15000);
    if (!field) {
      return {error: "no field"};
    }
    field.value = "";
    field.dispatchEvent(new Event("input", {bubbles: true}));
    return [await take(find), await take(find)];
  };
  await screenShown(8000);
  await wholeEntry(await untilPaged(() => document.querySelector("#main li.entry.k-decision.waiting"), 15000));
  const choice = await takes(other);
  await radioPage();
  const radio = await takes(composer);
  return {choice, radio, posted: window.__takes.posted};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestVoiceAppends(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.claim("s1", "Skills")
        decided = self.tool("decision_request", {"question": "Keep both takes?", "options": hub_support.OPTIONS, "agent": "Skills", "recommended": ""})
        self.assertFalse(decided["isError"], decided)
        self.snapshot()

    def test_chromium_keeps_both_takes_in_the_other_answer_and_the_radio_composer_at_1366(self):
        step = {"width": WIDTH, "height": HEIGHT, "url": f"http://localhost:{self.port}/?{WIDTH}#stream", "probe": TWO_TAKES.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / f"chromium-{WIDTH}-two-takes.png"), "gesture": True}
        data = self.drive([step], None, init=STUB.replace("@TAKES@", json.dumps(TAKES)))
        (OUT / "chromium-voice-append.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        both = [TAKES[0], " ".join(TAKES)]
        self.assertEqual(found["choice"], both, found)
        self.assertEqual(found["radio"], both, found)
        self.assertEqual(found["posted"], 2 * len(TAKES), found)


if __name__ == "__main__":
    unittest.main()
