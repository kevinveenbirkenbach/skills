from __future__ import annotations

import datetime
import json
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from _account_use_case import HERE, answered, meter, use
from hub_case import HubCase
from kvb_orchestrator import accounts, accountuse
from test_hub_accounts import ACCOUNT

HOUR, DAY, WEEK = accountuse.HOUR, accountuse.DAY, accountuse.WEEK
LAST = datetime.datetime(2026, 12, 21, 12, 0).timestamp()
NEXT = LAST + WEEK
RESET = {"day": 1, "time": "12:00"}
KNOWN = {"readings": [], "models": [], "hand": None, "hours": [], "limit": None}


def reading(at: float, percent: float) -> tuple[float, float, float]:
    return (at, percent, NEXT)


class TestValue(unittest.TestCase):
    def value(self, **known) -> dict:
        return accountuse.value({**KNOWN, **known}, LAST)

    def test_the_newest_of_read_and_by_hand_counts_and_never_a_sum_of_both(self):
        read, hand = [reading(LAST + HOUR, 30)], {"share": 40, "at": LAST + 2 * HOUR}
        hours = [(LAST + 3 * HOUR, 500)]
        self.assertEqual(self.value(readings=read, hand=hand, hours=hours, limit=1000), {"kind": "hand", "share": 40, "at": LAST + 2 * HOUR})
        self.assertEqual(self.value(readings=[*read, reading(LAST + 3 * HOUR, 33)], hand=hand, hours=hours, limit=1000), {"kind": "read", "share": 33, "at": LAST + 3 * HOUR})

    def test_a_reading_of_the_same_moment_wins_over_the_value_by_hand(self):
        self.assertEqual(self.value(readings=[reading(LAST + 5, 30)], hand={"share": 40, "at": LAST + 5})["kind"], "read")

    def test_the_tokens_by_the_limit_are_an_estimate_only_while_nobody_read_or_set_a_value(self):
        hours = [(LAST - HOUR, 900), (LAST, 100), (LAST + HOUR, 150)]
        self.assertEqual(self.value(hours=hours, limit=1000), {"kind": "estimated", "share": 25, "at": LAST + HOUR})
        self.assertEqual(self.value(hours=hours), {"kind": "none", "share": None, "at": None})

    def test_after_the_reset_the_last_reading_is_no_value_of_this_week(self):
        self.assertEqual(self.value(readings=[reading(LAST - HOUR, 90)], limit=1000, hours=[(LAST, 5)]), {"kind": "reset", "share": None, "at": LAST - HOUR})
        self.assertEqual(self.value(readings=[reading(LAST - HOUR, 90)], hand={"share": 4, "at": LAST + 1})["kind"], "hand")
        self.assertEqual(self.value(hand={"share": 4, "at": LAST - 1})["kind"], "none")


