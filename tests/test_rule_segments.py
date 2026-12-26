from __future__ import annotations

import importlib
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from hub_support import ORIGIN, key, signing, verifier
from kvb_orchestrator.signed import suggester

rule_match = importlib.import_module("rule_match")
rule_scopes = importlib.import_module("rule_scopes")
shell_segments = importlib.import_module("shell_segments")

NODE = r"""gh api graphql -f query='query{node(id:"X"){... on T{path}}}' --jq '.a | "\(.b)"'"""
OTHER_NODE = NODE.replace('"X"', '"Y"')
NODE_PICKS = ["literal", "literal", "literal", "literal", "word", "literal", "word"]
ANY = "^.*$"
FILTERED = "^gh pr view [0-9]+ --jq '[^']*'$"
EVERYWHERE = "global:"
RUNS = rule_match.RUNS_INPUT
BLOCKED = (
    ("redirection", "echo x > f", "echo x f", "`>` at position 8"),
    ("command substitution", "echo $(id)", "echo id", "`$` at position 6"),
    ("backtick", "echo `id`", "echo id", "at position 6"),
    ("$ inside double quotes", 'echo "$HOME"', 'echo "HOME"', "`$` at position 7"),
    ("ANSI-C quote", "echo $'a'", "echo 'a'", "`$` at position 6"),
    ("locale quote", 'echo $"a"', 'echo "a"', "`$` at position 6"),
    ("parameter expansion", "echo ${HOME}", "echo HOME", "`$` at position 6"),
    ("arithmetic expansion", "echo $((1+1))", "echo 2", "`$` at position 6"),
    ("escaped $", "echo \\$HOME", "echo HOME", "`$` at position 7"),
    ("escaped $ inside double quotes", 'echo "\\$HOME"', 'echo "HOME"', "`$` at position 8"),
    ("trailing &", "sleep 1 &", "sleep 1", "background"),
    ("& in the middle", "sleep 1 & ls", "sleep 1; ls", "`&` at position 9"),
    ("&> redirection", "make &> log", "make log", "`&>` at position 6"),
    ("2>&1", "make 2>&1", "make 2", "`>` at position 7"),
    (">|", "echo x >| f", "echo x f", "`>` at position 8"),
    ("<>", "cat <> f", "cat f", "`<` at position 5"),
    ("descriptor redirection", "echo x 3>f", "echo x 3 f", "`>` at position 9"),
    ("subshell", "(cd a)", "cd a", "`(` at position 1"),
    ("brace group", "{ ls; }", "ls", "`{` at position 1"),
    ("brace expansion", "rm {a,b}", "rm a b", "`{` at position 4"),
    ("line break", "echo a\necho b", "echo a", "line break"),
    ("carriage return", "echo a\recho b", "echo a", "line break"),
    ("control character", "echo a\x1bb", "echo ab", "control character"),
    ("NUL", "ls\x00x", "ls x", "control character"),
    ("unbalanced single quote", "echo 'a", "echo 'a'", "`'` at position 6"),
    ("unbalanced double quote", 'echo "a', 'echo "a"', '`"` at position 6'),
    ("process substitution", "diff <(ls) b", "diff ls b", "`<` at position 6"),
    ("here-document", "cat <<EOF", "cat EOF", "`<` at position 5"),
    ("here-string", "cat <<< x", "cat x", "redirection"),
    ("stderr pipe", "make |& tail -5", "make | tail -5", "stderr"),
    ("eval", "eval ls", "ls", "`eval` at position 1"),
    ("quoted eval", "'eval' ls", "ls", "runs text as code"),
    ("eval behind a builtin", "command eval ls", "command ls", "`eval` at position 9"),
    ("source", "source x", "cat x", "`source` at position 1"),
    ("dot", ". x", "cat x", "`.` at position 1"),
    ("exec", "exec ls", "ls", "`exec` at position 1"),
    ("leading assignment", "FOO=1 make", "make", "`FOO=1` at position 1"),
    ("quoted assignment value", "FOO='a b' make", "make", "sets a variable"),
    ("array assignment", "a[0]=x ls", "ls", "`a[0]=x` at position 1"),
    ("indexed PATH", "PATH[0]=/x ls", "ls", "`PATH[0]=/x` at position 1"),
    ("compound command", "if true; then ls; fi", "true; ls", "compound"),
    ("time", "time ls", "ls", "`time` at position 1"),
    ("negation", "! ls", "ls", "`!` at position 1"),
    ("coproc", "coproc ls", "ls", "`coproc` at position 1"),
    ("test brackets", "[[ -f x ]]", "test -f x", "`[[` at position 1"),
    ("directory change in a chain", "cd /etc && ls", "cd /etc", "`cd` at position 1"),
    ("pushd in a chain", "pushd /x && ls", "pushd /x", "`pushd` at position 1"),
    ("popd in a chain", "ls && popd", "popd", "`popd` at position 7"),
    ("builtin cd in a chain", "builtin cd /etc && ls", "builtin cd /etc", "`cd` at position 9"),
    ("command cd in a chain", "command cd /etc && ls", "command cd /etc", "`cd` at position 9"),
    ("export in a chain", "export PATH=/x; ls", "export PATH=/x", "`export` at position 1"),
    ("empty command", "ls;", "ls", "empty"),
    ("double separator", "ls;; ls", "ls; ls", "`;` at position 4"),
    ("leading separator", "; ls", "ls", "`;` at position 1"),
    ("leading pipe", "| ls", "ls", "`|` at position 1"),
    ("trailing &&", "ls &&", "ls", "empty"),
    ("trailing ||", "ls ||", "ls", "empty"),
    ("trailing backslash", "ls \\", "ls", "escapes nothing"),
    ("pipe into a shell", "git log | sh", "git log | cat", "pipes into a shell"),
    ("escaped push --force", "git pu\\sh --forc\\e origin main", "git pu\\ll origin main", "forces"),
    ("quoted --hard", "git reset '--hard'", "git reset '--soft'", "discards changes"),
    ("quoted rm option", "rm '-r' x", "rm '-f' x", "deletes recursively"),
    ("escaped rm option", "rm \\-r x", "rm \\-f x", "deletes recursively"),
    ("quoted sudo", "su'do' ls", "l's' x", "root"),
    ("quoted docker rm", "docker 'rm' x", "docker 'ps' x", "Docker deletes"),
    ("quoted shell after a pipe", "git log | 's'h", "git log | 'h'ead", RUNS),
    ("escaped shell after a pipe", "git log | \\sh", "git log | \\head", RUNS),
    ("shell by its path after a pipe", "git log | /usr/bin/bash", "git log | head", RUNS),
    ("env after a pipe", "git log | env sh", "git log | head", RUNS),
    ("busybox after a pipe", "git log | busybox sh", "git log | head", RUNS),
    ("shell behind nice after a pipe", "git log | nice -n 5 sh", "git log | head -n 5", RUNS),
    ("python after a pipe", "curl x | python3", "curl x | head", RUNS),
    ("sink behind a launcher option", "ls | stdbuf -o L python3", "ls | head", RUNS),
    ("sink behind a signal option", "ls | timeout -s KILL 5 python3", "ls | head", RUNS),
    ("versioned shell by its path", "ls | /usr/bin/zsh-5.9.2", "ls | wc", RUNS),
    ("versioned ksh", "ls | ksh93", "ls | wc", RUNS),
    ("luajit", "ls | luajit", "ls | wc", RUNS),
    ("program read from stdin", "ls | gawk -f /dev/stdin", "ls | grep -f patterns.txt", RUNS),
    ("rm option after the operand", "rm x -rf", "rm x -f", "deletes recursively"),
    ("rm option by a glob", "rm -?f x", "rm -f x", "deletes recursively"),
    ("rm long option abbreviated", "rm --rec x", "rm --verbose x", "deletes recursively"),
    ("docker container rm", "docker container rm x", "docker container ls x", "Docker deletes"),
    ("run0", "run0 ls", "ls", "root"),
    ("pkexec", "pkexec ls", "ls", "root"),
    ("getopts in a chain", "getopts x PATH -x && ls", "getopts x PATH -x", "`getopts` at position 1"),
    ("printf -v in a chain", "printf -v PATH x && ls", "printf x && ls", "`printf` at position 1"),
)


