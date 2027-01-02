"""Show and cover the note of one account, by mouse and by keyboard (551)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_workbench_w4_e2e as w4
from _probe_files import filed
from hub_case import HubCase
from hub_e2e_browser import needs_chromium, shots
from kvb_orchestrator import accounts

OUT = shots("hub-551-shots")
PART = "Q7Q7"
KEY = "gh" + "o_" + "Q7" * 12
COVERED = "key for the laptop: ••••"
SHOW, COVER = "Show the note of one@example.org", "Cover the note of one@example.org"


@needs_chromium
class TestAccountNote(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    sample = w4.TestWorkbenchResources.sample
    sampled = w4.TestWorkbenchResources.sampled

    def setUp(self) -> None:
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.sampled(w4.ROWS)
        account = {"provider": "Anthropic", "email": "one@example.org", "reset": {"day": 1, "time": "12:00"}, "resubscribe": "", "autorenew": True, "limit": 1000, "note": f"key for the laptop: {KEY}"}
        self.id = self.httpd.hub.accounts.ledger.add(accounts.valid_account(account))["id"]

    def steps(self, width: int, height: int) -> list[dict]:
        button = f'tr[data-account="{self.id}"] [data-cell="note"] button'
        acts = [
            ("look", False, {"url": f"http://localhost:{self.port}/?{width}#resources", "shot": str(OUT / f"chromium-{width}-account-note.png")}),
            ("click", True, {}), ("click", False, {}), ("look", True, {"tabTo": button, "keys": ["Enter"]}), ("look", False, {"keys": ["Space"]}), ("click", True, {}), ("leave", False, {}),
        ]
        return [{"width": width, "height": height, **more, "probe": filed("account_note", id=self.id, part=PART, act=act, shown=shown)} for act, shown, more in acts]

    def test_chromium_shows_one_note_after_the_passkey_and_covers_it_by_mouse_by_keyboard_and_when_the_page_is_left(self) -> None:
        sizes = (base.WIDTHS[0], base.WIDTHS[2])
        data = self.drive([step for size in sizes for step in self.steps(*size)], self.authenticator(), init=w4.GUARD)
        self.assertEqual(data["errors"], [])
        half = len(data["results"]) // 2
        for size, results in zip(sizes, (data["results"][:half], data["results"][half:]), strict=True):
            with self.subTest(size=size):
                for number, found in enumerate(results):
                    self.assertNotIn("error", found, found)
                    self.assertEqual((found["settled"], found["editing"], found["wide"], w4.quiet(found["violations"])), (True, False, False, []), (number, found))
                shown = [(found["page"], found["label"]) for found in results]
                self.assertEqual(shown, [(False, SHOW), (True, COVER), (False, SHOW), (True, COVER), (False, SHOW), (True, COVER), (False, SHOW)])
                self.assertEqual({found["text"] for found in results if not found["page"]}, {COVERED})
                self.assertEqual([results[step]["focus"] for step in (3, 4)], [True, True])
                self.assertFalse(results[-1]["left"])
        self.assertEqual(len(self.httpd.hub.audit.item_rows(f"account:{self.id}")), 6)


if __name__ == "__main__":
    unittest.main()
