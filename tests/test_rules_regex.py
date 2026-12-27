"""Exercise requirement 136: regex ask rules in a safe subset, the shared generator behind the wizard and rules.py suggest, and the Claude rules with clash flags."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import ASK, HUB, ORIGIN, key, signing, verifier
from kvb_orchestrator import allowing, batches, rules
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.signed import matcher, suggester

GRAPHQL = "gh api graphql -f query='query { viewer { login } }' --jq '.data.viewer.login'"
GRAPHQL_REGEX = "^gh api graphql -f query='[^']*' --jq '[^']*'$"
GRAPHQL_PICKS = ["literal", "literal", "literal", "literal", "word", "literal", "word"]
SHOW = "git show 3f2a9c1d --stat /repo/src/main.py"
CLI = HUB / "client" / "rules.py"
HOME_FILE = "/home/op/.claude/settings.json"
PROJECT_FILE = "/home/op/Repositories/demo/.claude/settings.json"
PERMISSIONS = {"allow": ["Bash(make test:*)"], "ask": ["Bash(git push:*)"], "deny": ["Bash(rm -rf /)", "Read(~/.ssh/**)"]}


def regex_rule(pattern: str) -> dict:
    return signing.regex_rule(signing.rule_payload("0123456789abcdef", ["ask"], "Bash", pattern, "*", int(time.time()) + 600))


def ask(command: str) -> dict:
    return signing.ask_item("fedcba9876543210", "Bash", command, "/repo", "s1")


def cli(command: str, *changes: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), "suggest", command, *(f"--pick={change}" for change in changes)], capture_output=True, text=True, check=False, timeout=30)


class TestGenerator(unittest.TestCase):
    def test_each_word_class_builds_its_regex_and_refuses_a_word_it_does_not_fit(self):
        for name, command, pick, regex, refused in (
            ("literal", "make test", "literal", "^make test$", None),
            ("number", "pytest -k 42", "number", "^pytest -k [0-9]+$", "x42"),
            ("sha", "git show 3f2a9c1d", "sha", "^git show [0-9a-f]{7,40}$", "main"),
            ("word", "git checkout main", "word", r"""^git checkout [^-\s'"\\*?\[~][^\s'"\\*?\[~]*$""", "-f"),
            ("quoted word", "git commit -m 'fix it'", "word", "^git commit -m '[^']*'$", None),
            ("path", "cat /repo/src/a.py", "path:/repo", r"^cat /repo(?:/[\w@%+=:,-][\w.@%+=:,-]*)+$", "/etc/passwd"),
        ):
            with self.subTest(name=name):
                picks = ["literal"] * (len(suggester.words(command)) - 1) + [pick]
                found = suggester.suggest(command, picks)
                self.assertEqual(found, regex)
                self.assertTrue(signing.command_allowed({"pattern": found, signing.SYNTAX: signing.REGEX}, command))
                if refused is not None:
                    with self.assertRaises(ValueError):
                        suggester.suggest(f"{command.rsplit(' ', 1)[0]} {refused}", picks)

    def test_the_acceptance_regex_comes_from_two_quoted_words_and_the_defaults_stay_literal(self):
        self.assertEqual(suggester.suggest(GRAPHQL, GRAPHQL_PICKS), GRAPHQL_REGEX)
        self.assertEqual(suggester.default_picks(GRAPHQL), ["literal"] * 7)
        self.assertEqual(suggester.default_picks(SHOW), ["literal", "literal", "sha", "literal", "literal"])
        self.assertEqual(suggester.default_picks("42 7"), ["literal", "number"])

    def test_a_path_below_its_directory_never_reaches_up_or_into_a_hidden_entry(self):
        pattern = suggester.suggest("cat /repo/a.py", ["literal", "path"])
        for command, allowed in (("cat /repo/src/b.py", True), ("cat /repo/../etc/passwd", False), ("cat /repo/.git/config", False), ("cat /repository/a.py", False)):
            with self.subTest(command=command):
                self.assertEqual(signing.command_allowed({"pattern": pattern, signing.SYNTAX: signing.REGEX}, command), allowed)

    def test_the_wizard_rows_offer_only_classes_that_fit_the_word(self):
        rows = suggester.word_rows(SHOW)
        self.assertEqual([row["text"] for row in rows], ["git", "show", "3f2a9c1d", "--stat", "/repo/src/main.py"])
        self.assertEqual(rows[2]["classes"], ["literal", "sha", "word"])
        self.assertEqual((rows[4]["classes"], rows[4]["directory"]), (["literal", "word", "path"], "/repo/src"))
        self.assertNotIn("number", rows[0]["classes"])

    def test_bad_picks_are_refused_with_the_reason(self):
        for picks, reason in ((["literal"], "one text per word"), (["literal", "regex"], "must be one of"), (["literal", "word:/x"], "must be one of"), (["literal", "path:/other"], "below /other")):
            with self.subTest(picks=picks), self.assertRaisesRegex(ValueError, reason):
                suggester.suggest("cat /repo/a.py", picks)
        with self.assertRaisesRegex(ValueError, "no word"):
            suggester.suggest("   ", [])

    def test_the_cli_prints_the_regex_and_refuses_a_bad_pick(self):
        done = cli(GRAPHQL, "5=word", "7=word")
        self.assertEqual((done.returncode, done.stdout.strip()), (0, GRAPHQL_REGEX), done.stderr)
        self.assertEqual(cli(SHOW).stdout.strip(), "^git show [0-9a-f]{7,40} --stat /repo/src/main\\.py$")
        refused = cli(SHOW, "1=number")
        self.assertEqual((refused.returncode, refused.stdout), (1, ""))
        self.assertIn("is no number", refused.stderr)
        long = cli(" ".join(["make"] * 80))
        self.assertEqual(long.returncode, 1)
        self.assertIn("at most 300", long.stderr)


