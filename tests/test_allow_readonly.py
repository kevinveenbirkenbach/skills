from __future__ import annotations

import copy
import json
import re
import time
import unittest
from unittest import mock

from hub_case import HubCase
from hub_support import ASK, signing
from kvb_orchestrator import assisting, batches, readonly
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.signed import suggester

SEARCH = "gh api -X GET search/code -f q=foo+repo:x/y"
PULLS = "gh api -X GET repos/x/y/pulls"
WRITES = (
    "gh api -X POST repos/x/y/issues -f title=t",
    "gh api --method PATCH repos/x/y -f name=z",
    "gh api -X DELETE repos/x/y/git/refs/heads/z",
    "gh api -X PUT repos/x/y/pulls/1/merge",
    "gh api -X GET repos/x/y -X POST",
    "gh api -X GET repos/x/y --method=PATCH",
    "gh api -XPOST repos/x/y/issues",
    "gh api --method=POST repos/x/y/issues",
    "gh api -X GET repos/x/y --input body.json",
    "gh api -X GET repos/x/y -F body=@payload.json",
    "gh api -X GET repos/x/y -{X..X} POST",
    "gh api -X GET repos/x/y '-X' POST",
    "gh pr merge 12 --squash",
    "gh issue close 7",
    "git push origin main",
    "git diff --output=patch.diff",
    "git log -p --ext-diff",
    "git commit -m x",
    "cat a > b",
    "ls; rm -rf x",
    'gh api -X POST repos/x/y/issues -f "title=t"',
    'gh api repos/x/y --method PATCH --jq ".name"',
    'gh api repos/x/y/issues -f "title=t" --jq ".number"',
    'gh pr merge 12 --subject "x"',
    'gh pr comment 12 --body "x"',
    'gh pr view 12 --json title --jq "$(id)"',
    'gh pr view 12 --json title --jq "`id`"',
    'gh pr view 12 --json title --jq ".title" > title.txt',
    'gh pr view 12 --json title --jq ".title" | tee title.txt',
    'gh pr view 12 --json title --jq ".title" | sh',
    'gh pr view 12 --json title --jq ".title" && gh pr merge 12',
)
VIEW = r'''gh pr view 39 --repo x/y --json author,comments,reviews --jq "{author: .author.login, comments: [.comments[] | {login: .author.login, \"text\": .body}], reviews: [.reviews[] | {state, body}]}"'''
FORM = f"{readonly.PREFIX}gh-api-get"


def entry(name: str) -> dict:
    return copy.deepcopy(next(item for item in readonly.DEFAULTS if item["id"] == name))


def ids(command: str) -> list[str]:
    return [item["id"] for item in readonly.matching(readonly.DEFAULTS, "Bash", command)]


class TestCatalogue(unittest.TestCase):
    def test_every_default_entry_passes_the_safe_subset_its_allows_and_its_refusals(self):
        self.assertEqual(readonly.readonly_setting(copy.deepcopy(readonly.DEFAULTS)), readonly.DEFAULTS)
        for item in readonly.DEFAULTS:
            with self.subTest(entry=item["id"]):
                self.assertIsNone(signing.regex_problem(item["pattern"]))
                self.assertTrue(item["refusals"])

    def test_a_get_api_call_fits_the_get_form_whose_rule_allows_other_paths_and_refuses_every_write_method(self):
        self.assertEqual((ids(SEARCH), ids(PULLS)), (["gh-api-get"], ["gh-api-get"]))
        rule = {"pattern": entry("gh-api-get")["pattern"], signing.SYNTAX: signing.REGEX}
        self.assertTrue(signing.command_allowed(rule, PULLS))
        for command in WRITES[:12]:
            with self.subTest(command=command):
                self.assertFalse(signing.command_allowed(rule, command))

    def test_the_read_forms_of_gh_git_ls_and_cat_fit_their_entries(self):
        self.assertEqual(ids("gh pr view 12 --comments"), ["gh-view-list"])
        self.assertEqual(ids("git log --stat -5 main"), ["git-read"])
        self.assertEqual(ids("git diff -p orchestrator/x.py"), ["git-read-short"])
        self.assertEqual(ids("git status"), ["git-read", "git-read-short"])
        self.assertEqual((ids("ls -la docs"), ids("cat README.md")), (["ls"], ["cat"]))

    def test_a_pull_request_view_reads_whichever_quotes_hold_its_filter_of_braces_and_lists(self):
        self.assertEqual((ids(VIEW), ids(VIEW.replace('\\"', "@").replace('"', "'").replace("@", '"'))), (["gh-view-list"], ["gh-view-list"]))

    def test_negative_control_a_write_form_never_matches_read_only(self):
        for command in WRITES:
            with self.subTest(command=command):
                self.assertEqual(ids(command), [])

    def test_a_chained_command_or_another_tool_fits_no_form(self):
        self.assertEqual(ids(f"{PULLS} && gh api -X POST repos/x/y/issues"), [])
        self.assertEqual(readonly.matching(readonly.DEFAULTS, "Read", PULLS), [])

    def test_negative_control_an_entry_whose_pattern_lets_a_refusal_through_is_refused_at_save(self):
        loose = entry("gh-api-get")
        loose["pattern"] = loose["pattern"].replace("(?:-X GET|-XGET|--method GET|--method=GET)", "(?:-X [A-Z]+|--method [A-Z]+)", 1)
        self.assertNotEqual(loose["pattern"], entry("gh-api-get")["pattern"])
        with self.assertRaisesRegex(ToolError, "allows its refusal gh api -X POST"):
            readonly.readonly_setting([loose])

    def test_an_entry_outside_the_safe_subset_missing_an_allow_or_named_twice_is_refused(self):
        lookaround = {**entry("cat"), "pattern": "^cat(?! /)(?: [^ ]+)+$"}
        narrow = {**entry("cat"), "allows": ["cat docs/x.md"]}
        for raw, words in (([lookaround], "lookaround"), ([narrow], "does not allow cat docs/x.md"), ([entry("cat"), entry("cat")], "distinct"),
                           ([{**entry("cat"), "id": "Cat!"}], "lower-case"), ([{**entry("cat"), "refusals": []}], "1 to 12")):
            with self.subTest(words=words), self.assertRaisesRegex(ToolError, words):
                readonly.readonly_setting(raw)

    def test_a_read_only_pick_must_name_a_form_the_command_fits(self):
        offered = readonly.matching(readonly.DEFAULTS, "Bash", PULLS)
        self.assertEqual(readonly.chosen(FORM, offered)["id"], "gh-api-get")
        self.assertIsNone(readonly.chosen(["literal"], offered))
        with self.assertRaisesRegex(ToolError, "no read-only form"):
            readonly.chosen(f"{readonly.PREFIX}cat", offered)
        self.assertEqual(readonly.shown(offered[0])["refuses"][:2], ["another method", "a second method after GET"])
        self.assertNotIn("pattern", readonly.shown(offered[0]))


