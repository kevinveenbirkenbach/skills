from __future__ import annotations

import contextlib
import io
import threading
import unittest

from _live_checks_kit import Github
from hub_case import HubCase
from hub_support import runner
from kvb_orchestrator import livechecks

reader = runner.livechecks
PULL = "octo-org/tools#7"
ROW = "gh pr merge 7 --repo octo-org/tools"
MERGE = "python3 /opt/merge_round.py merge https://github.com/octo-org/tools/pull/{} --head abc"


def option(number: int) -> dict:
    return {"label": f"tools #{number}", "description": "It goes in.", "row": {"slug": f"merge-{number}", "command": MERGE.format(number), "dir": "/", "reason": "merge"}}


class TestMergedPulls(unittest.TestCase):
    def test_the_pull_requests_a_command_or_an_option_of_the_card_merges_are_named(self):
        for card, wanted in (
            ({"command": ROW}, [PULL]), ({"command": "gh pr merge 7", "directory": "/home/x/github.com/octo-org/tools"}, [PULL]), ({"command": MERGE.format(7)}, [PULL]),
            ({"command": f"cd /x && {ROW} && gh pr view 9 --repo octo-org/tools"}, [PULL]), ({"options": [option(7), option(8), {"label": "None"}]}, [PULL, "octo-org/tools#8"]),
            ({"command": "gh pr comment 7 --repo octo-org/tools"}, []), ({"command": "git merge main", "reason": f"after {PULL}"}, []), ({"command": None, "options": ["Yes", "No"]}, []), ({}, []),
            ({"options": [option(number) for number in range(1, 20)]}, [f"octo-org/tools#{number}" for number in range(1, livechecks.PULLS_LIMIT + 1)]),
        ):
            with self.subTest(card=str(card)[:90]):
                self.assertEqual(livechecks.merged_pulls(card), wanted)


class TestStore(unittest.TestCase):
    def setUp(self):
        self.store = livechecks.LiveChecks()

    def record(self, now: float, **row: object) -> None:
        self.store.record([livechecks.reading({"pull": PULL, **row})], now)

    def test_a_question_is_due_until_it_is_tried_and_again_with_the_next_opening(self):
        self.store.want([PULL], 100)
        self.assertEqual((self.store.due(101), self.store.due(100 + livechecks.WANT_SECONDS)), ([PULL], []))
        self.record(102, green=3, running=1, red=0)
        self.assertEqual(self.store.due(103), [])
        self.store.want([PULL], 110)
        self.assertEqual(self.store.due(111), [PULL])

    def test_an_answer_that_fails_keeps_the_numbers_and_their_time(self):
        self.store.want([PULL], 100)
        self.record(101, error="gh: HTTP 502")
        self.assertEqual(self.store.shown(), {PULL: {"error": "gh: HTTP 502", "tried": 101}})
        self.record(102, green=3, running=1, red=0)
        self.record(200, error="gh: HTTP 502")
        self.assertEqual(self.store.shown(), {PULL: {"t": 102, "green": 3, "skipped": 0, "running": 1, "red": 0, "error": "gh: HTTP 502", "tried": 200}})

    def test_what_nobody_asked_for_and_what_is_no_reading_is_not_kept(self):
        self.assertEqual(self.store.record([livechecks.reading({"pull": PULL, "green": 1, "running": 0, "red": 0})], 1), 0)
        for raw in (None, {}, {"pull": 7}, {"pull": PULL}, {"pull": PULL, "green": True, "running": 0, "red": 0}, {"pull": PULL, "green": -1, "running": 0, "red": 0}, {"pull": PULL, "error": ""}):
            with self.subTest(raw=raw):
                self.assertIsNone(livechecks.reading(raw))


class TestLiveChecks(HubCase):
    def setUp(self):
        super().setUp()
        self.write_council({"rasci.json": {"operator/ship": {"title": ROW, "workdir": str(self.council), "description": "ship", "check": "manual", "status": "queued", "roles": {"Skills": "A", "Operator": "R"}}}})
        self.github = Github(3, 1, 0)
        self.said = io.StringIO()

    def want(self, pulls: object) -> int:
        return self.post_json("/api/checks/want", {"pulls": pulls}, self.guard(self.host))[0]

    def read(self, gh: object) -> dict:
        one = reader.Reader()
        with contextlib.redirect_stderr(self.said):
            one.step(runner.hub_api.base_url(self.port), gh, runner.runnercall.Steps())
            one.join()
        return self.httpd.hub.live_checks()["checks"].get(PULL, {})

    def test_each_opening_brings_the_numbers_github_has_now(self):
        [card] = [card for card in self.httpd.hub.match_served(False)["cards"] if card.get("ref") == "operator/ship"]
        self.assertEqual(card["merges"], [PULL])
        self.assertEqual(self.want([PULL]), 200)
        first = self.read(self.github)
        self.assertEqual([first[word] for word in ("green", "running", "red", "error")], [3, 1, 0, ""])
        self.github.counts = (3, 0, 1)
        self.assertEqual(self.read(self.github), first)
        self.assertEqual(self.want([PULL]), 200)
        second = self.read(self.github)
        self.assertEqual([second[word] for word in ("green", "running", "red")], [3, 0, 1])
        self.assertGreater(second["t"], first["t"])
        self.assertEqual(self.github.asked, [PULL, PULL])

    def test_a_check_that_did_not_run_is_no_passed_one(self):
        self.github.counts, self.github.skipped = (0, 0, 0), ("skipped", "neutral")
        self.want([PULL])
        found = self.read(self.github)
        self.assertEqual([found[word] for word in ("green", "skipped", "running", "red")], [0, 2, 0, 0])

    def test_without_an_answer_of_github_the_old_numbers_stay_with_the_reason(self):
        self.want([PULL])
        first = self.read(self.github)
        for failure, gh, wanted in (("gh: HTTP 502\nmore", self.github, "gh: HTTP 502"), ("", None, reader.NO_GH), ("", lambda _argv, _stdin: (0, "<html>", ""), "gh printed no JSON"), ("", lambda _argv, _stdin: (124, "", ""), "gh exited 124")):
            with self.subTest(wanted=wanted):
                self.github.failure = failure
                self.want([PULL])
                late = self.read(gh)
                self.assertEqual((late["error"], late["t"], late["green"]), (wanted, first["t"], 3))
                self.assertGreater(late["tried"], first["tried"])

    def test_only_what_an_open_card_merges_is_read(self):
        for pulls in (["octo-org/tools#8"], [PULL, "octo-org/tools#8"], [], "x", [7], [PULL] * 13):
            with self.subTest(pulls=pulls):
                self.assertEqual(self.want(pulls), 400)
        self.assertEqual((self.read(self.github), self.github.asked), ({}, []))
        self.assertEqual(self.call("GET", "/api/checks/wanted", None, {"Host": self.host})[0], 403)

    def test_a_github_that_does_not_answer_holds_up_no_step_of_the_runner(self):
        gate, one, steps = threading.Event(), reader.Reader(), runner.runnercall.Steps()

        def held(argv: list[str], stdin: str | None) -> tuple[int, str, str]:
            gate.wait(20)
            return self.github(argv, stdin)

        self.want([PULL])
        base = runner.hub_api.base_url(self.port)
        one.step(base, held, steps)
        one.step(base, held, steps)
        self.assertTrue(one.thread.is_alive())
        gate.set()
        one.join()
        self.assertEqual(self.github.asked, [PULL])


if __name__ == "__main__":
    unittest.main()
