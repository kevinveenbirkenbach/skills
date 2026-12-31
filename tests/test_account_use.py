from __future__ import annotations

import contextlib
import importlib
import io
import itertools
import json
import os
import stat
import sys
import time
from pathlib import Path
from unittest import TestCase, main, mock

from _account_use_case import (
    DAY,
    ENDS,
    NOW,
    RESETS,
    WORD,
    UseCase,
    answered,
    answered_after,
    meter,
    stamp,
    use,
)

sessions = importlib.import_module("sessions")

WATCHED: list[set[str]] = []


def watch(event: str, args: tuple) -> None:
    if event == "open" and WATCHED:
        WATCHED[-1].add(str(args[0]))


sys.addaudithook(watch)


class TestReport(TestCase):
    def test_the_week_and_every_single_model_are_read_with_the_moment_of_their_reset(self):
        limits = [meter("session", 12), meter(use.ALL, 76), meter(use.ONE, 40, stamp(RESETS + DAY), "Big model")]
        self.assertEqual(use.meters(answered({"limits": limits})), {
            "percent": 76, "resets": int(RESETS), "models": [{"name": "Big model", "percent": 40, "resets": int(RESETS + DAY)}],
        })

    def test_a_reset_in_another_zone_is_the_same_moment(self):
        found = use.meters(answered({"limits": [meter(use.ALL, 1, "2026-12-29T13:00:00+01:00")]}))
        self.assertEqual(found["resets"], int(RESETS))

    def test_an_answer_of_another_form_is_no_reading(self):
        shapes = {
            "nothing": "", "no JSON": "Used: 76 %\n", "no report": answered(...), "no meters": answered({"limits": []}), "text": answered("76 %"),
            "no list": answered({"limits": {"weekly_all": 76}}), "twice": answered({"limits": [meter(use.ALL, 1), meter(use.ALL, 2)]}),
            "no number": answered({"limits": [meter(use.ALL, "76")]}), "above": answered({"limits": [meter(use.ALL, 101)]}), "below": answered({"limits": [meter(use.ALL, -1)]}),
            "yes": answered({"limits": [meter(use.ALL, True)]}), "no zone": answered({"limits": [meter(use.ALL, 1, "2026-12-29T13:00:00")]}),
            "no moment": answered({"limits": [meter(use.ALL, 1, "Tuesday")]}), "unnamed model": answered({"limits": [meter(use.ALL, 1), meter(use.ONE, 1)]}),
            "cut off": answered({"limits": [meter(use.ALL, 76)]}).rsplit("\n", 2)[0],
        }
        for name, text in shapes.items():
            with self.subTest(form=name), self.assertRaises(use.Unread) as caught:
                use.meters(text)
            self.assertEqual(str(caught.exception), "form", name)

    def test_a_meter_of_one_model_without_a_reset_is_left_out_and_the_week_still_counts(self):
        unused = {**meter(use.ONE, 0, name="Big model"), "resets_at": None}
        self.assertEqual(use.meters(answered({"limits": [meter(use.ALL, 76), unused]})), {"percent": 76, "resets": int(RESETS), "models": []})

    def test_a_week_without_an_end_has_a_word_of_its_own(self):
        with self.assertRaises(use.Unread) as caught:
            use.meters(answered({"limits": [{**meter(use.ALL, 0), "resets_at": None}]}))
        self.assertEqual(str(caught.exception), "unused")
        with self.assertRaises(use.Unread) as caught:
            use.meters(answered({"limits": [{**meter(use.ALL, 37), "resets_at": None}]}))
        self.assertEqual(str(caught.exception), "form")

    def test_figures_claude_itself_did_not_get_are_a_refusal(self):
        for limits in (None, {"limits": None}):
            with self.subTest(limits=limits), self.assertRaises(use.Unread) as caught:
                use.meters(answered(limits))
            self.assertEqual(str(caught.exception), "refused")

    def test_a_run_that_took_a_turn_or_a_token_is_named_and_not_read(self):
        for turns, tokens in ((1, 0), (0, 7)):
            with self.subTest(turns=turns, tokens=tokens), self.assertRaises(use.Unread) as caught:
                use.meters(answered_after({"limits": [meter(use.ALL, 76)]}, turns, tokens))
            self.assertEqual(str(caught.exception), "turn")