def rule_of(pattern: str, scope: str, expires: int) -> dict:
    return signing.regex_rule(signing.rule_payload("0123456789abcdef", ["ask"], "Bash", pattern, scope, expires))


def ask_in(command: str, cwd: str) -> dict:
    return signing.ask_item("fedcba9876543210", "Bash", command, cwd, "s1")


def later() -> int:
    return int(time.time()) + 600


def problem(rules: list[dict], command: str) -> str | None:
    return rule_match.rules_problem(rules, ask_in(command, "/repo"), "", time.time())


def anywhere(pattern: str) -> dict:
    return rule_of(pattern, EVERYWHERE, later())


def texts(command: str) -> list[str]:
    return [part.text for part in shell_segments.parsed(command)[0]]


def offered(cwd: Path, repo: str) -> dict[str, str]:
    return {entry["kind"]: entry["scope"] for entry in rule_scopes.roots(str(cwd), repo)}


class TestSegmentMatcher(unittest.TestCase):
    def test_a_rule_built_from_the_graphql_ask_allows_it_and_the_same_ask_with_another_id(self):
        rule = anywhere(suggester.suggest(NODE, NODE_PICKS))
        self.assertEqual(texts(NODE), [NODE])
        for command in (NODE, OTHER_NODE):
            with self.subTest(command=command):
                self.assertIsNone(problem([rule], command))

    def test_negative_control_the_same_regex_under_an_old_glob_scope_refuses_the_graphql_ask(self):
        old = rule_of(suggester.suggest(NODE, NODE_PICKS), "*", later())
        self.assertIn("`(` at position 36 stops a rule whose scope has the old form", problem([old], NODE))

    def test_a_separator_inside_quotes_is_text(self):
        for command in ("ls 'a;b'", 'ls "a && b"', "ls 'a | b'", "ls a\\;b", "ls 'a & b'"):
            with self.subTest(command=command):
                self.assertEqual(texts(command), [command])
        self.assertIsNone(problem([anywhere(suggester.suggest("ls 'a;b'", ["literal", "word"]))], "ls 'a;b'"))

    def test_a_chain_passes_only_when_every_segment_is_allowed_never_by_its_first_alone(self):
        word = anywhere(suggester.suggest("ls a", ["literal", "word"]))
        self.assertIsNone(problem([word], "ls a"))
        self.assertIn("`rm b`", problem([word], "ls a; rm b"))
        self.assertIsNone(problem([word, anywhere("^rm b$")], "ls a; rm b"))
        self.assertTrue(signing.command_allowed(word, "ls a;rm"))
        self.assertIn("`rm`", problem([word], "ls a;rm"))

    def test_a_pipe_passes_with_both_segments_allowed_and_is_refused_with_one(self):
        log, head = anywhere("^git log$"), anywhere("^head -[0-9]+$")
        self.assertIsNone(problem([log, head], "git log | head -5"))
        self.assertIn("`head -5`", problem([log], "git log | head -5"))
        self.assertIn("`git log`", problem([head], "git log | head -5"))
        self.assertIsNone(problem([anywhere("^(?:git log|head -[0-9]+)$")], "git log | head -5"))

    def test_every_separator_splits_and_each_segment_is_matched_on_its_own(self):
        for mark in (";", "&&", "||", "|"):
            with self.subTest(mark=mark):
                self.assertEqual(texts(f"head a {mark} head b"), ["head a", "head b"])
                self.assertIsNone(problem([anywhere("^head [ab]$")], f"head a {mark} head b"))
                self.assertIsNotNone(problem([anywhere("^head [ab]$")], f"head a {mark} head c"))

    def test_each_blocked_form_is_refused_by_a_rule_allowing_everything_with_its_position_and_its_control_passes(self):
        rule = anywhere(ANY)
        for name, blocked, control, reason in BLOCKED:
            with self.subTest(name=name):
                self.assertIn(reason, problem([rule], blocked))
                self.assertIsNone(problem([rule], control))

    def test_a_word_that_changes_later_state_is_refused_in_a_chain_also_behind_a_builtin_and_passes_alone(self):
        rule = anywhere(ANY)
        for word in sorted(shell_segments.STATEFUL):
            with self.subTest(word=word):
                self.assertIn(shell_segments.MOVED, problem([rule], f"{word} x && ls"))
                self.assertIn(shell_segments.MOVED, problem([rule], f"ls; builtin {word} x"))
                self.assertIsNone(problem([rule], f"{word} x"))

    def test_an_evaluator_is_refused_alone_and_behind_command_or_builtin(self):
        rule = anywhere(ANY)
        for word in sorted(shell_segments.EVALUATORS):
            for command in (f"{word} x", f"command {word} x", f"builtin -- {word} x"):
                with self.subTest(command=command):
                    self.assertIn(shell_segments.EVALUATED, problem([rule], command))
        self.assertIsNone(problem([rule], "command cat x"))

    def test_an_escaped_quote_does_not_end_the_quoted_span(self):
        echo = anywhere("^echo .*$")
        self.assertEqual(texts('echo "a\\"; rm x"'), ['echo "a\\"; rm x"'])
        self.assertIsNone(problem([echo], 'echo "a\\"; rm x"'))
        self.assertIn("`rm x`", problem([echo], 'echo "a"; rm x'))
        self.assertIn("`rm x`", problem([echo], 'echo \\"; rm x'))
        self.assertIsNone(problem([echo], 'echo \\" x'))
        self.assertIn("never closes", problem([echo], "echo 'a\\'; rm x'"))

    def test_a_rule_of_the_old_scope_form_never_widens(self):
        for command in ("make a; make b", "echo 'a;b'"):
            with self.subTest(command=command):
                self.assertIn("old form", problem([rule_of(ANY, "*", later())], command))
                self.assertIsNone(problem([anywhere(ANY)], command))
        self.assertIn("`make b`", problem([anywhere("^make a$"), rule_of("^make b$", "*", later())], "make a; make b"))
        self.assertIsNone(problem([rule_of("^make b$", "*", later())], "make b"))

    def test_a_time_bound_rule_is_checked_against_the_clock_at_match_time(self):
        expires = later()
        rule = rule_of(ANY, EVERYWHERE, expires)
        item = ask_in("make", "/repo")
        self.assertTrue(rule_match.rule_allows(rule, item, "", expires - 1))
        self.assertFalse(rule_match.rule_allows(rule, item, "", expires))
        self.assertIn("expired", rule_match.rules_problem([rule], item, "", expires + 1))

    def test_the_tool_agents_and_a_commit_ask_are_named_when_they_refuse(self):
        rule = anywhere(ANY)
        self.assertIn("tool: Edit", rule_match.rules_problem([rule], signing.ask_item("fedcba9876543210", "Edit", "make", "/repo", "s1"), "", time.time()))
        self.assertIn("other agents", rule_match.rules_problem([signing.targeted(rule, ["s9"])], ask_in("make", "/repo"), "", time.time()))
        self.assertIn("never under a rule", rule_match.rules_problem([rule], signing.diff_ask_item(ask_in("make", "/repo"), "ab" * 32), "", time.time()))

    def test_a_grant_rests_on_one_rule_that_allows_it_alone_else_on_the_first_fitting_rule_per_segment(self):
        log, head, both = anywhere("^git log$"), anywhere("^head -[0-9]+$"), anywhere("^(?:git log|head -[0-9]+)$")
        item, now = ask_in("git log | head -5", "/repo"), time.time()
        self.assertEqual(rule_match.covering([log, head], item, "", now), [0, 1])
        self.assertEqual(rule_match.covering([log, head, both], item, "", now), [2])
        self.assertEqual(rule_match.covering([log, log, head], item, "", now), [0, 2])
        self.assertIsNone(rule_match.covering([log], item, "", now))
        self.assertIsNone(rule_match.covering([log, rule_of("^head -[0-9]+$", "directory:/elsewhere", later())], item, "", now))

    def test_a_grant_never_rests_on_more_rules_than_one_proof_carries(self):
        limit = rule_match.RULES_LIMIT
        rules = [anywhere(f"^make t{index}$") for index in range(limit + 1)]
        item, now = ask_in(" && ".join(f"make t{index}" for index in range(limit + 1)), "/repo"), time.time()
        self.assertIsNone(problem(rules, item["command"]))
        self.assertIsNone(rule_match.covering(rules, item, "", now))
        self.assertEqual(rule_match.covering(rules[:limit], ask_in(" && ".join(f"make t{index}" for index in range(limit)), "/repo"), "", now), list(range(limit)))

    def test_a_double_quoted_word_never_spans_an_escaped_quote(self):
        rule = anywhere(suggester.suggest('grep "foo" "bar"', ["literal", "word", "word"]))
        self.assertIsNone(problem([rule], 'grep "a b" "c"'))
        self.assertIn("no pattern matches", problem([rule], 'grep "a\\" " -r --include=* \\"'))
        self.assertEqual(("word" in suggester.offered('"a b"'), "word" in suggester.offered('"a\\" b"')), (True, False))

    def test_a_word_in_double_quotes_fits_the_pattern_that_reads_it_in_single_quotes(self):
        rule = anywhere(FILTERED)
        for command in ("gh pr view 39 --jq '.a'", 'gh pr view 39 --jq ".a"', r'''gh pr view 39 --jq "{a: [.b[] | {c, \"d\": \"\\\\x\"}]} | [.a[], 1]"'''):
            with self.subTest(command=command):
                self.assertIsNone(problem([rule], command))

    def test_negative_control_an_expansion_a_redirection_a_sink_or_a_mixed_word_still_waits_for_the_operator(self):
        rule = anywhere(FILTERED)
        for word in ('"$(id)"', '"`id`"', '"$HOME"', '"\\$HOME"', '''"a'b"''', '".a"b', 'b".a"', '".a""b"', '".a" > f', '".a" >> f', '".a" | sh', '".a" | tee f', '".a" && rm x', '".a" "b"', '".a" -X POST', '".a'):
            with self.subTest(word=word):
                self.assertIsNotNone(problem([rule], f"gh pr view 39 --jq {word}"))

    def test_negative_control_without_the_second_spelling_only_the_single_quoted_word_fits(self):
        with mock.patch.object(shell_segments, "single_quoted", lambda part: part.text):
            self.assertIsNotNone(problem([anywhere(FILTERED)], 'gh pr view 39 --jq ".a"'))
            self.assertIsNone(problem([anywhere(FILTERED)], "gh pr view 39 --jq '.a'"))

    def test_bash_reads_the_second_spelling_as_the_same_words(self):
        for words in (r'"a b" c', r'"a\"b" "\\" "\\\\"', r'"\n" "a\b" "\*"', r'"*" "~" "{a,b}" "#x" "!x"', '''"it's" "x"''', r'pre"mid"post "a""b" ""', r"""'a"b' "c" \"d""", '"a;b" "c|d" "e&&f" "g>h" "(i)"', '"é ñ"   "x"'):
            with self.subTest(words=words):
                part = shell_segments.parsed(f"printf '%s\\n' {words}")[0][0]
                spelled = shell_segments.single_quoted(part)
                said = [subprocess.run(["bash", "-c", text], capture_output=True, text=True, timeout=30, check=True).stdout for text in (part.text, spelled)]
                self.assertEqual(said[0], said[1])
                self.assertEqual(said[0].splitlines(), list(part.values[2:]))

    def test_a_path_below_the_root_alone_is_never_offered_or_drafted(self):
        self.assertEqual(("path" in suggester.offered("/etc/x"), "path" in suggester.offered("/x")), (True, False))
        for pick in ("path:/", "path:"):
            with self.subTest(pick=pick), self.assertRaisesRegex(ValueError, "a path needs a folder"):
                suggester.suggest("cat /etc/x", ["literal", pick])
        rule = anywhere(suggester.suggest("cat /etc/x", ["literal", "path:/etc"]))
        self.assertIsNone(problem([rule], "cat /etc/y"))
        self.assertIn("no pattern matches", problem([rule], "cat /root/y"))

    def test_the_draft_of_a_chain_has_one_alternative_per_segment_and_allows_its_own_ask(self):
        rows = suggester.word_rows("git log | head -5")
        self.assertEqual([(row["text"], row["starts"]) for row in rows], [("git", True), ("log", False), ("head", True), ("-5", False)])
        for command in ("git log | head -5", "ls && pwd", "ls 'a;b' && ls"):
            with self.subTest(command=command):
                self.assertIsNone(problem([anywhere(suggester.suggest(command, suggester.default_picks(command)))], command))
        wide = anywhere(suggester.suggest("git log | head -5", ["literal", "word", "literal", "literal"]))
        self.assertIsNone(problem([wide], "git show | head -5"))
        self.assertIn("`head -n`", problem([wide], "git show | head -n"))
        self.assertIn("`rm x`", problem([wide], "git log && rm x"))
        with self.assertRaisesRegex(ValueError, r"word 4 \(-5\) is no word"):
            suggester.suggest("git log | head -5", ["literal", "word", "literal", "word"])
        self.assertIn("no pattern matches", problem([anywhere(r"^git log \| head -5$")], "git log | head -5"))