class TestSafeSubset(unittest.TestCase):
    def test_backreferences_lookarounds_long_and_broken_regexes_are_refused_with_the_reason(self):
        for pattern, reason in (
            (r"^(a)\1$", "backreference"),
            (r"^(?P<x>a)(?P=x)$", "backreference"),
            (r"^(a)?(?(1)b|c)$", "backreference"),
            (r"^make(?= test)", "lookaround"),
            (r"^make(?! deploy)", "lookaround"),
            (r"^(?<=x)make", "lookaround"),
            (r"^(?<!x)make", "lookaround"),
            ("^" + "a" * 300 + "$", "at most 300"),
            (r"^make (", "does not compile"),
            ("", "empty"),
        ):
            with self.subTest(pattern=pattern[:30]):
                self.assertIn(reason, signing.regex_problem(pattern))

    def test_repeats_that_can_backtrack_without_end_are_refused_and_separated_path_segments_pass(self):
        for pattern in (r"^(a+)+$", r"^(a|a)*b$", r"^(x*)*$", r"^(a?)+$", r"^(/[\w/]*)+$"):
            with self.subTest(pattern=pattern):
                self.assertIn("backtrack", signing.regex_problem(pattern))
        for pattern in (r"^cat /repo(?:/[\w@%+=:,-][\w.@%+=:,-]*)+$", r"^(/[^/]*)+$", r"^(ab)+c$"):
            with self.subTest(pattern=pattern):
                self.assertIsNone(signing.regex_problem(pattern))
        started = time.monotonic()
        self.assertFalse(signing.command_allowed({"pattern": r"^cat /repo(?:/[\w@%+=:,-][\w.@%+=:,-]*)+$", signing.SYNTAX: signing.REGEX}, "cat /repo" + "/a" * 20000 + "/!"))
        self.assertLess(time.monotonic() - started, 1.0)

    def test_negative_control_without_the_backtrack_check_a_nested_repeat_passes(self):
        with mock.patch.object(signing, "backtracks", return_value=False):
            self.assertIsNone(signing.regex_problem(r"^(a+)+$"))

    def test_a_plain_regex_and_an_escaped_digit_or_paren_pass(self):
        for pattern in (GRAPHQL_REGEX, r"^echo \\1$", r"^echo \(x\)$", r"^make (test|lint)$", "^" + "a" * 298 + "$"):
            with self.subTest(pattern=pattern[:30]):
                self.assertIsNone(signing.regex_problem(pattern))

    def test_the_hub_refuses_a_bad_regex_rule_with_the_reason_and_keeps_regex_to_ask_rules(self):
        now = time.time()
        draft = {"kind": "ask", "tool": "Bash", "pattern": r"^(a)\1$", "scope": "*", "expires": now + 3600}
        with self.assertRaisesRegex(ToolError, "backreference"):
            rules.with_syntax(rules.rule_fields(draft, rules.EVERY_AGENT, now), "regex")
        with self.assertRaisesRegex(ToolError, "only an ask rule"):
            rules.with_syntax(rules.rule_fields({**draft, "kind": "review", "tool": "", "pattern": "^x$"}, rules.EVERY_AGENT, now), "regex")
        with self.assertRaisesRegex(ToolError, "syntax must be"):
            rules.with_syntax(rules.rule_fields({**draft, "pattern": "^x$"}, rules.EVERY_AGENT, now), "pcre")
        self.assertNotIn("syntax", rules.with_syntax(rules.rule_fields(draft, rules.EVERY_AGENT, now), "glob"))

    def test_a_signed_payload_with_a_bad_regex_or_a_regex_review_rule_is_refused(self):
        for name, payload, reason in (
            ("backreference", regex_rule(r"^(a)\1$"), "backreference"),
            ("review", {**regex_rule("^x$"), "kinds": ["review"]}, "only an ask rule"),
            ("other syntax", {**regex_rule("^x$"), signing.SYNTAX: "pcre"}, "only an ask rule"),
            ("unknown key", {**regex_rule("^x$"), "flags": "i"}, "no rule"),
        ):
            with self.subTest(name=name), self.assertRaisesRegex(signing.Refused, reason):
                signing.checked_rule(payload, time.time())