STATE = {**use.EMPTY, "account": "a", "checked": NOW}


class TestDue(TestCase):
    def test_the_same_account_is_asked_every_15_minutes(self):
        self.assertFalse(use.due(STATE, "a", NOW + 14 * use.MINUTE))
        self.assertTrue(use.due(STATE, "a", NOW + 15 * use.MINUTE))

    def test_another_account_is_asked_at_once_even_while_a_refusal_of_the_first_one_holds(self):
        self.assertTrue(use.due({**STATE, "until": NOW + use.WAIT}, "b", NOW + 1))

    def test_after_a_refusal_or_a_run_that_cost_a_turn_an_hour_passes(self):
        for word in ("refused", "turn"):
            with self.subTest(word=word):
                paused = use.failed(STATE, "a", word, NOW)
                self.assertFalse(use.due(paused, "a", NOW + 59 * use.MINUTE))
                self.assertTrue(use.due(paused, "a", NOW + 60 * use.MINUTE))

    def test_a_number_no_float_holds_is_no_number(self):
        self.assertEqual([use.finite(value) for value in (10**400, float("inf"), True, 7)], [False, False, False, True])

    def test_any_other_failure_is_tried_again_at_the_next_round(self):
        self.assertTrue(use.due(use.failed(STATE, "a", "silent", NOW), "a", NOW + 15 * use.MINUTE))

    def test_a_clock_set_back_does_not_stop_the_readings(self):
        self.assertTrue(use.due(STATE, "a", NOW - DAY))


