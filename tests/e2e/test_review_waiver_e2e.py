from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from kvb_orchestrator import batches
from review_support import door_of, fixture, git, install, review, session_home

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "review-waiver-shots")))
PROBE = """(async () => {@HELPERS@@LABELS@
  window.confirm = () => true;
  let asked = 0;
  const get = navigator.credentials.get.bind(navigator.credentials);
  navigator.credentials.get = (options) => {
    asked += 1;
    return get(options);
  };
  const posted = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (["/api/sign", "/api/inbox/approve"].includes(String(path))) {
      posted.push(String(path));
    }
    return send(path, init);
  };
  const label = (button) => text(button.querySelector("strong") || button);
  const row = await until(() => rowOf("@TREE@"), 10000);
  if (!row) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const options = all("button.option", row).map(label);
  const recommended = all("button.option.recommended", row).map(label);
  all("button.option", row).find((button) => label(button) === "@WAIVE@").click();
  const gone = Boolean(await until(() => !rowOf("@TREE@"), 20000));
  return {options, recommended, asked, posted, gone, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestReviewWaiver(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        self.claim("s2", "Stage")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = session_home(self.root, install(self.root, with_quality=False))
        self.repo = fixture(self.root)
        self.tree = git(self.repo, "rev-parse", "HEAD^{tree}").strip()

    def review(self, *args: str) -> subprocess.CompletedProcess:
        return review(self.root, self.env, *args)

    def hook(self) -> subprocess.CompletedProcess:
        command = f"operator.py add skills-push --dir {self.repo} --command gipsn --reason push --check pushed:{self.repo}"
        script = self.root / "skills" / "kvb-code-review" / "scripts" / "review.py"
        event = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
        return subprocess.run([sys.executable, "-I", str(script), "hook"], input=event, env=self.env, capture_output=True, text=True, timeout=60, check=False)

    def test_chromium_signs_the_waiver_card_with_the_passkey_and_the_hook_then_lets_the_push_row_through(self):
        OUT.mkdir(parents=True, exist_ok=True)
        card = json.loads(self.review("question", "--repo", str(self.repo)).stdout)
        waive = next(option["label"] for option in card["options"] if option["label"] != card["recommended"])
        requested = self.tool("decision_request", {"question": card["question"], "options": card["options"], "agent": "Stage", "recommended": card["recommended"]})
        self.assertFalse(requested["isError"], requested)
        decision = requested["structuredContent"]["id"]
        refused = self.hook()
        self.assertEqual(refused.returncode, 2, refused.stderr)
        probe = PROBE.replace("@HELPERS@", base.HELPERS).replace("@LABELS@", base.LABELS).replace("@TREE@", self.tree).replace("@WAIVE@", waive)
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?waiver#stream/inbox", "wait": 0, "probe": probe, "shot": str(OUT / "chromium-1366-review-waiver.png")}
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive([step], self.authenticator())
            (OUT / "chromium-review-waiver.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
            self.settle(lambda: self.choice(decision) == waive)
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual((found["options"], found["recommended"]), ([option["label"] for option in card["options"]], [card["recommended"]]), found)
        self.assertEqual((found["asked"], found["posted"], found["gone"], found["wide"]), (1, ["/api/sign", "/api/inbox/approve"], True, False), found)
        state = self.tool("decision_wait", {"id": decision, "timeout_seconds": 0})["structuredContent"]
        spent = self.tool("operator_message", {"id": state["message"], "text": state["answer"], "purpose": "waive"}, "Stage")["structuredContent"]
        hub = self.root / "waive.json"
        hub.write_text(json.dumps(spent), encoding="utf-8")
        waived = self.review("waive", "--repo", str(self.repo), "--message", state["message"], "--answer", state["answer"], "--agent", "Stage", "--hub", str(hub))
        self.assertEqual(waived.returncode, 0, waived.stderr)
        self.assertEqual(self.review("status", "--repo", str(self.repo)).stdout.strip(), "review: waived")
        with door_of(self.root, self.session_proxy("Stage")):
            allowed = self.hook()
        self.assertEqual(allowed.returncode, 0, allowed.stderr)


if __name__ == "__main__":
    unittest.main()