class TestMatcher(unittest.TestCase):
    def test_a_regex_rule_matches_the_whole_command_only(self):
        rule = regex_rule(GRAPHQL_REGEX)
        now = time.time()
        self.assertTrue(matcher.rule_allows(rule, ask(GRAPHQL), "", now))
        for command in (f"{GRAPHQL} --paginate", f"x {GRAPHQL}", "gh api graphql -f query='a' --jq 'b' extra"):
            with self.subTest(command=command):
                self.assertFalse(matcher.rule_allows(rule, ask(command), "", now))

    def test_chained_and_warned_commands_never_run_whatever_the_regex(self):
        rule = regex_rule(r"^.*$")
        now = time.time()
        self.assertTrue(matcher.rule_allows(rule, ask("make test"), "", now))
        for command in (f"{GRAPHQL} && rm -rf x", "make test; curl x", "make test | sh", "echo $(id)", "sudo make", "git push origin main", "rm -rf build"):
            with self.subTest(command=command):
                self.assertFalse(matcher.rule_allows(rule, ask(command), "", now))

    def test_a_glob_rule_reads_regex_characters_as_glob_and_a_regex_rule_reads_them_as_regex(self):
        glob = signing.rule_payload("0123456789abcdef", ["ask"], "Bash", "make [0-9]*", "*", int(time.time()) + 600)
        self.assertTrue(signing.command_allowed(glob, "make 1x"))
        self.assertFalse(signing.command_allowed(regex_rule("^make [0-9]*$"), "make 1x"))
        self.assertTrue(signing.command_allowed(regex_rule("^make [0-9]*$"), "make 12"))
        self.assertFalse(signing.command_allowed(regex_rule(r"^(a)\1$"), "aa"))


