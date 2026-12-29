from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_e2e_browser import needs_chromium

PROBE = HERE / "probes" / "sudo_summary.js"
CARD = "operator:operator/sudopin"


@needs_chromium
class TestSudoSummary(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        base.OUT.mkdir(parents=True, exist_ok=True)
        self.claim("s1", "Skills session")
        script = self.outside / "root.sh"
        text = "#!/bin/bash\nsudo systemctl restart nginx\n"
        script.write_text(text, encoding="utf-8")  # nocheck: clean.embedded-code -- the card shows this text, nothing runs it
        pinned = f"/usr/bin/python3.14 -I /opt/skills/pins.py run --pin {script} {hashlib.sha256(text.encode()).hexdigest()} -- bash {script}"
        self.write_council({"rasci.json": {"operator/sudopin": {"title": pinned, "workdir": str(self.outside), "description": "why", "check": "done", "roles": {"Skills": "A", "Operator": "R"}}}})

    def accept_by(self, key: str, ready: bool) -> dict:
        names = json.dumps({"card": CARD, "accept": key, "ready": ready})
        flow = f"(async () => {{{base.HELPERS}return ({PROBE.read_text(encoding='utf-8')})({{all, sleep, text, until}}, {names});}})()"
        name = f"chromium-1366-sudo-summary-{'tab' if ready else 'space'}.png"
        found = self.drive([{"width": 1366, "height": 900, "url": f"http://localhost:{self.port}/#tasks/match", "probe": flow, "shot": str(base.OUT / name)}], None)["results"][0]
        self.assertNotIn("error", found, found)
        return found

    def test_space_and_the_second_tab_on_the_summary_of_a_root_card_accept_it_once_held_for_a_second(self):
        for key, ready in ((" ", False), ("Tab", True)):
            with self.subTest(key=key):
                self.assertEqual(self.accept_by(key, ready), {"summary": "true", "ready": ready, "holding": "true", "short": [CARD, 0], "held": 1})


if __name__ == "__main__":
    unittest.main()