class TestForecast(unittest.TestCase):
    def forecast(self, *readings: tuple[float, float]) -> dict | None:
        return accountuse.forecast([reading(at, percent) for at, percent in readings], LAST, NEXT)

    def test_two_readings_since_the_reset_name_the_moment_the_week_is_used_up(self):
        found = self.forecast((LAST + DAY, 20), (LAST + 2 * DAY, 60))
        self.assertEqual(found["full"], LAST + 3 * DAY)
        self.assertEqual(found["share"], 100)

    def test_the_meter_of_a_model_keeps_the_time_of_its_reading_after_a_newer_value_by_hand(self):
        known = {**KNOWN, "readings": [reading(LAST + HOUR, 76)], "models": [{"name": "Big model", "share": 40, "resets": NEXT}], "hand": {"share": 80, "at": LAST + 2 * HOUR}}
        found = accountuse.use_of(known, RESET, LAST + 3 * HOUR)
        self.assertEqual((found["at"], [model["at"] for model in found["models"]]), (LAST + 2 * HOUR, [LAST + HOUR]))

    def test_a_number_no_float_holds_is_no_number(self):
        self.assertEqual([accountuse.number(value) for value in (10**400, float("nan"), True, 7)], [False, False, False, True])

    def test_a_slow_account_lasts_until_its_reset(self):
        found = self.forecast((LAST + DAY, 10), (LAST + 2 * DAY, 20))
        self.assertIsNone(found["full"])
        self.assertAlmostEqual(found["share"], 70)

    def test_a_reading_from_before_the_reset_counts_for_nothing(self):
        self.assertIsNone(self.forecast((LAST - HOUR, 90), (LAST + HOUR, 1)))
        self.assertIsNone(self.forecast((LAST - 2 * HOUR, 80), (LAST - HOUR, 90)))
        found = self.forecast((LAST - HOUR, 90), (LAST + DAY, 10), (LAST + 2 * DAY, 20))
        self.assertAlmostEqual(found["share"], 70)

    def test_only_the_last_24_hours_set_the_rate_once_they_hold_an_hour_else_the_week_so_far(self):
        calm = self.forecast((LAST + DAY, 50), (LAST + 3 * DAY, 50), (LAST + 4 * DAY, 50))
        self.assertEqual((calm["full"], calm["share"]), (None, 50))
        close = self.forecast((LAST + 2 * DAY, 40), (LAST + 2 * DAY + HOUR / 4, 40))
        self.assertAlmostEqual(close["rate"], 40 / (2 * DAY + HOUR / 4))

    def test_a_share_that_fell_within_the_week_begins_the_rate_anew(self):
        found = self.forecast((LAST + DAY, 80), (LAST + DAY + 2 * HOUR, 10), (LAST + DAY + 4 * HOUR, 12))
        self.assertAlmostEqual(found["rate"], 2 / (2 * HOUR))

    def test_a_used_up_account_is_full_since_its_last_reading(self):
        self.assertEqual(self.forecast((LAST + DAY, 90), (LAST + 2 * DAY, 100))["full"], LAST + 2 * DAY)


    def test_a_forecast_whose_moment_has_passed_below_100_percent_is_none(self):
        known = {**KNOWN, "readings": [reading(LAST + DAY, 40), reading(LAST + 2 * DAY, 60)]}
        self.assertEqual(accountuse.use_of(known, RESET, LAST + 3 * DAY)["forecast"]["full"], LAST + 4 * DAY)
        self.assertIsNone(accountuse.use_of(known, RESET, LAST + 5 * DAY)["forecast"])
        full = {**KNOWN, "readings": [reading(LAST + DAY, 40), reading(LAST + 2 * DAY, 100)]}
        self.assertEqual(accountuse.use_of(full, RESET, LAST + 5 * DAY)["forecast"]["full"], LAST + 2 * DAY)