class TestScopes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo = self.root / "skills"
        for path in (self.repo / ".state" / "one", self.repo / ".worktrees" / "two", self.root / "skills-other", self.root / "other"):
            path.mkdir(parents=True)
        (self.repo / "link").symlink_to(self.root / "other")
        (self.root / "inbound").symlink_to(self.repo / ".state" / "one")

    def allowed(self, scope: str, cwd: str) -> bool:
        return rule_match.rule_allows(rule_of("^make$", scope, later()), ask_in("make", cwd), "", time.time())

    def test_a_repo_scope_reaches_every_clone_and_checkout_of_the_repository_and_no_other(self):
        scope = f"repo:{self.repo}"
        for cwd, allowed in ((self.repo, True), (self.repo / ".state" / "one", True), (self.repo / ".worktrees" / "two", True), (self.root / "skills-other", False), (self.root / "other", False)):
            with self.subTest(cwd=cwd):
                self.assertEqual(self.allowed(scope, str(cwd)), allowed)

    def test_dot_dot_and_links_resolve_before_the_scope_is_compared(self):
        scope = f"repo:{self.repo}"
        self.assertFalse(self.allowed(scope, f"{self.repo}/../other"))
        self.assertTrue(self.allowed(scope, f"{self.repo}/.state/../.worktrees/two"))
        self.assertFalse(self.allowed(scope, str(self.repo / "link")))
        self.assertTrue(self.allowed(scope, str(self.root / "inbound")))

    def test_the_file_system_is_asked_only_where_the_answer_depends_on_it(self):
        inbound = str(self.root / "inbound")
        for scope, allowed, asked in (("*", True, 0), ("global:", True, 0), (f"{self.root}/other*", False, 0), (f"{self.root}/in*", False, 1), (f"repo:{self.repo}", True, 1), ("repo:relative", False, 0)):
            with self.subTest(scope=scope), mock.patch.object(rule_scopes.os.path, "realpath", side_effect=os.path.realpath) as real:
                self.assertEqual((rule_scopes.allows(scope, inbound), real.call_count), (allowed, asked))

    def test_a_directory_scope_is_that_directory_alone_and_a_worktree_scope_it_and_below(self):
        one = self.repo / ".state" / "one"
        self.assertTrue(self.allowed(f"directory:{one}", str(one)))
        self.assertFalse(self.allowed(f"directory:{self.repo}", str(one)))
        self.assertTrue(self.allowed(f"worktree:{one}", str(one / "sub")))
        self.assertFalse(self.allowed(f"worktree:{one}", str(self.repo / ".worktrees" / "two")))

    def test_a_wildcard_never_crosses_a_slash(self):
        self.assertTrue(self.allowed(f"directory:{self.root}/*", str(self.root / "other")))
        self.assertFalse(self.allowed(f"directory:{self.root}/*", str(self.repo / ".state" / "one")))
        self.assertFalse(self.allowed(f"worktree:{self.root}/*/one", str(self.repo / ".state" / "one")))
        self.assertTrue(self.allowed(f"worktree:{self.root}/*/.state/one", str(self.repo / ".state" / "one")))

    def test_global_names_no_path_and_reaches_every_absolute_directory_only(self):
        self.assertTrue(self.allowed(EVERYWHERE, str(self.root / "other")))
        self.assertFalse(self.allowed(EVERYWHERE, "repo"))
        self.assertFalse(self.allowed(EVERYWHERE, ""))

    def test_the_old_glob_form_must_match_the_directory_as_written_and_its_real_path(self):
        scope = f"{self.repo}*"
        self.assertTrue(self.allowed(scope, str(self.repo / ".state" / "one")))
        self.assertFalse(self.allowed(scope, f"{self.repo}/../other"))
        self.assertFalse(self.allowed(scope, str(self.repo / "link")))

    def test_a_malformed_typed_scope_or_one_on_another_kind_is_refused_when_signed(self):
        now = time.time()
        for scope in ("repo:relative", "repo:/a/../b", "repo:/a//b", "repo:/a/", "repo:", "global:/x"):
            with self.subTest(scope=scope), self.assertRaisesRegex(signing.Refused, "scope"):
                signing.checked_rule(rule_of(ANY, scope, later()), now)
        review = signing.rule_payload("0123456789abcdef", ["review"], "", "*", "repo:/a", later())
        with self.assertRaisesRegex(signing.Refused, "only an ask rule"):
            signing.checked_rule(review, now)
        self.assertEqual(signing.checked_rule(rule_of(ANY, "repo:/a/b", later()), now)["scope"], "repo:/a/b")

    def test_the_offered_scopes_are_glob_escaped_so_a_folder_with_glob_characters_names_itself_only(self):
        folder, twin = self.root / "a[1]", self.root / "a1"
        for path in (folder, folder / ".state" / "one", twin / ".state" / "one"):
            (path / ".git").mkdir(parents=True)
        cwd = folder / ".state" / "one"
        scopes = offered(cwd, rule_scopes.repo_root(str(cwd)))
        self.assertEqual(list(scopes), list(rule_scopes.KINDS))
        for kind in ("directory", "worktree", "repo"):
            with self.subTest(kind=kind):
                self.assertTrue(self.allowed(scopes[kind], str(cwd)))
                self.assertFalse(self.allowed(scopes[kind], str(twin / ".state" / "one")))
        self.assertTrue(self.allowed(scopes["repo"], str(folder)))
        self.assertTrue(self.allowed(f"repo:{folder}", str(twin / ".state" / "one")))

    def test_the_repository_scopes_reach_past_the_directory_only_for_a_repository_the_hook_found(self):
        home = self.root / "home"
        cwd = home / ".state" / "one"
        (cwd / ".git").mkdir(parents=True)
        self.assertEqual(rule_scopes.repo_root(str(cwd)), "")
        for repo in (rule_scopes.repo_root(str(cwd)), str(self.repo)):
            with self.subTest(repo=repo):
                narrow = offered(cwd, repo)
                self.assertTrue(self.allowed(narrow["repo"], str(cwd)))
                self.assertFalse(self.allowed(narrow["repo"], str(home)))
                self.assertFalse(self.allowed(narrow["worktree"], str(home / ".worktrees" / "two")))
        (home / ".git").mkdir()
        self.assertEqual(rule_scopes.repo_root(str(cwd)), str(home))
        self.assertTrue(self.allowed(offered(cwd, str(home))["repo"], str(home)))

    def test_the_sentence_of_each_offered_scope_names_its_full_path(self):
        cwd = self.repo / ".state" / "one"
        for path in (self.repo, cwd):
            (path / ".git").mkdir()
        sentences = {kind: rule_scopes.described(scope) for kind, scope in offered(cwd, rule_scopes.repo_root(str(cwd))).items()}
        self.assertEqual(sentences, {"directory": f"in {cwd} only", "worktree": f"in {cwd} and every folder below", "repo": f"in {self.repo} and every folder below", "global": "in every directory"})


