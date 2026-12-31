from __future__ import annotations

import json
import os
import subprocess
import unittest
from pathlib import Path

from hub_support import HUB
from kvb_orchestrator.accountuse import ERRORS
from test_hub_accounts import mutated

MODULE = HUB / "templates" / "accountuse.js"
PROBE = Path(__file__).resolve().parent / "account_use_probe.js"


def probed(module: Path) -> dict:
    done = subprocess.run(["node", str(PROBE), str(module)], capture_output=True, text=True, timeout=60, check=False, env={**os.environ, "TZ": "Europe/Berlin"})
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


class TestAdvice(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = probed(MODULE)

    def test_the_account_whose_week_ends_first_with_something_left_is_taken_and_the_reason_is_named(self):
        self.assertEqual(self.found["first"], {"take": ["sooner", "ends", "Its week ends first, on day 2, and 41 % of it is left; what is left then is lost"], "next": "full"})

    def test_an_account_reset_and_not_read_since_may_be_taken_and_says_so(self):
        name, why, words = self.found["reset"]["take"]
        self.assertEqual((name, why), ("back", "reset"))
        self.assertIn("reset and not read since", words)

    def test_when_every_account_was_reset_and_none_read_since_the_use_is_unknown_and_none_is_named(self):
        self.assertEqual(self.found["unknown"], {"take": [None, "unknown", "Nobody knows: every account was reset and none was read since"], "next": "back"})
        self.assertEqual(self.found["partly"]["take"][:2], ["back", "reset"])

    def test_an_account_nobody_read_is_taken_only_when_no_known_one_has_something_left(self):
        self.assertEqual(self.found["unread"]["take"][:2], ["known", "ends"])
        self.assertEqual(self.found["guess"]["take"][:2], ["new", "unread"])

    def test_with_every_account_used_up_the_first_one_filled_again_is_named_with_its_day(self):
        self.assertEqual(self.found["none"], {"take": ["full", "none", "Every account is used up; the first one is filled again on day 1"], "next": "full"})
        self.assertEqual(self.found["nobody"], {"take": None, "next": None})

    def test_the_forecast_names_the_moment_the_reset_or_that_there_is_none_yet(self):
        self.assertEqual(self.found["forecasts"], ["no forecast yet", "lasts until the reset", "full on day 1", "used up"])

    def test_a_value_of_an_ended_week_is_dropped_while_the_page_stands_open(self):
        self.assertEqual(self.found["current"], [["read", 40], ["reset", None], ["none", None]])
        self.assertEqual(self.found["moment"], {"day": 4, "time": "18:30"})

    def test_every_reason_the_host_writes_has_words_of_its_own(self):
        never, fine, foreign, *errors = self.found["troubles"]
        self.assertEqual(fine, "")
        self.assertEqual(len(errors), len(ERRORS))
        self.assertEqual(len({never, foreign, *errors}), len(ERRORS) + 2)
        self.assertNotIn("undefined", " ".join((never, foreign, *errors)))

    def test_negative_control_an_order_by_the_latest_reset_takes_another_account(self):
        turned = probed(mutated(self, MODULE, "row.next < first.next", "row.next > first.next"))
        self.assertEqual(turned["first"]["take"][0], "later")


if __name__ == "__main__":
    unittest.main()
