"""Exercise a draft that a line on the laptop takes over between two pushes of its cloud agent."""

from __future__ import annotations

import json
import os
import subprocess
import unittest

from test_cloud_agent import (
    CLOUD,
    EDITED,
    FIRST,
    OPERATOR,
    SECOND,
    STRANGER,
    THIRD,
    CloudAgentCase,
)

LINE = "Main 2.0"
BRANCH = "refs/heads/feature/walle-tv"
OPEN = ("open", "--topic", "walle-tv", "--branch", "feature/walle-tv", "--title", "feat: tv", "--base", "main")
OTHER = ("open", "--topic", "walle-radio", "--branch", "feature/walle-radio", "--title", "feat: radio", "--base", "main")


class TakeoverCase(CloudAgentCase):
    def setUp(self) -> None:
        super().setUp()
        self.opens()

    def commit(self, message: str) -> str:
        self.git(self.work, "commit", "--quiet", "--allow-empty", "--message", message)
        return self.git(self.work, "rev-parse", "HEAD")

    def pushed(self) -> tuple[int, str]:
        """Returns:
            The exit code of a plain `git push` of the agent and what it said.
        """
        done = subprocess.run(["git", "push", "origin", f"HEAD:{BRANCH}"], cwd=self.work, env={**os.environ, **self.env()}, capture_output=True, text=True, check=False, timeout=60)
        return done.returncode, done.stdout + done.stderr

    def shown(self) -> str:
        """Returns:
            The last commit the draft shows.
        """
        return self.git(self.work, "ls-remote", "origin", BRANCH).split()[0]

    def takes(self, commit: str, ident: str, **changed: object) -> int:
        """Args:
            commit: the last one the line took.
            changed: as comment() takes them.
        """
        head = json.dumps({"v": 1, "id": ident, "kind": "takeover", "from": LINE, "answers": commit})
        return self.comment(f"<!-- cloud-agent:message\n{head}\n-->\nI repair the tests.", **changed)


class TakenTest(TakeoverCase):
    def test_a_take_over_between_two_pushes_keeps_the_second_back_and_the_package_names_the_last_commit(self) -> None:
        first = self.commit("first")
        self.assertEqual((self.pushed()[0], self.shown()), (0, first))
        self.takes(first, FIRST)
        last = self.commit("second")
        code, said = self.pushed()
        self.assertNotEqual(code, 0)
        self.assertIn(f"{LINE} took this draft over from commit {first} on, since 2099-01-01T00:00:00Z: push nothing more", said)
        self.assertIn("nothing was pushed", said)
        self.assertIn("Your package is in: end here", self.said(4, "handover", str(self.package())))
        status = self.status()
        self.assertEqual((self.shown(), status["handover"]["commit"], status["state"]), (first, last, "handed-over"))
        self.assertEqual((status["taken"], status["answered"]), ({"by": LINE, "commit": first, "since": "2099-01-01T00:00:00Z"}, [FIRST]))

    def test_the_status_says_it_in_one_line_for_people(self) -> None:
        commit = self.commit("first")
        self.takes(commit, FIRST)
        self.said(4, "read")
        body = self.forge()["comments"][0]["body"]
        self.assertIn(f"| Taken over | by {LINE}, from commit {commit[:10]} on, since 2099-01-01 00:00 UTC |", body)

    def test_the_same_words_of_another_account_or_an_edited_comment_change_nothing(self) -> None:
        for number, changed in enumerate((STRANGER, {"user": {"login": "cloud-user", "id": CLOUD}}, {"user": {"login": "x", "id": CLOUD}, "updated_at": "2099-01-01T00:00:01Z"}, EDITED), 1):
            with self.subTest(changed=changed):
                commit = self.commit("next")
                self.takes(commit, f"m-00000000001{number}", **changed)
                self.assertEqual((self.pushed()[0], self.shown(), self.status()["taken"]), (0, commit, None))
        self.takes("main", SECOND, user={"login": "x", "id": OPERATOR})
        self.said(0, "read")
        self.takes(commit, THIRD, user={"login": "x", "id": OPERATOR})
        self.commit("last")
        self.assertNotEqual((self.pushed()[0], self.shown()), (0, commit))

    def test_a_silent_github_keeps_the_push_back_and_says_that_nobody_knows(self) -> None:
        before, commit = self.shown(), self.commit("first")
        self.change(down=True)
        code, said = self.pushed()
        self.assertNotEqual(code, 0)
        self.assertIn("nobody knows whether this draft is still yours", said)
        self.said(1, "handover", str(self.package()))
        self.assertEqual((self.shown(), list(self.uploads.iterdir())), (before, []))
        self.change(down=False)
        self.assertEqual((self.pushed()[0], self.shown()), (0, commit))

    def test_only_what_leads_to_the_end_still_works(self) -> None:
        self.takes(self.commit("first"), FIRST)
        for word in (("step", "1", "2", "goes on"), ("finish",), ("skill", "kvb-code-review", "clean"), ("ask", "--way", "w", "why?")):
            with self.subTest(word=word[0]):
                self.assertIn("cloud-agent handover FOLDER", self.said(4, *word))
        self.assertEqual([self.status()[key] for key in ("step", "skills", "questions")], [{"done": 0, "all": 1, "text": "reads the task"}, [], []])
        self.said(4, "answer", FIRST, "nothing is left on this machine")
        self.assertEqual(self.status()["answered"], [FIRST])
        self.said(4, "wait", "--minutes", "9")

    def test_without_a_place_for_packages_the_agent_names_its_last_commit_instead_of_pushing(self) -> None:
        self.takes(self.shown(), FIRST)
        self.settings(upload="")
        last = self.commit("second")
        self.assertIn(f"push nothing, your last commit is {last}", self.said(2, "handover", str(self.package())))

    def test_a_stop_keeps_a_push_back_too_until_a_go_comes(self) -> None:
        commit = self.commit("first")
        self.message("stop", "Stop now", FIRST)
        self.assertNotEqual(self.pushed()[0], 0)
        self.assertNotEqual(self.shown(), commit)
        self.message("go", "Go on", SECOND)
        self.assertEqual((self.pushed()[0], self.shown()), (0, commit))


