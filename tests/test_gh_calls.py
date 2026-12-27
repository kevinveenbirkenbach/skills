from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

from hub_case import HubCase
from hub_support import HOOK, HOOK_ONCE, signing
from kvb_orchestrator import batches, readonly
from kvb_orchestrator.signed import gh_calls as hub_gh_calls
from test_rule_segments import anywhere, problem

gh_calls = importlib.import_module("gh_calls")
permission_hook = importlib.import_module("permission_hook")
signing_env = importlib.import_module("signing_env")

AGENTS_DIR = next(iter(signing_env.FIXED_VALUES["GH_CONFIG_DIR"]))
API = "gh api -X GET repos/x/y"
VIEW = "gh pr view 12 --json title"
WIDE = ("^gh [^-\\s'\"][^\\s'\"]*(?: [^\\s'\"]+)* --jq '[^']*'$", "^gh [^-\\s'\"][^\\s'\"]* '[^']*' --jq '[^']*'$")
READS_THE_ANSWER = (
    ".", ".title", ".env", '."env"', '.["env"]', ".a.env.b?", "..|.env?", "{env}", "{a: 1, env, input: .b, end: .c}", "{env: .x, debug: [.y]}", '"env $ENV input # no comment"', '"a \\"env\\" b"',
    '[.[] | select(.state == "OPEN" and (.isDraft | not)) | {number, title, by: .author.login}] | sort_by(.number) | reverse', '.[] | "#\\(.number) \\(.title | gsub("\\n"; " ") | .[0:80])"',
    ".jobs | map(select(.conclusion != null)) | group_by(.name) | map({key: .[0].name, value: length}) | from_entries", "reduce .[] as $x (0; . + $x.a) | tostring | @base64",
    "if .a then {b: 1, env} elif .c then [2, 3] else null end", ".[] as {env: $x, b: [$y]} | [$x, $y] | @tsv", ".a // \"none\" | ltrimstr(\"x\") | test(\"^[a-z]+$\"; \"i\")", "[.[] | .a] | add / length * 100 | floor",
)
READS_MORE = (
    ("env", "env"), ("env.GH_TOKEN", "env"), ("$ENV.PATH", "$ENV"), ("$ENV", "$ENV"), ("(env)", "env"), ("env|keys", "env"), ("[env][]", "env"), (". as $x|env", "env"), ('getpath(["x"])|env', "env"),
    ('"\\(env.X)"', "env"), ('"a \\("b \\($ENV.X)") c"', "$ENV"), ('@base64 "\\(env)"', "env"), ('{"a": env}', "env"), ("{(env|keys[0]): 1}", "env"), ("{a: 1 | env}", "env"), ("{a: (1, env)}", "env"),
    ("{a: [1, env]}", "env"), ("{a: if .b then 1, env, 2 else 3 end}", "env"), ("[{a: 1}, env]", "env"), ("{a: 1}, env", "env"), ("..env", "env"), (". env", "env"), (".a.b env", "env"), ("map(env)", "env"),
    ("\u00a0env", "\u00a0"), (".|\x1cenv", "\x1c"), ("\u2028env", "\u2028"),
    (". # env", "#"), (". #\n|env", "#"), (".\n|\nenv", "env"), ("$__loc__", "$__loc__"), ("$__prog_args", "$__prog_args"), ("$ ENV", "$"), ("input", "input"), ("[inputs]", "inputs"),
    ("input_filename", "input_filename"), ("input_line_number", "input_line_number"), ("debug", "debug"), ("stderr", "stderr"), ("halt_error", "halt_error"), ("halt", "halt"), ('include "x"; .', "include"),
    ('import "x" as x; .', "import"), ('"x"|modulemeta', "modulemeta"), ("get_search_list", "get_search_list"), ("def map(f): env; map(.)", "def"), ("localtime", "localtime"), ("map::env", "env"),
    ('"a', '"'), ("(.a", "("), (".a)", ")"), ("[.a}", "}"), ("{a: 1", "{"), ("if .a then 1", "if"), (".a end", "end"), ('"\\(.a"', '"'), ("'env'", "'"), ("\u00e9nv", "\u00e9"),
)
READS = (
    f"{API} --jq '.[].number'", f"{API} --jq .number", f"{API} -q .number", f"{API} --jq=.env", f"{API} --paginate --slurp -f state=all -F per_page=100",
    f"{API} -f q=foo+repo:x/y", "gh api --method=GET /repos/x/y", "gh api -XGET search/code -f q=a", f"{API} -H 'Accept: application/vnd.github.raw+json'", f"{API} --header=accept:application/vnd.github.v3.diff",
    f"{API} --cache 60s --silent", f"{API} -i", VIEW, f"{VIEW} -R x/y -c", "gh pr view https://github.com/x/y/pull/12", "gh issue list --repo=x/y --state open --limit 5 --search 'is:open label:env'",
    "gh run list -L 5 -b main --workflow ci.yml", "gh run view 12 --job 3 --log-failed", "gh pr list --head fix/x --author me --json number --jq '.[]|{number, env}'",
)
REFUSED = (
    (f"{API} --jq env", "`env`"), (f"{API} --jq '$ENV.X'", "`$ENV`"), (f'{API} --jq "env.X"', "`env`"), (f"{API} -q 'env|keys'", "`env`"), (f"{API} -qenv.X", "glues"), (f"{API} -q'env.X'", "glues"), (f"{API} -q=env", "glues"),
    (f"{API} --jq=env.X", "`env`"), (f"{API} '--jq' env", "`env`"), (f"{API} --jq .a --jq env", "`env`"), (f"{API} -f --jq env", "`env`"), (f"{API} -iq env", "glues"), ("gh pr view 12 -cq env", "glues"),
    ("gh secret list -uq env", "glues"), ("gh pr status -cR example.org/x/y --jq .a", "glues"),
    (f"{VIEW} --jq '{{a: if .b then 1, env, 2 else 3 end}}'", "`env`"),
    ("gh api -X GET https://example.org/x", "another host"), ("gh api -X GET 'https://example.org/x'", "another host"), ('gh api -X GET "HTTPS://example.org/x"', "another host"),
    ("gh api -X GET https://github.com/x", "another host"), ("gh api -X GET //example.org/x", "another host"), (f"{API} --hostname example.org", "another host"), (f"{API} --hostname=example.org", "another host"),
    (f"{API} --cache -f https://example.org/x", "another host"), ("gh pr view https://example.org/x/y/pull/1", "another host"), ("gh pr view https://github.com@example.org/x/y/pull/1", "another host"),
    ("gh pr view 1 -R example.org/x/y", "another host"), ("gh issue list --repo=example.org/x/y", "another host"), ("gh run view 1 -Rexample.org/x/y", "glues"), ("gh pr view 1 -R https://example.org/x/y", "another host"),
    ("gh repo view example.org/x/y --json name", "another host"), ("gh repo view intranet/x/y --json name", "another host"), ("gh repo view git@example.org:x/y.git", "another host"), ("gh label clone example.org:1/x/y", "another host"),
    ("gh auth status -h example.org", "another host"),
    (f"{API} -F a=@file", "from a file"), (f"{API} -f a=@file", "from a file"), (f"{API} -F 'a=@-'", "from a file"), (f'{API} -F "a[]=@file"', "from a file"), (f"{API} -Fa=@file", "glues"),
    (f"{API} -F=a=@file", "glues"), (f"{API} --field a=@file", "from a file"), (f"{API} --field=a=@file", "from a file"), (f"{API} --raw-field a=@file", "from a file"),
    (f"{API} --input file", "`--input`"), (f"{API} --input=file", "`--input`"), (f"{API} --input -", "`--input`"), (f"{API} -H X-Own:1", "header of its own"), (f"{API} -HX-Own:1", "glues"),
    (f"{API} --header 'Authorization: x'", "header of its own"), (f"{API} -H 'Accept: text/html'", "header of its own"), (f"{API} -X POST", "another method"), (f"{API} --method=DELETE", "another method"),
    (f"{API} --output file", "`--output`"), (f"{API} --template '{{{{.}}}}'", "`--template`"), (f"{API} --verbose", "`--verbose`"), (f"{VIEW} --web", "`--web`"), (f"{API} --later-option", "`--later-option`"), (f"{API} -- x", "`--`"),
)
RELEASE = "gh release view v1 --json body"
GLOBBED = {
    f"{RELEASE} --jq*": "--jq=env", f"{RELEASE} --host*": "--hostname=example.org", f"{RELEASE} --met*": "--method=DELETE", f"{RELEASE} ?-jq=env": "--jq=env", f"{RELEASE} [-]-jq=env": "--jq=env", f'{RELEASE} "-"-jq*': "--jq=env",
    f"{RELEASE} *": "--jq=env", f"{API} --jq .*": ".|env", f"{API} -q add*": "add|env", f"{API} --jq .[0]": ".0", "gh api repos/x/y/issues -f a=*": "a=@secret", "gh api repos/x/y/issues -F b/c*": "b/c=@secret",
    "gh api graphql -f query=*": "query=mutation { x }", "gh api graph* -f a=1": "graphql", "gh api repos/../g* -f a=1": "repos/../graphql", "gh a[p]i user": "api", "gh repo view g*/r.git": "git@example.org:o/r.git",
}
AS_WRITTEN = (
    f"{API}/actions/runs?per_page=5", "gh api /repos/x/y/pulls?state=open --jq '.[0]'", "gh api repos/x/y/contents/.github/ci.yml?ref=main", "gh api repos/x/y/issues -f labels[]=bug", f"{API} --jq .[].name", "gh release upload v1 dist/*.tar.gz",
    "gh pr comment 12 --body why\\?", "gh pr comment 12 --body '*'", 'gh pr comment 12 --body "[x] *"',
)
RESOLVE = 'resolveReviewThread(input: {threadId: "x"}) { thread { id isResolved } }'
DELETE = 'deleteRef(input: {refId: "y"}) { clientMutationId }'
QUERIES = (
    "query { viewer { login } }", "{ viewer { login } }", 'query($n: Int!) { repository(owner: "x", name: "y") { pullRequest(number: $n) { title } } }', f"mutation {{ {RESOLVE} }}",
    "mutation($id: ID!) { resolveReviewThread(input: {threadId: $id}) { thread { isResolved } } }", "mutation R($id:ID!){resolveReviewThread(input:{threadId:$id}){thread{id}}}",
    'mutation { a: resolveReviewThread(input: {threadId: "x", clientMutationId: "c"}) { clientMutationId, thread { resolvedBy { login } } } }',
)
MUTATIONS = (
    f"mutation {{ {DELETE} }}", f"mutation {{ {RESOLVE} {DELETE} }}", f"mutation {{ {RESOLVE} b: {RESOLVE} }}", f"mutation {{ {RESOLVE} other {{ id }} }}", f"#\nmutation {{ {DELETE} }}", f"mutation {{ {RESOLVE} }} mutation B {{ {DELETE} }}",
    f"mutation {{ {RESOLVE} }} mutation B {{ other {{ id }} }}", f"query A {{ viewer {{ login }} }} mutation B {{ {DELETE} }}", f"mutation {{ ...F }} fragment F on Mutation {{ {DELETE} }}", f"mutation @x {{ {RESOLVE} }}",
)
GRAPHQL = (
    ("gh api graphql -f query='mutation { x }'", "a GraphQL mutation"), ("gh api graphql --raw-field='query=mutation { x }'", "a GraphQL mutation"), ("gh api --paginate graphql -F n=1 -f 'query[]=mutation { x }'", "a GraphQL mutation"),
    ("gh api graphql --input body.json", "from a file"), ("gh api graphql --input=-", "from a file"), ("gh api graphql -F query=@q.graphql", "from a file"), ("gh api --silent graphql --field=query=@-", "from a file"), ("gh api --template -f graphql --input b", "from a file"),
    *((f"gh api {address} -f query=x", "address in a form of its own") for address in ("/graphql", "'graphql?query=x'", "%67raphql", "x/../graphql", "x/%2e%2e/GraphQL", "'{branch}'", ":owner", "--template -f 'graphql?a=1'")),
)
REST = (
    "gh api repos/x/graphql/issues --input body.json", "gh api 'repos/{owner}/{repo}/issues' --input body.json -H 'Accept: application/vnd.github+json'", "gh api repos/x/y/issues -f title='mutation testing' -F query=@body.md", "gh api -X PATCH /repos/:owner/:repo --input body.json",
)


