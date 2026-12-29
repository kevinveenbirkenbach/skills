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
from test_gamepad_e2e import PAD

PROBE = HERE / "probes" / "pad_pause.js"
PROFILE = "() => { localStorage.setItem('kvb-orchestrator.pad-seen', 'true'); localStorage.setItem('kvb-orchestrator.key-profiles', JSON.stringify({active: ['xbox360'], own: []})); }"


@needs_chromium
class TestPadPause(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def test_a_pad_press_right_after_the_card_left_by_itself_decides_nothing_and_says_so(self):
        base.OUT.mkdir(parents=True, exist_ok=True)
        key = signing.call_key("Bash", {"command": "make docs"})
        left = self.create_ask({**ASK, "command": "make docs", "call_key": key, "bound": True, "timeout": 600})
        later = self.create_ask({**ASK, "command": "make lint", "session": "s2", "timeout": 600})
        names = json.dumps({"left": left, "session": ASK["session"], "key": key})
        flow = f"(async () => {{{base.HELPERS}return ({PROBE.read_text(encoding='utf-8')})({{all, sleep, text, until}}, {names});}})()"
        found = self.drive([{"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/#tasks/match", "probe": flow, "shot": str(base.OUT / "chromium-1366-pad-pause.png")}],
                           None, init=f"() => {{ ({PAD})(); ({PROFILE})(); }}")["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual((found["inside"], found["next"], found["front"], found["sheets"]), (True, f"ask:{later}", f"ask:{later}", []), found)
        self.assertEqual([toast for toast in found["toasts"] if "just came to the front" in toast][1:], [], found)
        self.assertIn("Your press decided nothing", "".join(found["toasts"]))


if __name__ == "__main__":
    unittest.main()