class TestAssistantForms(unittest.TestCase):
    def setUp(self):
        self.words = suggester.word_rows(PULLS)
        self.offered = [readonly.shown(item) for item in readonly.matching(readonly.DEFAULTS, "Bash", PULLS)]

    def test_the_assistant_may_pick_an_offered_read_only_form(self):
        found = assisting.reply_of(json.dumps({"picks": FORM, "reason": "Allows every GET call."}), self.words, self.offered)
        self.assertEqual(found, {"picks": FORM, "reason": "Allows every GET call.", "tokens": None, "problem": ""})

    def test_a_pattern_of_its_own_or_a_form_not_offered_is_refused_with_a_message(self):
        for answer, words in (({"picks": f"{readonly.PREFIX}cat", "reason": "x"}, "no safe form"), ({"picks": "^gh api .*$", "reason": "x"}, "no safe form"),
                              ({"picks": ["literal"] * len(self.words), "pattern": "^gh .*$", "reason": "x"}, "pattern of its own"),
                              ({"picks": FORM, "regex": "^gh .*$", "reason": "x"}, "pattern of its own")):
            with self.subTest(answer=answer):
                found = assisting.reply_of(json.dumps(answer), self.words, self.offered)
                self.assertIsNone(found["picks"])
                self.assertIn(words, found["problem"])

    def test_the_prompt_names_the_offered_forms_in_plain_words(self):
        prompt = assisting.assist_prompt(self.words, ["literal"] * len(self.words), {"tool": "Bash", "cwd": "/repo", "recent": [], "rules": 0, "readonly": self.offered}, "", [])
        self.assertEqual(json.loads(prompt.splitlines()[1])["readonly"], [{"id": "gh-api-get", "allows": "gh api -X GET ‹any API path› ‹read options›"}])
        self.assertLess(len(assisting.INSTRUCTION.split()), 120)


class TestSuggestReadonly(HubCase):
    def setUp(self):
        super().setUp()
        self.claim("s1", "Skills")
        self.snapshot()

    def post(self, path: str, payload: object) -> tuple[int, bytes]:
        status, _, body = self.post_json(path, payload, self.guard(self.host))
        return status, body

    def suggest(self, asked: str, picks: object) -> tuple[int, dict]:
        status, body = self.post("/api/rules/suggest", {"ask": asked, "picks": picks, "tool": None, "scope": None, "agents": None})
        return status, json.loads(body) if status == 200 else {"error": body}

    def test_the_read_only_class_counts_the_get_calls_and_its_regex_refuses_every_write_method(self):
        asked = self.create_ask({**ASK, "command": SEARCH})
        for command in (PULLS, *WRITES[:4]):
            self.create_ask({**ASK, "command": command})
        status, first = self.suggest(asked, None)
        self.assertEqual(status, 200, first)
        self.assertEqual(([form["id"] for form in first["readonly"]], first["form"]), (["gh-api-get"], None))
        status, found = self.suggest(asked, FORM)
        self.assertEqual(status, 200, found)
        self.assertEqual((found["pattern"], found["form"]["id"], found["problem"]), (entry("gh-api-get")["pattern"], "gh-api-get", ""))
        self.assertEqual((found["matched"], found["of"]), (2, 6))
        self.assertEqual(sorted(item["command"] for item in found["new"]), sorted([SEARCH, PULLS]))
        self.assertEqual(len(found["refused"]), 2)
        self.assertTrue(set(found["refused"]) <= set(WRITES[:4]))
        self.assertFalse(any(re.fullmatch(found["pattern"], command) for command in WRITES))
        self.assertEqual(self.suggest(asked, f"{readonly.PREFIX}git-read")[0], 400)

    def test_a_signed_read_only_rule_lets_a_get_call_run_and_keeps_a_write_call_waiting(self):
        asked = self.create_ask({**ASK, "command": SEARCH})
        _, found = self.suggest(asked, FORM)
        self.signed_rule(self.pin(), {"kind": "ask", "tool": "Bash", "pattern": found["pattern"], "scope": "*", "expires": time.time() + 3600, "syntax": "regex"})
        with mock.patch.object(batches, "UNDO", 0.05):
            read = self.create_ask({**ASK, "command": PULLS})
            writes = [self.create_ask({**ASK, "command": command}) for command in WRITES[:2]]
            self.settle(lambda: self.ask_status(read, "0") == "allowed")
        self.assertEqual([self.ask_status(item, "0") for item in writes], ["pending", "pending"])


if __name__ == "__main__":
    unittest.main()