class TestRun(UseCase):
    def run_at(self, now: float) -> str:
        return self.run_within(now, 20)

    def run_within(self, now: float, seconds: float) -> str:
        return self.run_by(lambda: now, seconds)

    def run_by(self, clock, seconds: float) -> str:
        words = ("--claude", self.claude, "--profile", self.profile, "--out", self.out)
        with contextlib.redirect_stdout(io.StringIO()) as shown, mock.patch.object(use, "SECONDS", seconds), mock.patch.object(use.time, "time", clock):
            self.assertEqual(use.main([str(word) for word in words]), 0)
        return shown.getvalue()

    def test_a_run_writes_percent_and_reset_of_the_signed_in_account(self):
        self.assertEqual(self.run_at(NOW), "account-use: read\n")
        key = use.key_of(self.address("first"))
        self.assertEqual(self.state(), {
            "version": 1, "checked": int(NOW), "account": key, "error": "", "until": 0,
            "accounts": {key: {"readings": [[int(NOW), 76, int(RESETS)]], "models": []}},
        })
        self.assertEqual(stat.S_IMODE(self.out.stat().st_mode), 0o600)

    def test_claude_is_asked_for_usage_alone_without_hooks_servers_or_a_stored_session(self):
        self.run_at(NOW)
        (call,) = self.calls()
        self.assertEqual(call[:2], ["-p", "/usage"])
        self.assertIn("--no-session-persistence", call)
        self.assertIn("--strict-mcp-config", call)
        self.assertEqual(json.loads(call[call.index("--settings") + 1]), {"disableAllHooks": True})

    def test_the_list_of_agents_is_the_same_before_and_after_a_run(self):
        folder = self.home / ".claude" / "sessions"
        folder.mkdir(parents=True)
        (folder / "7.json").write_text(json.dumps({"sessionId": "working"}), encoding="utf-8")
        self.run_at(NOW)
        self.assertEqual(sorted(sessions.read_sessions(folder, Path("/proc"))), ["working"])
        with mock.patch.object(use, "ARGUMENTS", ["-p", "/usage"]):
            self.run_at(NOW + DAY)
        self.assertEqual(len(sessions.read_sessions(folder, Path("/proc"))), 2, "negative control: a run that keeps its session is one more agent")

    def test_neither_state_nor_log_holds_the_address_or_the_text_of_the_answer(self):
        shown = self.run_at(NOW) + self.out.read_text(encoding="utf-8")
        for secret in (self.address("first"), WORD, ENDS):
            self.assertNotIn(secret, shown)

    def test_of_the_files_of_claude_only_the_name_of_the_account_is_opened(self):
        folder = self.home / ".claude"
        folder.mkdir()
        (folder / ".credentials.json").write_text("{}", encoding="utf-8")
        opened: set[str] = set()
        WATCHED.append(opened)
        self.addCleanup(WATCHED.clear)
        self.run_at(NOW)
        WATCHED.clear()
        self.assertEqual({name for name in opened if name.startswith(str(self.home)) and ".claude" in name}, {str(self.profile)})

    def test_a_failed_run_keeps_the_last_reading_and_names_why(self):
        self.run_at(NOW)
        before = self.state()["accounts"]
        failures = {
            "form": lambda: self.say(answered(...)), "refused": lambda: self.say(answered(None)), "failed": lambda: self.end_with(answered({"limits": [meter(use.ALL, 1)]}), 1),
            "missing": self.claude.unlink, "signed-out": lambda: self.profile.write_text("{}", encoding="utf-8"),
        }
        for step, (word, spoil) in enumerate(failures.items(), start=1):
            with self.subTest(word=word):
                spoil()
                later = NOW + step * 2 * use.WAIT
                self.assertEqual(self.run_at(later), f"account-use: {word}\n")
                self.assertEqual((self.state()["error"], self.state()["checked"], self.state()["accounts"]), (word, int(later), before))

    def test_a_claude_that_never_ends_is_stopped_and_leaves_the_last_reading(self):
        self.run_at(NOW)
        before = self.state()["accounts"]
        (self.bin / "sleep.txt").touch()
        self.assertEqual(self.run_within(NOW + use.INTERVAL, 3), "account-use: silent\n")
        self.assertEqual(self.state()["accounts"], before)
        with self.assertRaises(ProcessLookupError):
            os.kill(int((self.bin / "pid.txt").read_text(encoding="utf-8")), 0)

    def test_an_account_changed_during_the_run_gets_no_reading_of_the_other_one(self):
        with mock.patch.object(use, "signed_in", side_effect=["a", "b"]):
            self.assertEqual(self.run_at(NOW), "account-use: changed\n")
        self.assertEqual(self.state()["accounts"], {})

    def test_a_look_that_failed_counts_from_its_start_so_a_later_session_start_wins(self):
        with mock.patch.object(use, "signed_in", side_effect=["a", "b"]):
            self.assertEqual(self.run_by(itertools.count(int(NOW), 40).__next__, 20), "account-use: changed\n")
        self.assertEqual(self.state()["checked"], int(NOW))

    def test_an_account_no_longer_signed_in_keeps_its_last_reading(self):
        self.run_at(NOW)
        first, second = self.state()["account"], self.sign_in("second")
        self.say(answered({"limits": [meter(use.ALL, 3)]}))
        self.run_at(NOW + use.MINUTE)
        accounts = self.state()["accounts"]
        self.assertEqual({key: entry["readings"][-1][1] for key, entry in accounts.items()}, {first: 76, second: 3})

    def test_readings_older_than_a_week_go_and_nothing_is_asked_between_two_rounds(self):
        self.run_at(NOW)
        self.run_at(NOW + use.MINUTE)
        self.assertEqual(len(self.calls()), 1)
        self.run_at(NOW + use.INTERVAL)
        self.run_at(NOW + use.INTERVAL + use.WEEK)
        ((entry),) = self.state()["accounts"].values()
        self.assertEqual([reading[0] for reading in entry["readings"]], [int(NOW + use.INTERVAL + use.WEEK)])

    def test_a_state_of_another_form_is_begun_anew(self):
        for text in ("no json", "[]", '{"version": 2}', json.dumps({**use.EMPTY, "accounts": []}), json.dumps({**use.EMPTY, "accounts": {"a": {"readings": [[1, "x", 2]]}}})):
            with self.subTest(text=text):
                self.out.write_text(text, encoding="utf-8")
                self.run_at(time.time())
                self.assertEqual(len(self.state()["accounts"]), 1)


if __name__ == "__main__":
    main()
