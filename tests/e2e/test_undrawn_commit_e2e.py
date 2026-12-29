from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_e2e_browser import needs_chromium
from hub_support import ASK, signing

PROBES = HERE / "probes"
COMMAND = "git commit -m 'merge main'"
WHY = "too large to show here (751 paths changed, a preview lists at most 500)"
SAID = "Too large to show here (751 paths changed, a preview lists at most 500), please answer in the editor window"


@needs_chromium
class TestUndrawnCommit(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def probed(self, name: str, view: str, names: dict) -> dict:
        """Args:
            name: the file below probes/ that holds the browser's steps.
            view: the task view it runs in.
            names: what the steps read beside the helpers.
        """
        base.OUT.mkdir(parents=True, exist_ok=True)
        steps = (PROBES / f"{name}.js").read_text(encoding="utf-8")
        flow = f"(async () => {{{base.HELPERS}return ({steps})({{all, sleep, text, until}}, {json.dumps(names)});}})()"
        data = self.drive([{"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/#tasks/{view}", "probe": flow, "shot": str(base.OUT / f"chromium-1366-{name}.png")}], None)
        return data["results"][0]

    def test_a_commit_too_large_for_its_card_offers_no_accept_and_leaves_once_the_editor_answered(self):
        key = signing.call_key("Bash", {"command": COMMAND})
        ask = self.create_ask({**ASK, "command": COMMAND, "call_key": key, "bound": True, "timeout": 600, "no_diff": WHY})
        found = self.probed("undrawn_commit", "match", {"ask": ask, "session": ASK["session"], "key": key})
        self.assertNotIn("error", found, found)
        self.assertEqual((found["why"], found["accept"], found["reject"]), (f"{SAID}.", True, False), found)
        self.assertIn(SAID, found["tip"])
        self.assertEqual([toast for toast in found["toasts"] if "something else" in toast], [], found)
        self.assertEqual((found["stays"], found["status"], found["left"]), (True, 200, True), found)
        self.assertNotEqual(self.httpd.hub.asks.get(ask)["status"], "approved")

    def test_a_grant_of_a_commit_no_hook_gave_a_reason_for_names_the_editor_and_no_changed_content(self):
        ask = self.create_ask({**ASK, "command": COMMAND, "timeout": 600})
        found = self.probed("undrawn_grant", "operator", {"ask": ask})
        self.assertNotIn("error", found, found)
        self.assertIn("Its diff did not reach the hub, please answer in the editor window", found["toast"] or "")
        self.assertNotIn("something else", found["toast"])


if __name__ == "__main__":
    unittest.main()
