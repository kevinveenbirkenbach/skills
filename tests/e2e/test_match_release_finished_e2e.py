from __future__ import annotations

import json
import sys
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import _probe_files as probe_files
import hub_e2e_kit as base
import match_deck_kit as deck_kit
from hub_case import HubCase
from hub_e2e_browser import needs_chromium, shots
from hub_support import ASK, signing
from kvb_orchestrator import batches

MARK = "f" * 64
NOTICE = "already done or removed elsewhere"
COMMANDS = ("make deploy", "make backup")


@needs_chromium
class TestMatchReleaseFinished(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        self.claim("s1", "Skills session")
        self.elsewhere, self.here = (
            self.create_ask({**ASK, "command": command, "call_key": signing.call_key("Bash", {"command": command}), "timeout": 600}) for command in COMMANDS
        )

    def answered_elsewhere(self) -> None:
        self.httpd.hub.asks.change(self.elsewhere, {"status": "terminal"})

    def test_two_accepted_cards_one_answered_elsewhere_give_one_friendly_line_and_one_signature(self):
        out = shots("hub-432-shots")
        out.mkdir(parents=True, exist_ok=True)
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?432#tasks/match", "probe": probe_files.filed("release_finished", mark=MARK, notice=NOTICE), "shot": str(out / "chromium-release.png")}
        with unittest.mock.patch.object(batches, "UNDO", 0.3), deck_kit.on_opened_ask(self.httpd.hub, MARK, self.answered_elsewhere):
            data = self.drive([step], self.authenticator())
        (out / "chromium-release.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertCountEqual(found["decided"], [f"ask:{self.elsewhere}", f"ask:{self.here}"])
        friendly = [line for line in found["told"] if NOTICE in line]
        self.assertEqual(len(friendly), 1, found)
        self.assertIn(COMMANDS[0], friendly[0])
        self.assertNotIn(COMMANDS[1], friendly[0])
        self.assertEqual([line for line in found["told"] if "not possible" in line or "refused" in line], [], found)
        self.assertEqual((found["left"], self.ask_status(self.elsewhere, "0"), self.ask_status(self.here, "0")), ([], "terminal", "allowed"), found)


if __name__ == "__main__":
    unittest.main()
