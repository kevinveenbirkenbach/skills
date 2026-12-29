from __future__ import annotations

import tempfile
from pathlib import Path
from unittest import main, mock

from hub_case import HubCase
from hub_support import ASK
from kvb_orchestrator import asking
from test_hub_match import git
from test_hub_operator_tasks import permission_hook, staged_diff

COMMIT = {**ASK, "command": "git commit -m 'merge main'"}
FACTS = ("tool", "command", "cwd", "session", "agent")


class UndrawnCase(HubCase):
    def setUp(self):
        super().setUp()
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.repo = Path(work.name).resolve() / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        for name in ("a.txt", "b.txt"):
            (self.repo / name).write_text(f"{name}\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        self.ask = {**{name: COMMIT[name] for name in FACTS}, "cwd": str(self.repo)}

    def item(self, ask_id: str) -> dict:
        return next(item for item in self.snapshot()["inbox"] if item["id"] == ask_id)

    def card(self, ask_id: str) -> dict:
        return next(card for card in self.httpd.hub.match_cards()["cards"] if card["id"] == f"ask:{ask_id}")


class TestHook(UndrawnCase):
    def test_a_commit_of_more_files_than_a_preview_lists_says_that_it_is_too_large(self):
        with mock.patch.object(staged_diff, "FILE_CAP", 1):
            pinned, shown, why = permission_hook.commit_shown(self.ask, None)
        self.assertEqual((bool(pinned), shown, why), (True, {}, permission_hook.TOO_LARGE.format("2 paths changed, a preview lists at most 1")))

    def test_a_commit_that_cannot_be_read_names_the_error_and_is_not_called_large(self):
        with mock.patch.object(staged_diff, "pinned_commit", side_effect=staged_diff.DiffError("the index\nholds unmerged paths")):
            self.assertEqual(permission_hook.commit_shown(self.ask, None), (None, {}, permission_hook.UNBUILT.format("the index?holds unmerged paths")))

    def test_a_reason_longer_than_the_hub_takes_is_cut_so_the_commit_is_still_asked(self):
        with mock.patch.object(staged_diff, "pinned_commit", side_effect=staged_diff.DiffError("x" * 3000)):
            why = permission_hook.commit_shown(self.ask, None)[2]
        self.assertEqual(self.httpd.hub.asks.get(self.create_ask({**self.ask, "timeout": 60, "no_diff": why}))["no_diff"], why)

    def test_a_shown_commit_and_any_other_command_carry_no_reason(self):
        self.assertEqual(permission_hook.commit_shown(self.ask, None)[2], "")
        self.assertEqual(permission_hook.commit_shown({**self.ask, "command": "make deploy"}, None), (None, {}, ""))

    def test_a_diff_past_the_bytes_the_hub_takes_reaches_the_hub_as_too_large(self):
        shown = permission_hook.bound_shown(permission_hook.commit_shown(self.ask, None)[1], "ab" * 32, "")
        with mock.patch.object(permission_hook.hub_limits, "DIFF_BODY_LIMIT", 10):
            ask_id, digest = permission_hook.create(f"http://{self.host}", self.ask, 60, shown, {})
        self.assertEqual(digest, "")
        self.assertRegex(self.httpd.hub.asks.get(ask_id)["no_diff"], r"^too large to show here \(its \d+ bytes pass the hub's 10\)$")


class TestHub(UndrawnCase):
    def test_the_hub_keeps_the_reason_and_the_card_names_the_editor(self):
        ask_id = self.create_ask({**COMMIT, "no_diff": "too large to show here (751 paths changed)"})
        said = "Too large to show here (751 paths changed), please answer in the editor window"
        item, card = self.item(ask_id), self.card(ask_id)
        self.assertEqual((self.httpd.hub.asks.get(ask_id)["no_diff"], item["undrawn"], card["undrawn"]), ("too large to show here (751 paths changed)", said, said))
        self.assertEqual((item["green"], item["deniable"]), (False, True))

    def test_a_question_without_a_reason_says_nothing(self):
        ask_id = self.create_ask(ASK)
        self.assertEqual((self.item(ask_id)["undrawn"], self.card(ask_id)["undrawn"], self.item(ask_id)["green"]), ("", "", True))

    def test_a_reason_that_is_too_long_or_hides_a_character_is_refused(self):
        for why in ("x" * (asking.limits.NO_DIFF_LIMIT + 1), "too\u202elarge", 7):
            with self.subTest(why=why):
                self.assertEqual(self.post_json("/api/asks", {**COMMIT, "no_diff": why}, self.local())[0], 400)


if __name__ == "__main__":
    main()
