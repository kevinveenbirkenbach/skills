from __future__ import annotations

import json
import re
import sys
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import _account_use_case as host
import hub_e2e_kit as base
from hub_case import HubCase
from hub_e2e_browser import needs_chromium
from kvb_orchestrator import accounts
from test_hub_accounts import ACCOUNT

VIEW = (HERE / "account_use_view.js").read_text(encoding="utf-8")
HOUR = 3600
DAY = 24 * HOUR
FIRST, SECOND, THIRD = "one", "two", "three"


@needs_chromium
class TestAccountUse(HubCase):
    drive = base.OrchestratorE2ECase.drive
    theme = "light"

    def setUp(self):
        super().setUp()
        base.OUT.mkdir(parents=True, exist_ok=True)
        hub = self.httpd.hub
        hub.settings.put({**hub.settings.get(), "theme": self.theme}, hub.settings.get())
        self.now = int(time.time())
        self.file = self.kept / "resources" / "account-use.json"
        self.file.parent.mkdir()
        self.ids = {name: hub.accounts.ledger.add(accounts.valid_account({**ACCOUNT, "email": self.address(name), "limit": limit, "autorenew": True, "resubscribe": ""}))["id"]
                    for name, limit in ((FIRST, ACCOUNT["limit"]), (SECOND, ACCOUNT["limit"]), (THIRD, None))}
        self.resets = {FIRST: self.now + 2 * DAY, SECOND: self.now - DAY}
        self.write(76)

    def address(self, name: str) -> str:
        return ACCOUNT["email"].replace("one", name)

    def write(self, share: float, error: str = "") -> None:
        reading = {
            FIRST: {"readings": [[self.now - 5 * HOUR, 60, self.resets[FIRST]], [self.now - 600, share, self.resets[FIRST]]], "models": [{"name": "Fable", "percent": 91, "resets": self.resets[FIRST]}]},
            SECOND: {"readings": [[self.now - 2 * DAY, 97, self.resets[SECOND]]], "models": []},
        }
        self.file.write_text(json.dumps({
            "version": 1, "checked": self.now - 600, "account": host.use.key_of(self.address(FIRST)), "error": error, "until": 0,
            "accounts": {host.use.key_of(self.address(name)): kept for name, kept in reading.items()},
        }), encoding="utf-8")

    def walk(self, size: tuple[int, int], name: str, steps: list[dict]) -> list:
        """Args:
            size: width and height of the window.
            name: names the picture of the last step.
            steps: driver steps after the first, which opens the accounts.

        Returns:
            What each step's probe found.
        """
        width, height = size
        first = {"url": f"http://{self.host}/?{name}-{width}#resources", "probe": "accountUseView.settled().then(accountUseView.room)"}
        plan = [{"width": width, "height": height, **step} for step in (first, *steps)]
        plan[-1]["shot"] = str(base.OUT / f"account-use-{name}-{self.theme}-{width}.png")
        data = self.drive(plan, None, init=VIEW)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for step, found in zip(plan, data["results"], strict=True):
            self.assertFalse(isinstance(found, dict) and "error" in found, (step, found))
        return data["results"][1:] if steps else data["results"]

    def seen(self, name: str) -> str:
        return f"accountUseView.read('{self.ids[name]}')"

    def test_each_account_shows_its_value_its_kind_and_age_at_three_widths(self):
        center = "accountUseView.one('#main .res-accounts').scrollIntoView({block: 'center'})"
        for size in base.WIDTHS:
            with self.subTest(size=size):
                first, second, third, advice, room, scheme, bars, hint = self.walk(size, "values", [
                    {"probe": self.seen(FIRST)}, {"probe": self.seen(SECOND)}, {"probe": self.seen(THIRD)}, {"probe": "accountUseView.advice()"},
                    {"probe": "accountUseView.room()"}, {"probe": f"({center}, accountUseView.pause(200).then(() => document.documentElement.style.colorScheme))"},
                    {"probe": "[...document.querySelectorAll('#main .res-accounts .acc-bar')].map((bar) => Math.round(bar.getBoundingClientRect().left))"},
                    {"probe": f"((bar) => bar.dataset.tip ?? bar.title)(document.querySelector('[data-usage=\"{self.ids[FIRST]}\"]'))"},
                ])
                self.assertEqual((len(bars), len(set(bars))), (3, 1), bars)
                self.assertRegex(hint, r"; 760 tokens used$")
                self.assertEqual((first["value"], first["kind"], first["now"]), ("76 %", "read", "76"))
                self.assertEqual((first["line"], first["models"]), ("read 10 minutes ago", ["Fable91 %"]))
                self.assertRegex(first["ahead"], r"^full on [A-Z][a-z]{2} [0-2][0-9]:[0-5][0-9]$")
                self.assertEqual((second["value"], second["kind"], second["said"], second["pace"]), ("–", "reset", "reset, not read since", "none"))
                self.assertEqual(second["line"], "reset, not read since, last read 2 days ago")
                self.assertEqual((first["tint"], second["tint"], third["tint"]), ("amber", None, None))
                for unknown in (second, third):
                    self.assertRegex(unknown["why"], r"\bnobody knows its use; the next reset is \S")
                self.assertEqual((third["value"], third["kind"], third["line"], third["ahead"]), ("–", "none", "not read yet", "no forecast yet"))
                self.assertRegex(advice["take"] + advice["next"], re.escape(self.address(FIRST)))
                self.assertTrue(advice["reader"].startswith("Last look"), advice)
                self.assertEqual(room, {"sideways": False, "cut": 0, "outside": 0})
                self.assertEqual(scheme, self.theme)

    def test_only_the_answered_question_sets_a_value_by_hand_and_the_next_reading_takes_over(self):
        one = self.ids[THIRD]
        asked, dropped, stored = self.walk(base.WIDTHS[1], "by-hand", [
            {"probe": f"accountUseView.drag('{one}') || accountUseView.type('{one}', '35').then(accountUseView.question)"},
            {"probe": f"accountUseView.answer('{one}', false)"},
            {"probe": f"accountUseView.type('{one}', '35', true).then(() => accountUseView.answer('{one}', true))"},
        ])
        self.assertEqual(asked, f"Store 35 % as the used share of {self.address(THIRD)}? It shows as “by hand” until the host reads the account again.")
        self.assertEqual((dropped["value"], dropped["kind"]), ("–", "none"))
        self.assertEqual((stored["value"], stored["kind"], stored["line"]), ("35 %", "hand", "by hand just now"))
        kept = json.loads(self.file.read_text(encoding="utf-8"))
        kept["accounts"][host.use.key_of(self.address(THIRD))] = {"readings": [[self.now + 60, 41, self.now + 3 * DAY]], "models": []}
        self.file.write_text(json.dumps(kept), encoding="utf-8")
        read, = self.walk(base.WIDTHS[1], "read-after-hand", [{"probe": self.seen(THIRD)}])
        self.assertEqual((read["value"], read["kind"]), ("41 %", "read"))

    def test_the_open_page_takes_a_new_reading_without_a_reload(self):
        self.write(76, "refused")
        later = threading.Timer(4, self.write, (83,))
        later.start()
        self.addCleanup(later.join)
        before, taken, after = self.walk(base.WIDTHS[1], "followed", [
            {"probe": "accountUseView.advice()"}, {"probe": f"accountUseView.becomes('{self.ids[FIRST]}', '83 %')"}, {"probe": "accountUseView.advice()"},
        ])
        self.assertRegex(before["reader"], r"Claude Code got no figures itself; the hub waits an hour")
        self.assertTrue(taken)
        self.assertRegex(after["reader"], r"^Last look")


class TestAccountUseInTheDark(TestAccountUse):
    theme = "dark"
    test_only_the_answered_question_sets_a_value_by_hand_and_the_next_reading_takes_over = None
    test_the_open_page_takes_a_new_reading_without_a_reload = None


if __name__ == "__main__":
    unittest.main()
