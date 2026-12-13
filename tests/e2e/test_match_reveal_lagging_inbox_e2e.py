from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_match_review_e2e as matched
from hub_support import PAGE
from kvb_orchestrator import batches

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-reveal-lagging-shots")))
CLEAR = "plain-lagging-words"
DIFF = [{"path": "app.py", "status": "M", "mode": "100644", "additions": 1, "deletions": 1, "patch": "@@ -1 +1 @@\n-old\n+••••", "note": "masked"}]
SEALED = {"app.py": f'@@ -1 +1 @@\n-old\n+api_key = "{CLEAR}"'}
INIT = """() => {
  const real = window.fetch.bind(window);
  window.e2eStates = 0;
  window.e2eReveals = [];
  window.fetch = async (input, options) => {
    const url = new URL(String(input && input.url ? input.url : input), location.href).pathname;
    if (url.includes("/reveal")) {
      window.e2eReveals.push([url.replace(/^.*[/]api[/]diffs[/]/, ""), JSON.parse(options.body).paths]);
    }
    const response = await real(input, options);
    if (url !== "/api/state" || !response.ok) {
      return response;
    }
    const data = await response.json();
    window.e2eStates += 1;
    data.inbox = data.inbox.filter((item) => item.id !== "@ID@");
    return new Response(JSON.stringify(data), {status: response.status, headers: {"Content-Type": "application/json"}});
  };
}"""
PROBE = """(async () => {@HELPERS@@CARD@
  const toasts = [];
  const watch = new MutationObserver(() => all("#toasts .notice").map(text).filter((words) => !toasts.includes(words)).forEach((words) => toasts.push(words)));
  watch.observe(document.getElementById("toasts"), {childList: true, subtree: true});
  await screenShown(8000);
  if (!(await pick("review:@ID@"))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const lagging = Boolean(await until(() => window.e2eStates > 0, 15000));
  await sleep(400);
  await seeFiles();
  const accept =() => card() && card().closest(".match-stack").querySelector(".match-accept");
  const clear = () => Boolean(card()) && card().dataset.card === "review:@ID@" && text(card()).includes("@CLEAR@");
  for (let presses = 0; presses < 4 && !window.e2eReveals.some(([path]) => path.endsWith("/reveal")); presses += 1) {
    accept().click();
    await until(() => window.e2eReveals.length || toasts.length, 4000);
    await sleep(300);
  }
  const revealed = Boolean(await until(clear, 8000));
  const states = window.e2eStates;
  await until(() => window.e2eStates > states, 15000);
  await sleep(500);
  const kept = clear();
  const reveals = window.e2eReveals.length;
  const leaves = () => !card() || card().dataset.card !== "review:@ID@";
  for (let presses = 0; presses < 4 && !leaves(); presses += 1) {
    await seeFiles();
    accept().click();
    await until(leaves, 3000);
  }
  const accepted = leaves();
  watch.disconnect();
  return {lagging, revealed, kept, reloaded: window.e2eStates > states, again: window.e2eReveals.length - reveals, accepted, reveals: window.e2eReveals, toasts};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchRevealLaggingInbox(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        result = self.tool("review_request", {**self.arguments("fix: lagging inbox", "", self.page("lagging.html", PAGE)), **self.branched("fix/lagging"), "agent": "Stage", "diff": DIFF, "sealed": SEALED})
        self.assertFalse(result["isError"], result)
        self.review = result["structuredContent"]["id"]

    def test_chromium_accept_reveals_a_masked_commit_card_whose_review_the_state_inbox_does_not_list_yet(self):
        probe = matched.probe(PROBE, ID=self.review, CLEAR=CLEAR)
        step = {"width": 1366, "height": 900, "url": f"http://localhost:{self.port}/?lagging#tasks/match", "wait": 1500, "shot": str(OUT / "chromium-lagging.png"), "probe": probe}
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive([step], self.authenticator(), init=INIT.replace("@ID@", self.review))
        (OUT / "chromium-lagging.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error and "(style-src-elem)" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertTrue(found["lagging"], found)
        self.assertFalse([words for words in found["toasts"] if "its request is gone" in words], found)
        self.assertEqual(found["reveals"], [[f"review/{self.review}/reveal/sign", ["app.py"]], [f"review/{self.review}/reveal", ["app.py"]]], found)
        self.assertEqual((found["revealed"], found["reloaded"], found["kept"], found["again"], found["accepted"]), (True, True, True, 0, True), found)


if __name__ == "__main__":
    unittest.main()
