"""Exercise the laptop's side of a take-over: the message of the line, the list and the package."""

from __future__ import annotations

import json
import unittest

from cloud_order_case import OWNER
from cloud_support import CLOUD, OPERATOR, STRANGER, comment, opened, program, status
from test_cloud_messages import MessageCase
from test_cloud_packages import COMMIT, PackagesCase, good
from test_cloudstat import CloudstatCase

LINE = "Main 2.0"
TAKEN, SECOND, THIRD = "1" * 40, "2" * 40, "3" * 40
IDENT = "m-0123456789ab"
SINCE = "2026-12-23T01:00:00Z"


class TestCommand(MessageCase):
    def setUp(self):
        super().setUp()
        self.pulls[7] = {**self.pulls[7], "head": {"ref": "feature/walle-tv", "sha": THIRD}}
        self.shows = [{"status": "ahead", "total_commits": 2, "commits": [{"sha": SECOND}, {"sha": THIRD}]}]
        self.compared: list[str] = []

    def gh(self, argv: list[str], stdin: str | None) -> tuple[int, str, str]:
        if "/compare/" not in argv[-1]:
            return super().gh(argv, stdin)
        self.compared.append(argv[-1])
        found = self.shows.pop(0) if len(self.shows) > 1 else self.shows[0]
        return (0, json.dumps(found), "") if found else (1, "", "gh: Not Found (HTTP 404)")

    def takes(self, **changes: object) -> dict:
        return self.say(LINE, **{"kind": "takeover", "answers": TAKEN, "text": "I repair the tests.", **changes})

    def test_the_line_hears_every_commit_pushed_after_the_one_it_took(self):
        self.assertEqual(self.takes(), {"status": "sent", "reason": f"pushed after {TAKEN[:10]}, look at them: {SECOND[:10]}, {THIRD[:10]}"})
        self.assertEqual(self.sender.sent, [("o/r#7", "takeover", LINE, "I repair the tests.")])
        self.assertEqual(set(self.compared), {f"repos/o/r/compare/{TAKEN}...{THIRD}"})

    def test_a_push_while_the_message_was_on_its_way_is_named_too(self):
        nothing = {"status": "identical", "total_commits": 0, "commits": []}
        self.shows.insert(0, nothing)
        self.assertIn(SECOND[:10], self.takes()["reason"])
        self.shows = [nothing]
        self.assertEqual(self.takes(), {"status": "sent", "reason": f"nothing was pushed after {TAKEN[:10]}"})

    def test_more_than_ten_are_counted(self):
        self.shows = [{"status": "ahead", "total_commits": 12, "commits": [{"sha": f"{number:040x}"} for number in range(12)]}]
        self.assertTrue(self.takes()["reason"].endswith("and 2 more"))

    def test_a_commit_the_draft_does_not_hold_is_refused_before_a_word_goes_out(self):
        for found in ({"status": "diverged", "total_commits": 1, "commits": [{"sha": THIRD}]}, {"status": "behind", "total_commits": 0, "commits": []}, None):
            with self.subTest(found=found and found["status"]):
                self.shows = [found]
                self.assertEqual(self.takes()["status"], "refused")
        self.assertEqual(self.sender.tried, [])

    def test_a_draft_whose_agent_hears_nothing_but_a_stop_is_not_taken_over(self):
        self.pulls[7] = {"state": "open", "user": {"login": OWNER}, "head": {"ref": "cloud/walle-tv", "sha": THIRD}}
        found = self.takes()
        self.assertEqual((found["status"], self.sender.tried), ("refused", []))
        self.assertIn("nothing but a stop", found["reason"])
        self.assertEqual(self.say(LINE)["status"], "sent")

    def test_a_pull_request_github_names_no_author_of_is_not_taken_over(self):
        self.pulls[7] = {**self.pulls[7], "user": None}
        found = self.takes()
        self.assertEqual((found["status"], self.sender.tried), ("refused", []))
        self.assertIn("not one of a cloud agent", found["reason"])

    def test_a_silent_github_behind_the_message_is_said(self):
        self.shows.append(None)
        found = self.takes()
        self.assertEqual(found["status"], "sent")
        self.assertIn("GitHub did not say whether a commit came after it", found["reason"])

    def test_a_take_over_names_a_whole_commit_and_no_other_message_names_one(self):
        for changes in ({"answers": None}, {"answers": TAKEN[:10]}, {"answers": "main"}, {"kind": "say"}, {"kind": "answer"}):
            with self.subTest(changes=changes):
                self.assertIn("kind must be", self.takes(**changes)["error"])
        self.assertEqual(self.sender.tried, [])