class TestServed(HubCase):
    def setUp(self):
        super().setUp()
        self.now = time.time()
        self.folder = self.kept / "resources"
        self.folder.mkdir(parents=True, exist_ok=True)
        self.account = self.add("one")
        self.key = accountuse.key_of(self.account["email"])

    def add(self, name: str, **fields) -> dict:
        email = ACCOUNT["email"].replace("one", name)
        return self.httpd.hub.accounts.ledger.add(accounts.valid_account({**ACCOUNT, "limit": None, **fields, "email": email}))

    def looked(self, **fields) -> None:
        state = {"version": 1, "checked": int(self.now), "account": self.key, "error": "", "until": 0, "accounts": {}, **fields}
        (self.folder / accountuse.ACCOUNT_USE).write_text(json.dumps(state), encoding="utf-8")

    def view(self) -> dict:
        status, _, body = self.get("/api/accounts")
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def test_the_read_value_its_reset_and_the_meter_of_one_model_reach_the_page(self):
        resets = int(self.now + 2 * DAY)
        models = [{"name": "Big model", "percent": 40, "resets": resets}, {"name": "Old model", "percent": 90, "resets": int(self.now) - 1}]
        self.looked(accounts={self.key: {"readings": [[int(self.now) - 60, 76, resets]], "models": models}})
        view = self.view()
        self.assertEqual(view["use"], {self.account["id"]: {
            "kind": "read", "share": 76, "at": int(self.now) - 60, "resets": resets, "forecast": None, "models": [{"name": "Big model", "share": 40, "resets": resets, "at": int(self.now) - 60}],
        }})
        self.assertEqual(view["reader"], {"account": self.account["id"], "checked": int(self.now), "error": "", "until": 0})
        self.assertEqual(view["accounts"], self.httpd.hub.accounts.ledger.listed())

    def test_one_run_on_the_host_puts_the_percent_and_the_reset_claude_prints_on_the_page(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        place = Path(folder.name) / "bin"
        place.mkdir()
        claude = shutil.copy(HERE / "_fake_claude_usage.py", place / "claude")
        ends = datetime.datetime.fromtimestamp(int(self.now) + 2 * DAY, datetime.timezone(datetime.timedelta(hours=1))).isoformat()
        (place / "answer.jsonl").write_text(answered({"limits": [meter(use.ALL, 76, ends)]}), encoding="utf-8")
        (place / "code.txt").write_text("0", encoding="utf-8")
        profile = Path(folder.name) / "profile.json"
        profile.write_text(json.dumps({"oauthAccount": {"emailAddress": self.account["email"]}}), encoding="utf-8")
        words = ("--claude", claude, "--profile", profile, "--out", self.folder / accountuse.ACCOUNT_USE)
        done = subprocess.run([sys.executable, "-I", use.__file__, *map(str, words)], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "account-use: read\n", ""))
        view = self.view()
        shown = view["use"][self.account["id"]]
        self.assertEqual((shown["kind"], shown["share"], shown["resets"], view["reader"]["account"]), ("read", 76, int(self.now) + 2 * DAY, self.account["id"]))

    def test_the_next_reading_replaces_the_value_by_hand(self):
        resets, models = int(self.now + 2 * DAY), []
        old = [[int(self.now) - 600, 30, resets]]
        self.looked(accounts={self.key: {"readings": old, "models": models}})
        self.assertEqual(self.post_json(f"/api/accounts/{self.account["id"]}/calibrate", {"share": 55}, self.guard(self.host))[0], 200)
        self.assertEqual((self.view()["use"][self.account["id"]]["kind"], self.view()["use"][self.account["id"]]["share"]), ("hand", 55))
        self.looked(accounts={self.key: {"readings": [*old, [int(self.now) + 60, 31, resets]], "models": models}})
        self.assertEqual((self.view()["use"][self.account["id"]]["kind"], self.view()["use"][self.account["id"]]["share"]), ("read", 31))

    def test_the_read_reset_wins_over_the_written_one_for_the_value_by_hand(self):
        resets = int(self.now + 60)
        soon = datetime.datetime.fromtimestamp(self.now - 3600)
        account = self.add("two", reset={"day": soon.isoweekday() % 7, "time": soon.strftime("%H:%M")})
        self.looked(accounts={accountuse.key_of(account["email"]): {"readings": [[int(self.now) - 3 * DAY, 20, resets]], "models": []}})
        self.httpd.hub.accounts.calibrations.put(account["id"], 50.0, self.now - DAY)
        self.assertEqual(self.view()["use"][account["id"]]["kind"], "hand")

    def test_an_account_not_signed_in_keeps_its_last_value_and_after_the_reset_none(self):
        other = self.add("two")
        gone = self.add("three")
        self.looked(accounts={
            accountuse.key_of(other["email"]): {"readings": [[int(self.now) - DAY, 12, int(self.now + DAY)]], "models": []},
            accountuse.key_of(gone["email"]): {"readings": [[int(self.now) - DAY, 99, int(self.now) - 3600]], "models": []},
        })
        use = self.view()["use"]
        self.assertEqual((use[other["id"]]["kind"], use[other["id"]]["share"], use[other["id"]]["at"]), ("read", 12, int(self.now) - DAY))
        self.assertEqual((use[gone["id"]]["kind"], use[gone["id"]]["share"]), ("reset", None))

    def test_the_reason_of_a_failed_look_reaches_the_page_and_a_foreign_word_does_not(self):
        for said, shown in (("refused", "refused"), ("<b>anything</b>", "")):
            with self.subTest(said=said):
                self.looked(error=said)
                self.assertEqual(self.view()["reader"]["error"], shown)

    def test_before_the_first_look_and_with_a_broken_file_no_value_is_claimed(self):
        self.assertEqual(self.view()["reader"], {"account": "", "checked": None, "error": "", "until": 0})
        for text in ("no json", "[]", '{"version": 2, "checked": 1}', json.dumps({"version": 1, "checked": 1, "accounts": {self.key: {"readings": [["x", 1, 2], [1, 101, 2], [1, 2]], "models": "x"}}})):
            with self.subTest(text=text):
                (self.folder / accountuse.ACCOUNT_USE).write_text(text, encoding="utf-8")
                self.assertEqual(self.view()["use"][self.account["id"]]["kind"], "none")


if __name__ == "__main__":
    unittest.main()