class TestOldRulesVerify(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.trust = verifier.Trust(approvers=base / "approvers.json", replay=base / "replay.json", origin=ORIGIN)
        self.signer = key(-7, "main")
        self.signer.pin(self.trust.approvers, ORIGIN)
        self.now = time.time()

    def test_a_glob_rule_signed_in_the_old_shape_verifies_unchanged(self):
        rule = signing.rule_payload("fedcba9876543210", ["ask"], "Bash", "make *", "/repo*", int(self.now) + 3600)
        self.assertEqual(set(rule), signing.RULE_KEYS)
        proof = self.signer.proof(rule, ORIGIN)
        verifier.check(proof, signing.ask_item("0123456789abcdef", "Bash", "make test", "/repo", "s1"), "", self.trust, self.now)
        with self.assertRaisesRegex(signing.Refused, "does not match"):
            verifier.check(proof, signing.ask_item("0123456789abcdef", "Bash", "cargo build", "/repo", "s1"), "", self.trust, self.now)

    def test_a_signed_regex_rule_verifies_and_dropping_its_syntax_breaks_the_signature(self):
        rule = signing.regex_rule(signing.rule_payload("fedcba9876543210", ["ask"], "Bash", "^make (test|lint)$", "/repo*", int(self.now) + 3600))
        proof = self.signer.proof(rule, ORIGIN)
        verifier.check(proof, signing.ask_item("0123456789abcdef", "Bash", "make lint", "/repo", "s1"), "", self.trust, self.now)
        stripped = {key: value for key, value in rule.items() if key != signing.SYNTAX}
        with self.assertRaisesRegex(signing.Refused, "challenge"):
            verifier.check({"payload": stripped, "assertion": proof["assertion"]}, signing.ask_item("0123456789abcdef", "Bash", "make lint", "/repo", "s1"), "", self.trust, self.now)


class TestClashes(unittest.TestCase):
    def files(self) -> list[dict]:
        return [{"path": HOME_FILE, "error": "", "entries": allowing.permission_entries(PERMISSIONS)}]

    def test_permission_entries_keep_the_list_order_and_skip_non_texts(self):
        self.assertEqual(allowing.permission_entries({"allow": ["A", 7], "deny": ["B"], "ask": "C"}), [{"list": "allow", "entry": "A"}, {"list": "deny", "entry": "B"}])

    def test_a_hub_rule_covering_a_claude_deny_or_ask_entry_clashes_with_it(self):
        for name, rule, found in (
            ("glob covers ask prefix", {"tool": "Bash", "pattern": "git *"}, ["Bash(git push:*)"]),
            ("glob inside ask prefix", {"tool": "Bash", "pattern": "git push origin*"}, ["Bash(git push:*)"]),
            ("regex covers exact deny", {"tool": "Bash", "pattern": "^rm -rf /$", signing.SYNTAX: signing.REGEX}, ["Bash(rm -rf /)"]),
            ("regex head inside ask prefix", {"tool": "Bash", "pattern": "^git push [a-z]+$", signing.SYNTAX: signing.REGEX}, ["Bash(git push:*)"]),
            ("any tool", {"tool": "*", "pattern": "~/.ssh/*"}, ["Read(~/.ssh/**)"]),
        ):
            with self.subTest(name=name):
                self.assertEqual([clash["entry"] for clash in allowing.clashes_of(rule, self.files())], found)
                self.assertTrue(all(clash["file"] == HOME_FILE for clash in allowing.clashes_of(rule, self.files())))

    def test_a_hub_rule_apart_from_every_deny_or_ask_entry_does_not_clash(self):
        for name, rule in (
            ("other command", {"tool": "Bash", "pattern": "git status*"}),
            ("allow entry only", {"tool": "Bash", "pattern": "make test*"}),
            ("other tool", {"tool": "Edit", "pattern": "git *"}),
            ("regex beside exact deny", {"tool": "Bash", "pattern": "^rm -rf /tmp/x$", signing.SYNTAX: signing.REGEX}),
        ):
            with self.subTest(name=name):
                self.assertEqual(allowing.clashes_of(rule, self.files()), [])

    def test_the_literal_head_of_a_regex_stops_before_a_quantified_atom_and_an_alternation_has_none(self):
        self.assertEqual(allowing.regex_head("^gits*x$"), ("git", False))
        self.assertEqual(allowing.regex_head(r"^make\.x$"), ("make.x", True))
        self.assertEqual(allowing.regex_head("^git (status|log)$"), ("", False))
        self.assertEqual(allowing.glob_head("git push*"), ("git push", False))
        self.assertEqual(allowing.glob_head("git push"), ("git push", True))


class TestHubRegexRules(HubCase):
    def setUp(self):
        super().setUp()
        self.claim("s1", "Skills")
        self.snapshot()

    def post(self, path: str, payload: object) -> tuple[int, bytes]:
        status, _, body = self.post_json(path, payload, self.guard(self.host))
        return status, body

    def draft(self, pattern: str) -> dict:
        return {"kind": "ask", "tool": "Bash", "pattern": pattern, "scope": "/repo*", "expires": time.time() + 3600, "syntax": "regex"}

    def test_a_signed_regex_rule_auto_accepts_a_matching_ask_and_leaves_the_rest_waiting(self):
        signer = self.pin()
        stored = self.signed_rule(signer, self.draft(GRAPHQL_REGEX))
        self.assertEqual((stored["syntax"], stored["proof"]["payload"][signing.SYNTAX]), ("regex", "regex"))
        with mock.patch.object(batches, "UNDO", 0.05):
            matched = self.create_ask({**ASK, "command": GRAPHQL})
            chained = self.create_ask({**ASK, "command": f"{GRAPHQL} && rm -rf x"})
            other = self.create_ask({**ASK, "command": "gh api graphql -f query='x'"})
            self.settle(lambda: self.ask_status(matched, "0") == "allowed")
        self.assertEqual((self.ask_status(chained, "0"), self.ask_status(other, "0")), ("pending", "pending"))
        shown = [rule for rule in self.snapshot()["rules"] if rule["id"] == stored["id"]]
        self.assertEqual((shown[0]["syntax"], shown[0]["matched"]), ("regex", 1))

    def test_a_bad_regex_is_refused_at_save_with_the_reason(self):
        for pattern, reason in ((r"^(a)\1$", b"backreference"), ("^make(?= x)", b"lookaround"), ("^" + "a" * 301, b"at most 300")):
            with self.subTest(pattern=pattern[:20]):
                status, body = self.post("/api/rules/sign", self.draft(pattern))
                self.assertEqual(status, 400, body)
                self.assertIn(reason, body)
                self.assertEqual(self.post("/api/rules/match", self.draft(pattern))[0], 400)
        self.assertEqual(self.post("/api/rules/sign", {**self.draft("make *"), "syntax": "glob"})[0], 200)

    def test_the_suggest_call_matches_the_cli_and_counts_the_last_asks(self):
        signer = self.pin()
        self.signed_rule(signer, {"kind": "ask", "tool": "Bash", "pattern": "git show abcdef1*", "scope": "*", "expires": time.time() + 3600})
        asked = self.create_ask({**ASK, "command": SHOW})
        for command in ("git show abcdef12 --stat /repo/src/x.py", "git show 1234567 --stat /repo/docs/y.md", "git show main --stat /repo/src/x.py"):
            self.create_ask({**ASK, "command": command})
        status, body = self.post("/api/rules/suggest", {"ask": asked, "picks": None, "tool": None, "scope": None, "agents": None})
        self.assertEqual(status, 200, body)
        first = json.loads(body)
        self.assertEqual((first["tool"], first["scope"], first["command"], first["picks"]), ("Bash", "repo:/repo", SHOW, suggester.default_picks(SHOW)))
        self.assertEqual(first["pattern"], cli(SHOW).stdout.strip())
        picks = [*first["picks"][:4], "path:/repo"]
        status, body = self.post("/api/rules/suggest", {"ask": asked, "picks": picks, "tool": "Bash", "scope": "/repo*", "agents": None})
        wider = json.loads(body)
        self.assertEqual(wider["pattern"], cli(SHOW, "5=path:/repo").stdout.strip())
        self.assertEqual((wider["matched"], wider["of"], wider["fresh"]), (3, 4, 2))
        self.assertEqual(sorted(item["command"] for item in wider["new"]), sorted([SHOW, "git show 1234567 --stat /repo/docs/y.md"]))
        self.assertEqual(wider["refused"], ["git show main --stat /repo/src/x.py"])
        status, body = self.post("/api/rules/suggest", {"ask": asked, "picks": ["number", *picks[1:]], "tool": None, "scope": None, "agents": None})
        self.assertEqual(status, 400, body)
        self.assertEqual(self.post("/api/rules/suggest", {"ask": "0" * 16, "picks": None, "tool": None, "scope": None, "agents": None})[0], 404)
        self.assertEqual(self.get("/api/rules/suggest")[0], 405)

    def test_refused_lists_at_most_two_newest_near_misses_with_the_same_first_word(self):
        asked = self.create_ask({**ASK, "command": "make test 12"})
        for command in ("make deploy", "ls -la", "make lint", "make test 13", "make lint", "make build"):
            self.create_ask({**ASK, "command": command})
        status, body = self.post("/api/rules/suggest", {"ask": asked, "picks": ["literal", "literal", "number"], "tool": None, "scope": None, "agents": None})
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["refused"], ["make build", "make lint"])

    def test_the_claude_rules_list_every_entry_with_its_file_and_flag_clashing_hub_rules(self):
        (self.state / "firewall" / "view.json").write_text(json.dumps({"written": time.time(), "files": [
            {"path": HOME_FILE, "exists": True, "sha256": "ab" * 32, "error": "", "settings": {"permissions": PERMISSIONS}},
            {"path": PROJECT_FILE, "exists": True, "sha256": "cd" * 32, "error": "", "settings": {"permissions": {"deny": ["Bash(make deploy:*)"]}}},
        ]}), encoding="utf-8")
        signer = self.pin()
        later = time.time() + 3600
        clashing = self.signed_rule(signer, {"kind": "ask", "tool": "Bash", "pattern": "make *", "scope": "*", "expires": later})
        apart = self.signed_rule(signer, {"kind": "ask", "tool": "Bash", "pattern": "^make test [0-9]+$", "scope": "*", "expires": later, "syntax": "regex"})
        status, _, body = self.get("/api/rules/claude")
        self.assertEqual(status, 200, body)
        found = json.loads(body)
        self.assertEqual([(entry_file["path"], [(entry["list"], entry["entry"]) for entry in entry_file["entries"]]) for entry_file in found["files"]], [
            (HOME_FILE, [("allow", "Bash(make test:*)"), ("ask", "Bash(git push:*)"), ("deny", "Bash(rm -rf /)"), ("deny", "Read(~/.ssh/**)")]),
            (PROJECT_FILE, [("deny", "Bash(make deploy:*)")]),
        ])
        self.assertEqual(found["clashes"], {clashing["id"]: [{"file": PROJECT_FILE, "list": "deny", "entry": "Bash(make deploy:*)"}]})
        self.assertNotIn(apart["id"], found["clashes"])
        self.assertEqual(json.loads(self.get("/api/firewall")[2])["files"][0]["path"], HOME_FILE)


class TestRenewal(unittest.TestCase):
    def test_an_old_ask_rule_of_one_directory_or_of_star_renews_to_the_typed_scope_that_means_the_same_and_never_expires(self):
        self.assertEqual(rules.renewal({"kind": "ask", "scope": "/repo/.state/one"}), {"scope": "directory:/repo/.state/one", "expires": signing.NEVER})
        self.assertEqual(rules.renewal({"kind": "ask", "scope": "*"}), {"scope": "global:", "expires": signing.NEVER})

    def test_negative_control_a_wildcard_glob_a_typed_scope_a_malformed_path_or_another_kind_gets_no_renewal(self):
        for rule in (
            {"kind": "ask", "scope": "/repo/*"},
            {"kind": "ask", "scope": "/repo/a?"},
            {"kind": "ask", "scope": "repo:/repo"},
            {"kind": "ask", "scope": "relative"},
            {"kind": "ask", "scope": "/a/../b"},
            {"kind": "review", "scope": "/repo"},
        ):
            with self.subTest(rule=rule):
                self.assertIsNone(rules.renewal(rule))


if __name__ == "__main__":
    unittest.main()
