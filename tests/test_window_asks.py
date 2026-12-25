"""An ask only the dialog in Claude answers shows in the deck, and nothing in the hub grants it."""

from __future__ import annotations

import importlib
import itertools
import time
import unittest

from hub_support import HOOK, signing
from kvb_orchestrator.asking import IN_CLAUDE, TERMINAL
from test_hub_dialog_bound_cards import ClosingCase

window_asks = importlib.import_module("window_asks")
EDIT = {"tool_name": "Edit", "tool_input": {"file_path": "/repo/a.py", "old_string": "x", "new_string": "line\n\tnext\n" * 900}}
ONLY_IN_CLAUDE = {
    "a long edit": EDIT,
    "a git line": {"tool_input": {"command": "git push origin feature/a"}},
    "a commit built by hand": {"tool_input": {"command": "git commit-tree 1a2b3c -p HEAD -p origin/main -m 'Merge main'"}},
    "a query behind timeout": {"tool_input": {"command": "timeout 60 gh api graphql -f query='{viewer{login}}' --jq '.data'"}},
    "a line with a substitution": {"tool_input": {"command": "gh pr view $(cat number)"}},
    "a hidden character": {"tool_input": {"command": "make de\u200bploy"}},
    "a question the hub refuses": {"tool_name": "AskUserQuestion", "tool_input": {"questions": [{"question": "Which?", "options": [{"label": "A", "description": "x" * 1001}, {"label": "B", "description": "y"}], "multiSelect": False}]}},
}


class TestAsksOnlyClaudeAnswers(ClosingCase):
    def asked(self, extra: dict) -> list[dict]:
        """Returns:
            The records the hub holds once the hook ran for HOOK with extra.
        """
        before = {ask["id"] for ask in self.httpd.hub.asks.listed()}
        done = self.client({**HOOK, **extra}, "5")
        self.assertEqual((done.returncode, done.stdout), (0, ""), done.stderr)
        return [ask for ask in self.httpd.hub.asks.listed() if ask["id"] not in before]

    def test_each_shows_as_open_in_claude_and_leaves_once_the_call_ended(self):
        for (name, extra), event in itertools.product(ONLY_IN_CLAUDE.items(), ("PostToolUse", "PostToolUseFailure")):
            with self.subTest(name=name, event=event):
                started = time.monotonic()
                [ask] = self.asked(extra)
                self.assertLess(time.monotonic() - started, 5)
                card = self.card(f"ask:{ask['id']}")
                self.assertEqual((card["blocked_kind"], card["agent"]), (IN_CLAUDE, "Skills"))
                self.client({**HOOK, **extra, "hook_event_name": event}, "5")
                self.assertEqual(self.httpd.hub.asks.get(ask["id"])["status"], TERMINAL)

    def test_the_card_of_a_long_edit_names_its_file_and_how_much_is_missing(self):
        [ask] = self.asked(EDIT)
        self.assertRegex(ask["command"], r"^/repo/a\.py\n… and \d+ more characters, all in its window$")

    def test_a_refused_question_shows_what_is_asked_and_a_strange_folder_name_hides_no_ask(self):
        [ask] = self.asked({**ONLY_IN_CLAUDE["a question the hub refuses"], "cwd": "/repo/a\u00a0b"})
        self.assertEqual((ask["command"].split("\n")[0], ask["cwd"]), ("Which?", "/repo/a?b"))

    def test_an_allow_of_such_a_card_is_not_even_prepared_for_a_signature(self):
        self.pin()
        [ask] = self.asked(ONLY_IN_CLAUDE["a git line"])
        self.assertEqual(self.post_json("/api/sign", {"items": [self.entry("ask", ask["id"], "", "")]}, self.guard(self.host))[0], 409)
        self.assertEqual(self.httpd.hub.asks.get(ask["id"])["status"], "pending")

    def test_no_rule_answers_an_ask_whose_wait_is_over_as_it_arrives(self):
        self.signed_rule(self.pin(), {"kind": "ask", "tool": "Bash", "pattern": "make deploy*", "scope": "*", "expires": time.time() + 3600})
        ask = self.create_ask({"tool": "Bash", "command": "make deploy", "cwd": "/repo", "session": "s1", "agent": "", "timeout": 0, "call_key": signing.call_key("Bash", {}), "bound": True})
        self.assertEqual(self.httpd.hub.batches.batches, {})
        self.assertEqual(self.httpd.hub.asks.get(ask)["status"], "pending")


class TestExcerpt(unittest.TestCase):
    def test_a_short_text_stays_as_it_is_but_for_what_nobody_sees(self):
        self.assertEqual(window_asks.excerpt("make a\nmake b", 0), "make a\nmake b")
        self.assertEqual(window_asks.excerpt("a\tb\u202ec\r\nd", 0), "a b?c\nd")

    def test_a_long_text_is_cut_and_says_by_how_much(self):
        shown = window_asks.excerpt("x" * (window_asks.EXCERPT_LIMIT + 5), 2)
        self.assertEqual(shown.split("\n")[1], "… and 7 more characters, all in its window")

    def test_a_login_stays_in_the_window_and_all_else_is_shown(self):
        hidden = "w@rd"
        for before, after in (("git push https://me:", "@host/repo main"), ("git -c http.extraHeader='Authorization: Bearer ", "' push"), ("GH_TOKEN=", " git push"), ("DB_PASSWORD='two ", "' make"), ("curl -u me:", " https://host"), ("curl -u me:\"", "\" https://host"), ('{"command": "DB_PASSWORD=\\"', '\\" make"}'), ('{"command": "curl -u \\"me:', '\\" x"}'),
                              ("curl -H 'X-Api-Key: ", "' https://host"), ("curl -H \"Private-Token: ", "\" https://host"), ("mysql --password ", " db"), ("curl -H 'Authorization: Digest a=1, b=", "' x")):
            with self.subTest(before=before):
                shown = window_asks.excerpt(f"{before}{hidden}{after}", 0)
                self.assertNotIn(hidden, shown)
                self.assertEqual((shown.split()[0].partition("=")[0], shown.endswith(after.lstrip("\\'\""))), (before.split()[0].partition("=")[0], True))
        for line in ("curl https://host/a mail@host", "git commit-tree 1a2b3c -p HEAD -m 'keyboard fix'"):
            with self.subTest(line=line):
                self.assertEqual(window_asks.excerpt(line, 0), line)


if __name__ == "__main__":
    unittest.main()