def answered(program: str) -> str:
    return gh_calls.unlisted(program)


def called(command: str) -> str:
    return problem([anywhere("^.*$")], command) or ""


class TestJqWords(unittest.TestCase):
    def test_a_filter_that_reads_only_the_answer_holds_no_other_word(self):
        self.assertEqual({program: answered(program) for program in READS_THE_ANSWER}, dict.fromkeys(READS_THE_ANSWER, ""))

    def test_a_filter_that_reads_the_environment_an_input_or_a_file_names_its_first_such_word(self):
        self.assertEqual({program: answered(program) for program, _ in READS_MORE}, dict(READS_MORE))


class TestGhCalls(unittest.TestCase):
    def test_a_rule_that_allows_everything_allows_the_calls_that_only_read(self):
        self.assertEqual({command: called(command) for command in READS}, dict.fromkeys(READS, ""))

    def test_the_same_rule_allows_no_call_that_reads_more_or_asks_another_host_and_names_what_stops_it(self):
        for command, words in REFUSED:
            with self.subTest(command=command):
                said = called(command)
                self.assertIn("the gh call", said)
                self.assertIn(words, said)

    def test_negative_control_without_the_check_the_same_rule_allows_every_one_of_them(self):
        with unittest.mock.patch.object(gh_calls, "problem", lambda words: ""):
            self.assertEqual([command for command, _ in REFUSED if called(command)], [])

    def test_a_wide_rule_signed_before_the_check_loses_the_environment_and_other_hosts_and_keeps_its_reads(self):
        rules = [anywhere(pattern) for pattern in WIDE]
        for command in ("gh pr view 12 --repo x/y --json title --jq '.env'", "gh api 'repos/x/y/pulls?state=all' --jq '.[].number'", "gh repo view x/y --json name --jq .name"):
            with self.subTest(command=command):
                self.assertIsNone(problem([*rules, anywhere("^gh repo view .*$")], command))
        for command in ("gh release view v1 --json body --jq 'env.GH_TOKEN'", "gh api 'https://example.org/x' --jq '.a'", "gh pr checks 12 --repo example.org/x/y --jq '.a'", "gh repo view example.org/x/y --jq '.a'"):
            with self.subTest(command=command):
                self.assertIn("the gh call", problem(rules, command))

    def test_a_write_call_of_a_rule_of_its_own_keeps_the_options_a_reading_call_may_not_hold(self):
        for command in (
            "gh api -X POST repos/x/y/issues --input body.json", "gh api repos/x/y/issues -F body=@body.md", "gh pr create --title 'see https://example.org' --body-file body.md --web", "gh pr merge 12 --squash",
            "gh pr create --head feature/x/y --base main", "gh release upload v1 dist/a/b.tar.gz", "gh repo view x/y --json name", "gh pr comment 12 -R x/y --body-file body.md",
        ):
            with self.subTest(command=command):
                self.assertEqual(called(command), "")

    def test_a_gh_call_behind_a_launcher_or_a_path_is_read_and_a_line_that_only_names_gh_is_not_stopped(self):
        for command in (f"timeout 9 {API} --jq env", f"nice -n 5 {API} --jq env", f"/usr/bin/{API} --jq env", f"env LANG=C {API} --jq env", f"ls && {API} --jq env"):
            with self.subTest(command=command):
                self.assertIn("`env`", called(command.replace("env LANG=C ", "")))
        self.assertIn("`env`", problem([{**anywhere("^.*$"), signing.ENV: {"LANG": "C"}}], f"env LANG=C {API} --jq env"))
        self.assertEqual((called("grep -rn gh docs"), called("ls gh")), ("", ""))

    def test_a_glob_that_a_planted_file_turns_into_an_option_a_program_a_field_or_an_address_stops_the_call(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in GLOBBED.values():
                (Path(tmp) / name).parent.mkdir(parents=True, exist_ok=True)
                (Path(tmp) / name).touch()
            for command, name in GLOBBED.items():
                with self.subTest(command=command):
                    passed = subprocess.run(["bash", "-c", f"printf '%s\\n' {command}"], cwd=tmp, capture_output=True, text=True, check=True).stdout.splitlines()
                    self.assertIn(name, passed)
                    self.assertIn("which bash may replace by the name of a file", called(command))
        for command in (f"{RELEASE} {{--jq=env,x}}", f"{RELEASE} --{{jq,q}}=env", f"{RELEASE} -{{-jq=env,}}"):
            with self.subTest(command=command):
                self.assertIn("brace expansion", called(command))
        self.assertIn("which bash may replace", called("gh api repos/.?/graphql"))

    def test_a_quoted_glob_a_bracket_without_its_pair_and_a_glob_behind_a_settled_folder_stay_allowed(self):
        self.assertEqual({command: called(command) for command in AS_WRITTEN}, dict.fromkeys(AS_WRITTEN, ""))

    def test_a_graphql_call_runs_queries_and_a_single_resolve_and_no_other_mutation(self):
        asked = lambda text: gh_calls.problem(("api", "graphql", "-F", "n=1", "-f", f"query={text}"))
        self.assertEqual({text: asked(text) for text in QUERIES}, dict.fromkeys(QUERIES, ""))
        self.assertEqual({text for text in MUTATIONS if "a GraphQL mutation" not in asked(text)}, set())

    def test_a_graphql_call_with_a_hidden_query_or_address_is_stopped_and_a_rest_call_keeps_its_body(self):
        for command, words in (*GRAPHQL, ("gh -f 'query=mutation { x }' api graphql", "starts with an option")):
            with self.subTest(command=command):
                self.assertIn(words, called(command))
        self.assertEqual({command: called(command) for command in REST}, dict.fromkeys(REST, ""))

    def test_negative_control_without_the_two_checks_the_same_rule_allows_every_glob_and_graphql_call(self):
        with unittest.mock.patch.object(gh_calls, "expanding", lambda words, written: ""), unittest.mock.patch.object(gh_calls, "graphql_problem", lambda split: ""):
            self.assertEqual([command for command in (*GLOBBED, *dict(GRAPHQL)) if called(command)], [])

    def test_another_github_host_in_front_of_the_call_stays_uncovered(self):
        for command in (f"GH_HOST=example.org {API}", f"env GH_HOST=example.org {API}", f"export GH_HOST=example.org && {API}"):
            with self.subTest(command=command):
                self.assertIsNotNone(problem([{**anywhere("^.*$"), signing.ENV: {"GH_HOST": "*"}}], command))


class TestReadOnlyForms(unittest.TestCase):
    def forms(self, command: str) -> list[str]:
        return [entry["id"] for entry in readonly.matching(readonly.DEFAULTS, "Bash", command)]

    def test_the_two_gh_forms_offer_themselves_for_no_call_the_check_stops(self):
        self.assertEqual({command: self.forms(command) for command, _ in REFUSED}, {command: [] for command, _ in REFUSED})
        self.assertEqual((self.forms(f'{API} --paginate --jq ".[].env"'), self.forms(f"{VIEW} -R x/y -q .title")), (["gh-api-get"], ["gh-view-list"]))

    def test_negative_control_their_patterns_alone_would_offer_the_environment_and_another_host(self):
        with unittest.mock.patch.object(hub_gh_calls, "problem", lambda words: ""):
            found = {command: self.forms(command) for command in (f'{API} --jq "env.X"', f"{API} -qenv.X", f"{API} --hostname example.org", f"{API} -HX-Own:1", f"{VIEW} -q 'env'", "gh pr view 1 -R example.org/x/y")}
        self.assertEqual(list(found.values()), [["gh-api-get"]] * 4 + [["gh-view-list"]] * 2)

    def test_a_call_outside_the_sandbox_fits_no_form_and_no_rule(self):
        inside, outside = (permission_hook.summary("Bash", {"command": API, "description": "Read", **more}) for more in ({}, {"dangerouslyDisableSandbox": True}))
        self.assertEqual((self.forms(inside), self.forms(outside)), (["gh-api-get"], []))
        self.assertEqual((called(inside), called(outside) == ""), ("", False))


class TestHubGhLogin(HubCase):
    def hooked(self, tool_input: dict, env: dict[str, str]) -> subprocess.Popen:
        trust = ["--approvers", str(self.approvers), "--replay", str(self.replay / "hook.json")]
        inherited = {name: value for name, value in os.environ.items() if name not in (gh_calls.LOGIN_FOLDER, *gh_calls.LOGIN_TOKENS)}
        process = subprocess.Popen([sys.executable, str(HOOK_ONCE), str(self.masking), "--port", str(self.port), "--timeout", "4", *trust], env={**inherited, **env}, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.stderr.close)
        process.stdin.write(json.dumps({**HOOK, "tool_input": tool_input}))
        process.stdin.close()
        return process

    def test_a_signed_read_only_form_answers_only_for_a_call_in_the_sandbox_with_the_login_of_the_agents(self):
        pattern = next(entry["pattern"] for entry in readonly.DEFAULTS if entry["id"] == "gh-api-get")
        self.claim("s1", "Skills")
        self.signed_rule(self.pin(), {"kind": "ask", "tool": "Bash", "pattern": pattern, "scope": "*", "expires": time.time() + 3600, "syntax": "regex"})
        agents = {gh_calls.LOGIN_FOLDER: AGENTS_DIR}
        cases = {
            "agents": ({"command": f"{API}/1"}, agents), "no folder": ({"command": f"{API}/2"}, {}), "other folder": ({"command": f"{API}/3"}, {gh_calls.LOGIN_FOLDER: "/home/op/.config/gh"}),
            "token": ({"command": f"{API}/4"}, {**agents, "GH_TOKEN": "planted"}), "no sandbox": ({"command": f"{API}/5", "dangerouslyDisableSandbox": True}, agents),
            "own prefix": ({"command": f"env GH_CONFIG_DIR=/home/op/.config/gh {API}/6"}, agents), "own prefix and token": ({"command": f"env GH_CONFIG_DIR={AGENTS_DIR} {API}/7"}, {"GITHUB_TOKEN": "planted"}),
        }
        with unittest.mock.patch.object(batches, "UNDO", 0.05):
            running = {name: self.hooked(*case) for name, case in cases.items()}
            found = {name: process.wait(60) or process.stdout.read() for name, process in running.items()}
        self.assertEqual(json.loads(found.pop("agents"))["hookSpecificOutput"]["decision"]["behavior"], "allow")
        self.assertEqual(found, dict.fromkeys(found, ""))
        raws = {row["command"]: row["raw"] for row in self.httpd.hub.asks.listed()}
        self.assertEqual([raws[permission_hook.summary("Bash", case[0])] for case in cases.values()], [False, True, True, True, True, False, True])


if __name__ == "__main__":
    unittest.main()