class TestList(CloudstatCase):
    def message(self, author: dict, **changed: object) -> dict:
        return comment(author, program("message", {"id": IDENT, "kind": "takeover", "from": LINE, "answers": TAKEN, **changed}))

    def seen(self, *comments: dict, **fields: object) -> tuple[dict, str]:
        """Returns:
            The entry of the one agent and what the list says beside it.
        """
        done = self.ran(["--json"], {"?pulls": [opened(7, "feature/walle-tv", *comments, **{"headRefOid": SECOND, **fields})]}, 0)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)["lanes"][0], done.stderr

    def test_the_list_names_who_took_a_draft_and_the_commit_it_shows_since_before_the_agent_read_it(self):
        sent = self.message(OPERATOR)
        entry, said = self.seen(comment(CLOUD, status()), sent)
        self.assertEqual((entry["taken"], entry["head"]), ({"by": LINE, "commit": TAKEN, "since": sent["createdAt"]}, SECOND))
        self.assertIn(f"{LINE} took it over at {TAKEN[:10]}, now it shows {SECOND[:10]}: https://github.com/o/r/compare/{TAKEN}...{SECOND}", said)
        self.assertEqual(self.seen(comment(CLOUD, status()), sent, headRefOid=TAKEN)[1], "")

    def test_the_status_alone_tells_it_once_the_message_is_gone(self):
        taken = {"by": LINE, "commit": TAKEN, "since": SINCE}
        entry, said = self.seen(comment(CLOUD, status(taken=taken)))
        self.assertEqual((entry["taken"], "now it shows" in said), (taken, True))

    def test_the_same_words_of_another_account_take_nothing(self):
        for name, words in (("a stranger", self.message(STRANGER)), ("the agent", self.message(CLOUD)), ("no commit", self.message(OPERATOR, answers=None)), ("edited", {**self.message(OPERATOR), "updatedAt": "2026-12-23T02:00:00Z"})):
            with self.subTest(name):
                entry, said = self.seen(comment(CLOUD, status()), words)
                self.assertEqual((entry["taken"], said), (None, ""))
        shared = opened(7, "cloud/walle-tv", comment(OPERATOR, status()), self.message(OPERATOR), author=OPERATOR)
        self.assertIsNone(self.found(shared)["walle-tv"]["taken"])

    def test_a_take_over_of_another_form_breaks_the_status(self):
        for taken in ({"by": LINE, "commit": "main", "since": SINCE}, {"by": LINE, "commit": TAKEN, "since": "soon"}, "Main 2.0"):
            with self.subTest(taken=taken):
                self.assertIn("broken: taken", self.seen(comment(CLOUD, status(taken=taken)))[0]["reason"])


class TestPackage(PackagesCase):
    ODD = f"its last commit {COMMIT[:10]} is not the one the draft shows, {SECOND[:10]}"

    def test_a_package_with_another_commit_than_the_draft_is_refused_unloaded_until_they_agree(self):
        lane = self.lane("fix-a", good())
        self.assertEqual((self.turn({**lane, "head": SECOND}), self.loads(), self.held()), ({"fix-a": ("refused", self.ODD)}, 0, []))
        self.assertEqual(self.turn(lane)["fix-a"], ("checked", ""))

    def test_that_of_an_agent_whose_draft_was_taken_over_is_refused_and_lies_unpacked_for_the_line(self):
        (self.bin / "gh-says").write_text("gh: No commit found (HTTP 422)", encoding="utf-8")
        lane = {**self.lane("fix-a", good()), "head": SECOND, "taken": {"by": LINE, "commit": SECOND, "since": SINCE}}
        for _ in range(2):
            self.assertEqual(self.turn(lane)["fix-a"], ("refused", f"{self.ODD}; it lies unpacked for whoever took the draft over"))
        self.assertEqual(self.loads(), 1)
        self.assertIn("fix-a-20261223T042000Z/changes.patch", self.held())

    def test_nobody_judges_a_package_before_the_list_names_the_commit_of_the_draft(self):
        lane = self.lane("fix-a", good())
        self.assertEqual(self.turn({**lane, "head": ""})["fix-a"], ("on-its-way", ""))
        self.assertIn("which commit the draft shows", self.error())


if __name__ == "__main__":
    unittest.main()