class TestTypedRulesVerify(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.trust = verifier.Trust(approvers=base / "approvers.json", replay=base / "replay.json", origin=ORIGIN)
        self.signer = key(-7, "main")
        self.signer.pin(self.trust.approvers, ORIGIN)
        self.now = time.time()
        self.rule = rule_of("^make$", "repo:/repo", int(self.now) + 3600)
        self.proof = self.signer.proof(self.rule, ORIGIN)

    def rules(self, *patterns: tuple[str, str, int]) -> dict:
        return {verifier.RULES_KEY: [self.signer.proof(rule_of(pattern, scope, expires), ORIGIN) for pattern, scope, expires in patterns]}

    def test_the_signature_covers_the_scope_kind_its_path_and_the_expiry(self):
        item = ask_in("make", "/repo/.state/one")
        verifier.check(self.proof, item, "", self.trust, self.now)
        for name, changed in (("kind", {**self.rule, "scope": EVERYWHERE}), ("path", {**self.rule, "scope": "repo:/"}), ("expiry", {**self.rule, "expires": signing.NEVER})):
            with self.subTest(name=name), self.assertRaisesRegex(signing.Refused, "challenge"):
                verifier.check({"payload": changed, "assertion": self.proof["assertion"]}, item, "", self.trust, self.now)

    def test_the_hooks_check_refuses_a_chain_whose_second_segment_the_rule_does_not_allow(self):
        verifier.check(self.proof, ask_in("make; make", "/repo"), "", self.trust, self.now)
        with self.assertRaisesRegex(signing.Refused, "does not match"):
            verifier.check(self.proof, ask_in("make; rm x", "/repo"), "", self.trust, self.now)

    def test_the_hooks_check_decides_through_rules_problem(self):
        with mock.patch.object(verifier, "rules_problem", return_value="planted"), self.assertRaisesRegex(signing.Refused, "planted"):
            verifier.check(self.proof, ask_in("make", "/repo"), "", self.trust, self.now)

    def test_a_grant_resting_on_two_signed_rules_holds_and_fails_with_either_missing_out_of_scope_expired_or_altered(self):
        item, expires = ask_in("git log | head -5", "/repo"), int(self.now) + 3600
        log, head = ("^git log$", "repo:/repo", expires), ("^head -[0-9]+$", "repo:/repo", expires)
        verifier.check(self.rules(log, head), item, "", self.trust, self.now)
        for name, proof, reason in (
            ("missing", self.rules(log), "no pattern matches `head -5`"),
            ("out of scope", self.rules(log, ("^head -[0-9]+$", "repo:/elsewhere", expires)), "no pattern matches `head -5`"),
            ("expired", self.rules(log, ("^head -[0-9]+$", "repo:/repo", int(self.now) + 5)), "expired"),
            ("too many", self.rules(*[log] * (verifier.RULES_LIMIT + 1)), "no signature"),
        ):
            with self.subTest(name=name), self.assertRaisesRegex(signing.Refused, reason):
                verifier.check(proof, item, "", self.trust, self.now + 10)
        altered = self.rules(log, head)
        altered[verifier.RULES_KEY][1] = {**altered[verifier.RULES_KEY][1], "payload": rule_of("^.*$", "repo:/repo", expires)}
        with self.assertRaisesRegex(signing.Refused, "challenge"):
            verifier.check(altered, item, "", self.trust, self.now)
        with self.assertRaisesRegex(signing.Refused, "never under a rule"):
            verifier.check_approved(self.rules(log, head), item, "", self.trust, self.now)


if __name__ == "__main__":
    unittest.main()