class NextTest(TakeoverCase):
    def test_a_next_agent_finds_the_draft_taken_over_also_when_only_the_status_still_says_so(self) -> None:
        before = self.shown()
        self.takes(before, FIRST)
        self.said(4, "read")
        self.commit("late")
        for forget in (lambda: None, lambda: self.change(comments=self.forge()["comments"][:1])):
            forget()
            self.notes_file.unlink()
            self.said(4, *OPEN)
            self.assertEqual((self.shown(), self.status()["taken"]["by"]), (before, LINE))

    def test_a_status_of_another_form_takes_no_draft_over(self) -> None:
        (row,) = self.forge()["comments"]
        self.change(comments=[{**row, "body": row["body"].replace('"taken": null', '"taken": {"by": 5}')}])
        self.notes_file.unlink()
        self.opens()
        self.assertIsNone(self.status()["taken"])

    def test_the_branch_stays_taken_after_its_draft_was_closed_and_another_topic_is_free(self) -> None:
        self.takes(self.shown(), FIRST)
        self.said(4, "read")
        self.change(pulls=[{**pull, "state": "closed"} for pull in self.forge()["pulls"]])
        self.said(4, *OPEN)
        self.assertEqual(len(self.forge()["pulls"]), 1)
        self.change(comments=[])
        self.said(0, *OTHER)
        self.assertEqual((len(self.forge()["pulls"]), self.status()["taken"]), (2, None))
        self.commit("radio")
        self.git(self.work, "push", "--quiet", "origin", "HEAD:refs/heads/feature/walle-radio")


class HookTest(TakeoverCase):
    def test_a_hook_of_the_repository_stays_and_the_agent_hears_that_it_has_to_ask_itself(self) -> None:
        hook = self.work / ".git" / "hooks" / "pre-push"
        self.assertTrue(hook.is_symlink())
        hook.unlink()
        hook.touch()
        self.assertIn("call `cloud-agent read` before each one", self.opens())
        self.assertFalse(hook.is_symlink())

    def test_a_folder_of_hooks_in_the_work_tree_gets_no_file(self) -> None:
        self.git(self.work, "config", "core.hooksPath", ".githooks")
        self.assertIn("call `cloud-agent read` before each one", self.opens())
        self.assertEqual(self.git(self.work, "status", "--porcelain"), "")


if __name__ == "__main__":
    unittest.main()
