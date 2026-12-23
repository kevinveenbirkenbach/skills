"""Run the scripts of the six GitHub skills as a cloud session has them: no laptop beside them, an empty HOME, a shallow clone, a gh that answers REST only."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import jinja2

SKILLS = Path(__file__).resolve().parents[2] / "skills"
SIX = ("kvb-git-pr-create", "kvb-git-pr-label", "kvb-git-issue-solve", "kvb-git-issue-close", "kvb-git-hotfix", "kvb-git-merge-fix")
GH = """#!{python}
import json, sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

here, args = Path({root!r}), sys.argv[1:]
with (here / "gh.log").open("a", encoding="utf-8") as log:
    log.write(json.dumps(args) + "\\n")
if args[0] != "api":
    sys.exit("HTTP 403: GitHub GraphQL is not available from Claude Code sessions; use the REST API")
asked, forge = urlsplit(args[-1]), json.loads((here / "forge.json").read_text(encoding="utf-8"))
key = asked.path + (" diff" if "Accept: application/vnd.github.diff" in args else "")
if key not in forge:
    sys.exit("gh: Not Found (HTTP 404)")
answer, query = forge[key], parse_qs(asked.query)
if isinstance(answer, list):
    size, page = int(query.get("per_page", ["30"])[0]), int(query.get("page", ["1"])[0])
    answer = answer[size * (page - 1) : size * page]
print(answer if isinstance(answer, str) else json.dumps(answer))
"""
DEPLOY = "set -e\nrsync site/ host:/srv/site\nsystemctl reload web\necho deployed\n"
SCORE = "--fix 95 --break 2 --efficiency - --speed - --security 100"


def pull(number: int, **extra: object) -> dict:
    return {"number": number, "body": "", "commits": 0, "head": {"ref": f"cloud/topic-{number}x", "sha": f"{number:040x}"}, **extra}


class CloudCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home, self.skills, self.origin, self.repo = (self.root / name for name in ("home", "skills", "github.com/me/demo.git", "repo"))
        self.home.mkdir()
        for name in SIX:
            shutil.copytree(SKILLS / name, self.skills / name, ignore=shutil.ignore_patterns("__pycache__"))
        self.stand_in("bin/gh", GH)
        self.env = {
            "PATH": f"{self.root / 'bin'}:/usr/bin:/bin", "HOME": str(self.home), "CLAUDE_CODE_REMOTE": "true", "GIT_CONFIG_NOSYSTEM": "1",
            "AWARE_DB": str(self.root / "aware.sqlite3"), "LC_ALL": "C.UTF-8", "PYTHONIOENCODING": "utf-8:surrogateescape", "PYTHONPATH": str(Path(jinja2.__file__).parents[1]),
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org",
        }
        self.forge({})
        self.seeded()

    def stand_in(self, relative: str, text: str) -> None:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text.format(python=sys.executable, root=str(self.root)), encoding="utf-8")
        path.chmod(0o755)

    def forge(self, answers: dict) -> None:
        (self.root / "forge.json").write_text(json.dumps(answers), encoding="utf-8")

    def git(self, repo: Path, *args: str) -> str:
        done = subprocess.run(["git", *args], cwd=repo, env=self.env, capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def commit(self, repo: Path, files: dict[str, str], message: str) -> str:
        for name, text in files.items():
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text(text, encoding="utf-8")
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-q", "--allow-empty", "-m", message)
        return self.git(repo, "rev-parse", "HEAD")

    def seeded(self) -> None:
        self.git(self.root, "init", "-q", "--bare", "-b", "main", str(self.origin))
        self.seed = self.root / "seed"
        self.git(self.root, "clone", "-q", str(self.origin), str(self.seed))
        self.git(self.seed, "switch", "-q", "-c", "main")
        self.old = self.commit(self.seed, {"src/port_probe.py": "PORT = 1\n"}, "fix: port\n\nFixes #131")
        self.start = self.commit(self.seed, {"tests/test_port_probe.py": "def test_open_port():\n    assert False\n"}, "test: probe")
        self.git(self.seed, "push", "-q", "origin", "main")
        self.git(self.seed, "switch", "-q", "-c", "side")
        self.fix = self.commit(self.seed, {"src/retry.py": "RETRY_LIMIT = 3\n"}, "fix: retry the upload")
        self.git(self.seed, "push", "-q", "origin", "side")
        self.git(self.seed, "switch", "-q", "main")
        self.git(self.root, "clone", "-q", "--depth", "1", f"file://{self.origin}", str(self.repo))
        self.git(self.repo, "switch", "-q", "-c", "cloud/topic")

    def base_moves_on(self) -> str:
        repaired = self.commit(self.seed, {"tests/test_port_probe.py": "def test_open_port():\n    assert True\n"}, "fix(tests): wait for the port")
        self.commit(self.seed, {"docs/other.md": "words\n"}, "docs: words")
        self.git(self.seed, "push", "-q", "origin", "main")
        return repaired

    def run_script(self, relative: str, *args: str, stdin: str = "", laptop: bool = False) -> subprocess.CompletedProcess:
        env = {key: value for key, value in self.env.items() if not (laptop and key == "CLAUDE_CODE_REMOTE")}
        return subprocess.run([sys.executable, "-B", str(self.skills / relative), *args], cwd=self.repo, env=env, input=stdin, capture_output=True, text=True, timeout=60, check=False)

    def follow(self, refused: subprocess.CompletedProcess) -> None:
        """Args:
            refused: a run that must have named a git command on stderr,
                which is run here as the agent would.
        """
        self.assertEqual((refused.returncode, refused.stdout), (2, ""), refused.stderr)
        self.git(self.repo, *shlex.split(refused.stderr[refused.stderr.index("git fetch"):])[1:])

    def gh_calls(self) -> list[list[str]]:
        log = self.root / "gh.log"
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


class TestEveryScript(CloudCase):
    def test_each_script_of_the_six_folders_ends_with_its_result_and_changes_nothing_on_github(self):
        self.git(self.repo, "fetch", "-q", "--unshallow", "origin", "+refs/heads/*:refs/remotes/origin/*")
        self.base_moves_on()
        self.git(self.repo, "fetch", "-q", "origin")
        self.forge({"repos/me/demo/pulls/5": pull(5, body="Closes #12"), "repos/me/demo/pulls/5/commits": [], "repos/me/demo/issues": [{"number": 131}], "repos/me/demo/pulls": []})
        (self.repo / "new.txt").write_text("a\n", encoding="utf-8")
        self.git(self.repo, "add", "new.txt")
        runs = {
            "kvb-git-pr-create/scripts/body.py": (["render", "--what", "W", "--why", "Y", "--score", SCORE, "--out", str(self.root / "b.md")], 0, "body: wrote"),
            "kvb-git-issue-close/scripts/issues.py": (["--repo", "me/demo", "--pull", "5"], 0, "-\t12\tclosing\tbody"),
            "kvb-git-issue-close/scripts/done.py": (["--repo", "me/demo", "--git-dir", ".", "--ref", "origin/main", "--open"], 0, f"131\tclosing\t{self.old[:10]}"),
            "kvb-git-hotfix/scripts/hotfix.py": (["pending", "--repo", "."], 2, ""),
            "kvb-git-hotfix/scripts/repairs.py": (["--line", "test_port_probe.py failed", "--base", "main"], 0, "1 of 2 newer commits"),
            "kvb-git-merge-fix/scripts/find_fix.py": (["--grep", "retry"], 0, "fix: retry the upload"),
            "kvb-git-merge-fix/scripts/aware.py": (["score"], 0, "Branch: 100 %"),
        }
        held = {str(path.relative_to(self.skills)) for name in SIX for path in (self.skills / name).rglob("*") if path.is_file() and os.access(path, os.X_OK)}
        self.assertEqual(held, set(runs))
        for script, (args, code, said) in runs.items():
            with self.subTest(script=script):
                done = self.run_script(script, *args)
                self.assertEqual(done.returncode, code, done.stderr)
                self.assertIn(said, done.stdout)
        self.assertEqual({flag for call in self.gh_calls() if call[0] == "api" for flag in call if flag in ("-X", "--method", "-f", "-F", "--input")}, set())


class TestBody(CloudCase):
    def render(self, score: str, *more: str, **where: bool) -> subprocess.CompletedProcess:
        self.out = self.root / "body.md"
        return self.run_script("kvb-git-pr-create/scripts/body.py", "render", "--repo", str(self.repo), "--what", "Adds X.", "--why", "Y broke.", "--score", score, "--closes", "12", *more, "--out", str(self.out), **where)

    def test_without_quality_the_cloud_renders_the_given_values_and_says_so(self):
        done = self.render(SCORE)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("Quality is not in this cloud session", done.stderr)
        text = self.out.read_text(encoding="utf-8")
        for part in ("| fix | 95 |", "| efficiency | - |", "Closes #12"):
            with self.subTest(part=part):
                self.assertIn(part, text)
        event = json.dumps({"tool_input": {"command": f"gh pr create --body-file {self.out}"}, "cwd": str(self.repo)})
        self.assertEqual(self.run_script("kvb-git-pr-create/scripts/body.py", "hook", stdin=event).returncode, 0)

    def test_a_value_whose_name_has_a_hyphen_is_given_too(self):
        self.assertEqual(self.render(f"{SCORE} --branch-match 'origin/x:a.py'").returncode, 0)
        self.assertIn("| branch-match | origin/x:a.py |", self.out.read_text(encoding="utf-8"))

    def test_the_laptop_still_refuses_without_quality_and_a_value_without_its_name_is_refused_everywhere(self):
        for score, laptop in ((SCORE, True), ("--fix 95 --break", False), ("95 2", False), ("", False), ("--fix=95 --break=2", False), ("--fix --break", False), ("--fix 95 --tokens don't", False)):
            with self.subTest(score=score, laptop=laptop):
                done = self.render(score, laptop=laptop)
                self.assertEqual(done.returncode, 2)
                self.assertIn("kvb-quality-score" if laptop else "--score takes", done.stderr)
                self.assertFalse(self.out.exists())

    def test_a_text_that_would_close_an_issue_the_change_does_not_solve_is_refused(self):
        for text, stray in (
            ("Reported as: crash after closes #1", "#1"), ("does not yet fix: #13", "#13"), ("see fixes other/repo#12", "other/repo#12"),
            ("Resolved https://github.com/me/demo/issues/5", "https://github.com/me/demo/issues/5"), ("fixes <https://github.com/o/r/issues/5>", "https://github.com/o/r/issues/5"),
            ("the key `` ` `` fixes #13 in `` ` `` mode", "#13"), ("a \\` fixes #13 \\` b", "#13"), ("_Fixes #13_", "#13"), ("**Fixes** \\#13", "#13"), ("fixes [#13](x)", "#13"), ("Closes GH-13", "GH-13"),
            ("runs `make\ntest` fixes #13 `now`", "#13"), ("- a ` b\n- fixes #13 ` c", "#13"), ("a ` b\n\nfixes #13 ` c", "#13"), ("- target `foo'\n- runs `make\ntest` fixes #13 `now`", "#13"), ("```\na\n```\nfixes #13", "#13"),
            ("`git push\n<branch>` fixes #13 and `make`", "#13"), ("a `foo' b\n> fixes #13, see `bar'", "#13"), ("# a `foo\nfixes #13, see `bar", "#13"), ("`a\r\n\r\nfixes #13 `", "#13"), ("`v\n2024. b` fixes #13 `c`", "#13"),
            ("- target `foo'\n- the words `fixes #1` stand", ""), ("fixes `the` #1", ""), ("runs `make\ntest` and `fixes #13`", ""),
            ("this fixes #12", ""), ("fixes `#1`, not #2", ""), ("the words `fixes #1` stand there", ""), ("the words ``fix ` closes #1`` stand there", ""),
        ):
            with self.subTest(text=text):
                done = self.render(SCORE, "--what", "No rule for target `foo'", "--open", text)
                self.assertEqual((done.returncode, self.out.exists()), (2, False) if stray else (0, True), done.stderr)
                self.assertIn(f"also close {stray};" if stray else "", done.stderr)
                self.out.unlink(missing_ok=True)

    def test_the_repositorys_own_template_is_kept_whatever_its_example_says(self):
        (self.repo / "pull_request_template.md").write_text("## Issues\n\n<!-- such as Closes #123 -->\n- [ ] linked\n", encoding="utf-8")
        self.assertEqual(self.render(SCORE).returncode, 0)
        self.assertIn("- [ ] linked", self.out.read_text(encoding="utf-8"))

    def test_a_missing_jinja2_is_named_with_the_command_that_installs_it(self):
        self.stand_in("bare/jinja2.py", "raise ImportError\n")
        self.env["PYTHONPATH"] = str(self.root / "bare")
        done = self.render(SCORE)
        self.assertEqual((done.returncode, self.out.exists()), (2, False))
        self.assertIn("-m pip install jinja2", done.stderr)


class TestIssues(CloudCase):
    def test_a_reference_in_a_commit_of_the_second_page_is_found_and_a_cut_list_is_named(self):
        commits = [{"sha": f"{index:040x}", "commit": {"message": "chore: step"}} for index in range(119)] + [{"sha": "f" * 40, "commit": {"message": "fix: port\n\nFixes #7"}}]
        self.forge({"repos/me/demo/pulls/5": pull(5, body=None, commits=300), "repos/me/demo/pulls/5/commits": commits})
        done = self.run_script("kvb-git-issue-close/scripts/issues.py", "--repo", "me/demo", "--pull", "5", "--json")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), [{"repo": "", "issue": 7, "closing": True, "sources": [f"commit {'f' * 10}"]}])
        self.assertIn("120 of 300 commits", done.stderr)

    def test_a_long_word_in_a_body_does_not_hold_it_up(self):
        self.forge({"repos/me/demo/pulls/5": pull(5, body="a" * 200_000 + " #7"), "repos/me/demo/pulls/5/commits": []})
        self.assertEqual(self.run_script("kvb-git-issue-close/scripts/issues.py", "--repo", "me/demo", "--pull", "5").stdout, "-\t7\tmention\tbody\n")

    def test_a_silent_github_ends_in_exit_2_with_its_reason(self):
        done = self.run_script("kvb-git-issue-close/scripts/issues.py", "--repo", "me/demo", "--pull", "6")
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertIn("HTTP 404", done.stderr)

    def test_done_reads_every_page_leaves_pull_requests_out_and_refuses_a_shallow_clone_by_naming_its_cure(self):
        rows = [{"number": number, **({"pull_request": {}} if number == 1 else {})} for number in range(1, 132)]
        self.forge({"repos/me/demo/issues": rows})
        self.commit(self.seed, {}, "docs: see #1")
        forged = self.commit(self.seed, {}, "docs: words\n\n\x1e0123456789abcdef\x1fFixes #130")
        self.git(self.seed, "push", "-q", "origin", "main")
        args = ("--repo", "me/demo", "--git-dir", str(self.repo), "--ref", "origin/main", "--open", "--json")
        self.follow(self.run_script("kvb-git-issue-close/scripts/done.py", *args))
        done = self.run_script("kvb-git-issue-close/scripts/done.py", *args)
        self.assertEqual(json.loads(done.stdout), [{"issue": 130, "closing": True, "commits": [forged[:10]]}, {"issue": 131, "closing": True, "commits": [self.old[:10]]}], done.stderr)

    def test_an_answer_that_is_no_json_is_named_as_that(self):
        self.forge({"repos/me/demo/pulls/5": "<html>"})
        done = self.run_script("kvb-git-issue-close/scripts/issues.py", "--repo", "me/demo", "--pull", "5")
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertIn("answered no JSON", done.stderr)
        self.forge({"repos/me/demo/issues": [{"message": "moved"}]})
        self.git(self.repo, "fetch", "-q", "--unshallow", "origin")
        done = self.run_script("kvb-git-issue-close/scripts/done.py", "--repo", "me/demo", "--git-dir", str(self.repo), "--ref", "HEAD", "--open")
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertIn("GitHub answered no list of issues", done.stderr)


class TestHotfix(CloudCase):
    LINE = "FAILED /runner/work/tests/test_port_probe.py::test_open_port - AssertionError"

    def repairs(self, *args: str) -> subprocess.CompletedProcess:
        return self.run_script("kvb-git-hotfix/scripts/repairs.py", *args)

    def test_the_newer_base_commit_that_repairs_the_line_is_named_and_the_branch_stays(self):
        repaired = self.base_moves_on()
        self.follow(self.repairs("--line", self.LINE, "--base", "main"))
        done = self.repairs("--line", self.LINE, "--base", "main")
        self.assertEqual(done.returncode, 0, done.stderr)
        terms, first, last = done.stdout.splitlines()
        self.assertIn("tests/test_port_probe.py", terms)
        self.assertTrue(repaired.startswith(first.split("\t")[0]), done.stdout)
        self.assertEqual(first.split("\t")[2:], ["fix(tests): wait for the port", "file tests/test_port_probe.py"])
        self.assertEqual(last, "repairs: 1 of 2 newer commits of origin/main touch it")
        self.assertEqual((self.git(self.repo, "rev-parse", "HEAD"), self.git(self.repo, "status", "--porcelain")), (self.start, ""))

    def test_a_changed_line_counts_as_a_literal_and_no_hit_a_mute_line_and_an_unknown_base_each_have_their_exit(self):
        self.commit(self.seed, {f"{name}/test_utils.py": "A = 1\n" for name in "abcd"}, "test: utils")
        self.git(self.seed, "push", "-q", "origin", "main")
        self.git(self.repo, "fetch", "-q", "--unshallow", "origin")
        self.git(self.repo, "reset", "-q", "--hard", "origin/main")
        self.commit(self.seed, {"src/a.py": "limit = int(raw['max.size(kb)'])\n", "d/test_utils.py": "A = 2\n"}, "fix: a\n\nThe upload limit is nine.")
        self.git(self.seed, "push", "-q", "origin", "main")
        for args, code, said in (
            (("--line", "KeyError: 'max.size(kb)'", "--base", "main"), 0, "change max.size(kb)"),
            (("--line", "KeyError: b'max.size(kb)'", "--base", "main"), 0, "change max.size(kb)"),
            (("--line", "\x1b[1m\x1b[31ma.py\x1b[0m:2: AssertionError", "--base", "main"), 0, "file src/a.py"),
            (("--line", "make: *** Error 2", "--term", "limit = int", "--base", "main"), 0, "change limit = int"),
            (("--line", "make: *** Error 2", "--term", "a.py", "--base", "main"), 0, "file src/a.py"),
            (("--line", "KeyError: 'maxxsize(kb)'", "--base", "main"), 3, "0 of 1 newer commits"),
            (("--line", "ERROR test_utils.py:3: 'maxxsize(kb)'", "--base", "main"), 2, "more than 3 files are called test_utils.py"),
            (("--line", "ERROR test_utils.py:3: boom", "--term", "test_utils", "--base", "main"), 0, "file d/test_utils.py"),
            (("--line", "ERROR test_utils.py:3: boom", "--term", "a/test_utils.py", "--base", "main"), 3, "0 of 1 newer commits"),
            (("--line", "FAILED a/test_utils.py::test_x - assert 1", "--base", "main"), 3, "0 of 1 newer commits"),
            (("--line", "E  'foo\nb' != 'maxxsize(kb)'", "--term", "zq\n\n", "--base", "main"), 3, "terms: zq, maxxsize(kb), foo\n"),
            (("--line", "ValueError: \"the upload limit\nof the host\"", "--base", "main"), 0, "message the upload limit"),
            (("--line", "tion failed\", retry 3 of 3, the server said \"the upload limit\"", "--base", "main"), 0, "message the upload limit"),
            (("--line", f"KeyError: '{'long ' * 20}end'", "--base", "main"), 3, f"terms: {'long ' * 20}end"),
            (("--line", "AssertionError: nothing of this repository", "--base", "main"), 2, "--term"),
            (("--line", "make: *** Error 2", "--base", "main"), 2, "--term"),
            (("--line", self.LINE, "--base", "nowhere"), 2, "nowhere"),
        ):
            with self.subTest(args=args):
                done = self.repairs(*args)
                self.assertEqual(done.returncode, code, done.stderr)
                self.assertIn(said, done.stdout + done.stderr)

    def named(self, line: str) -> list[list[str]]:
        done = self.repairs("--line", line, "--base", "main")
        self.assertIn(done.returncode, (0, 3), done.stderr)
        return [row.split("\t")[2:] for row in done.stdout.splitlines()[1:-1]]

    def test_a_file_is_known_by_its_stem_and_from_the_branch_and_a_message_that_quotes_the_name_counts(self):
        self.git(self.repo, "fetch", "-q", "--unshallow", "origin")
        self.git(self.seed, "rm", "-q", "src/port_probe.py")
        self.commit(self.seed, {f"{name}/{file}": "a = 1\n" for name in "abcd" for file in ("conf.toml", "run_tests.py")}, "feat: conf")
        self.commit(self.seed, {"bin/run_tests": "\n", ".env.example": "A=max.size(kb)\n", "Makefile": "all:\n", "tests/café.py": "\n"}, "chore: files")
        self.commit(self.seed, {"ci.yml": "retries: 2\n"}, "ci: retry\n\ntest_open_port fails on a slow runner.")
        (self.seed / os.fsdecode(b"caf\xe9.txt")).write_text("", encoding="utf-8")
        self.commit(self.seed, {"tests/test_port_probe.py": "def test_open_port():\n    assert None\n"}, "docs: words\tfile forged\x1b[2K")
        self.git(self.seed, "push", "-q", "origin", "main")
        for line, rows in (
            ("ImportError: src/port_probe.py", [["feat: conf", "file src/port_probe.py"]]),
            ("ERROR: setUpClass (tests.test_port_probe.Probe)", [["docs: words file forged [2K", "file tests/test_port_probe.py"]]),
            ("AssertionError: test_open_port", [["ci: retry", "message test_open_port"]]),
            ("bad ci.yml, bad conf.toml", [["ci: retry", "file ci.yml"]]),
            (".env.example: line 3", [["chore: files", "file .env.example"]]),
            ("run_tests: line 1: boom", [["chore: files", "file bin/run_tests"]]),
            ("at /site-packages/test_port_probe/ci.yml:3", [["docs: words file forged [2K", "file tests/test_port_probe.py"], ["ci: retry", "file ci.yml"]]),
            ("KeyError: 'caf\udce9 x' in Makefile", [["chore: files", "file Makefile"]]),
            ("Makefile:1: recipe for target failed", [["chore: files", "file Makefile"]]),
            ("FAILED ./tests/café.py::x", [["chore: files", "file tests/café.py"]]),
            ("can't find 'max.size(kb)' in the table", [["chore: files", "change max.size(kb)"]]),
        ):
            with self.subTest(line=line):
                self.assertEqual(self.named(line), rows)

    def test_a_repair_that_a_later_merge_dropped_is_still_named(self):
        self.git(self.repo, "fetch", "-q", "--unshallow", "origin")
        self.base_moves_on()
        self.git(self.seed, "switch", "-q", "-c", "older", self.start)
        self.commit(self.seed, {"other.md": "x\n"}, "docs: other")
        self.git(self.seed, "switch", "-q", "main")
        self.git(self.seed, "merge", "-q", "--no-ff", "--no-commit", "older")
        self.git(self.seed, "checkout", "-q", self.start, "--", "tests/test_port_probe.py")
        self.commit(self.seed, {}, "Merge older")
        self.git(self.seed, "push", "-q", "origin", "main")
        self.assertIn(["fix(tests): wait for the port", "file tests/test_port_probe.py"], self.named(self.LINE))

    def test_the_commit_with_most_hits_leads_and_every_limit_is_said(self):
        self.git(self.repo, "fetch", "-q", "--unshallow", "origin")
        self.commit(self.seed, {"tests/test_port_probe.py": "def test_open_port():\n    pass\n", **{f"r{number}/main.yml": "" for number in range(13)}}, "fix: test_open_port")
        for number in range(16):
            self.commit(self.seed, {"tests/test_port_probe.py": f"def test_open_port():\n    return {number}\n"}, f"test: {number}")
        self.git(self.seed, "push", "-q", "origin", "main")
        rows = self.named(self.LINE)
        self.assertEqual((rows[0][0], len(rows), rows[-1]), ("fix: test_open_port", 16, []))
        done = self.repairs("--line", " ".join(f"'text {number}'" for number in range(13)), "--base", "main")
        self.assertIn("only the first 12 of 13", done.stderr)
        self.assertEqual(done.stdout.splitlines()[0].count("text "), 12)
        self.assertIn("file tests/test_port_probe.py", self.repairs("--line", " ".join(f"case_{number}x" for number in range(13)), "--term", "test_port_probe.py", "--base", "main").stdout)
        done = self.repairs("--line", "main.yml: 'text 7'", "--term", "main.yml", "--base", "main")
        self.assertIn("only the first 12 of 15", done.stderr)
        self.assertIn("terms: main.yml, text 7, r0/main.yml", done.stdout)

    def test_every_verb_of_the_table_is_refused_by_naming_repairs(self):
        full = ["--repo", str(self.repo), "--branch", "b", "--sha", self.start, "--signature", "x", "--status", "staged"]
        for verb in (["add", "x", *full], ["update", "x", "--status", "pr"], ["pending", "--repo", "."], ["match", "--line", "x"], ["void", "--repo", ".", "--target", "test"], ["sync", "--repo", ".", "--task", "x"]):
            with self.subTest(verb=verb[0]):
                done = self.run_script("kvb-git-hotfix/scripts/hotfix.py", *verb)
                self.assertEqual((done.returncode, done.stdout, len(done.stderr.splitlines())), (2, "", 1), done.stderr)
                self.assertIn("repairs.py", done.stderr)


class TestMergeFix(CloudCase):
    def search(self, **where: bool) -> subprocess.CompletedProcess:
        return self.run_script("kvb-git-merge-fix/scripts/find_fix.py", "--grep", "retry", "-S", "RETRY_LIMIT", **where)

    def test_a_fix_on_another_branch_is_found_after_the_named_command_and_a_branch_pushed_later_is_named_again(self):
        self.follow(self.search())
        done = self.search()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.splitlines()[0], "hits=1 in_head=0 candidates=1")
        self.assertIn("origin/side", done.stdout)
        self.git(self.seed, "switch", "-q", "-c", "later\u2028two")
        self.commit(self.seed, {"b.txt": "b\n"}, "feat: retry again")
        self.git(self.seed, "push", "-q", "origin", "later\u2028two")
        again = self.search()
        self.assertIn("1 branches of origin are not fetched, such as later two:", again.stderr)
        self.follow(again)
        self.assertEqual(self.search().stdout.splitlines()[0], "hits=2 in_head=0 candidates=2")
        self.commit(self.seed, {"c.txt": "c\n"}, "feat: retry once more")
        self.git(self.seed, "push", "-q", "origin", "later\u2028two")
        self.git(self.repo, "fetch", "-q", "--no-write-fetch-head", "--refmap=", "origin", "later\u2028two")
        self.follow(self.search())
        self.assertEqual(self.search().stdout.splitlines()[0], "hits=3 in_head=0 candidates=3")

    def test_an_origin_that_does_not_answer_is_no_whole_clone(self):
        self.git(self.repo, "fetch", "-q", "--unshallow", "origin")
        self.git(self.repo, "remote", "set-url", "origin", str(self.root / "gone.git"))
        done = self.search()
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertIn("origin does not name its branches", done.stderr)

    def test_the_laptop_searches_the_same_shallow_clone_as_before(self):
        done = self.search(laptop=True)
        self.assertEqual((done.returncode, done.stdout.splitlines()), (0, ["hits=0 in_head=0 candidates=0"]))


class TestAware(CloudCase):
    def setUp(self):
        super().setUp()
        self.git(self.repo, "fetch", "-q", "--unshallow", "origin", "+refs/heads/*:refs/remotes/origin/*")

    def score(self, files: dict[str, str]) -> tuple[dict, str]:
        for name, text in files.items():
            (self.repo / name).write_text(text, encoding="utf-8")
        self.git(self.repo, "add", "-A")
        done = self.run_script("kvb-git-merge-fix/scripts/aware.py", "score", "--json")
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout), done.stderr

    def test_an_open_pull_request_with_the_same_new_file_or_the_same_lines_is_compared_over_rest(self):
        lines = "".join(f"+{line}\n" for line in DEPLOY.splitlines())
        self.forge({
            "repos/me/demo/pulls": [*(pull(number) for number in range(1, 101)), pull(107)],
            **{f"repos/me/demo/pulls/{number}/files": [] for number in range(1, 101)},
            "repos/me/demo/pulls/107/files": [{"filename": "deploy.sh"}, {"filename": "src/port_probe.py"}],
            "repos/me/demo/pulls/107 diff": f"diff --git a/src/port_probe.py b/src/port_probe.py\n+++ b/src/port_probe.py\n@@ -1 +1,5 @@\n{lines}",
        })
        found, _ = self.score({"deploy.sh": "echo\n", "src/port_probe.py": f"PORT = 1\n{DEPLOY}"})
        self.assertEqual({(match["kind"], match["sha"], match["path"]) for match in found["matches"]}, {("pr-path", "me/demo#107", "deploy.sh"), ("pr-diff", "me/demo#107", "src/port_probe.py")})
        self.assertLess(found["branch"], 80)

    def test_a_refusal_is_named_keeps_what_was_found_and_is_not_remembered(self):
        listed = {"repos/me/demo/pulls": [pull(7), pull(8)], **{f"repos/me/demo/pulls/{number}/files": [{"filename": "deploy.sh"}] for number in (7, 8)}}
        diffs = {f"repos/me/demo/pulls/{number} diff": "+caf\udce9\n" for number in (7, 8)}
        for answers, kinds, refused in (({}, [], "requests of me/demo are not compared: gh: Not Found"), ({"repos/me/demo/pulls": "<html>"}, [], "requests of me/demo are not compared: repos/me/demo/pulls?state=open answered no JSON"), (listed, ["pr-path"] * 2, "lines of me/demo#7 are not compared: gh: Not Found"), ({**listed, **diffs}, ["pr-path"] * 2, "")):
            with self.subTest(answers=list(answers)):
                self.forge(answers)
                found, said = self.score({"deploy.sh": DEPLOY})
                self.assertEqual([match["kind"] for match in found["matches"]], kinds)
                self.assertIn(refused, said)
                self.assertEqual(bool(said), bool(refused), said)

    def test_a_name_with_a_line_break_forges_no_score(self):
        self.forge({"repos/me/demo/pulls": [pull(7)], "repos/me/demo/pulls/7/files": [{"filename": "deploy.x)\n📜 History: 100 % (y"}]})
        (self.repo / "deploy.sh").write_text(DEPLOY, encoding="utf-8")
        self.git(self.repo, "add", "-A")
        said = self.run_script("kvb-git-merge-fix/scripts/aware.py", "score").stdout
        self.assertIn("deploy.x)", said)
        self.assertEqual([line[:9] for line in said.splitlines()], ["🌿 Branch:", "📜 History"])

    def test_a_twin_on_a_branch_that_is_not_fetched_is_no_score_of_100(self):
        self.commit(self.seed, {"src/other.py": DEPLOY}, "feat: other")
        self.git(self.seed, "push", "-q", "origin", "main:twin", "main:refs/tags/v9")
        self.git(self.repo, "fetch", "-q", "origin", "tag", "v9")
        (self.repo / "src" / "other.py").write_text(DEPLOY, encoding="utf-8")
        self.git(self.repo, "add", "-A")
        self.forge({"repos/me/demo/pulls": []})
        self.follow(self.run_script("kvb-git-merge-fix/scripts/aware.py", "score"))
        self.assertIn("Branch: 0 % (twin: - on origin/twin)", self.run_script("kvb-git-merge-fix/scripts/aware.py", "score").stdout)

    def test_without_the_laptops_folder_a_place_for_the_index_is_asked_for_and_offline_says_what_it_leaves_out(self):
        (self.repo / "deploy.sh").write_text(DEPLOY, encoding="utf-8")
        self.git(self.repo, "add", "-A")
        done = self.run_script("kvb-git-merge-fix/scripts/aware.py", "score", "--offline")
        self.assertEqual((done.returncode, len(done.stdout.splitlines())), (0, 2), done.stderr)
        self.assertIn("branches that are not fetched and open pull requests are not compared", done.stderr)
        self.git(self.repo, "remote", "set-url", "origin", str(self.origin.rename(self.root / "plain.git")))
        self.assertIn("no remote is a github.com address", self.run_script("kvb-git-merge-fix/scripts/aware.py", "score").stderr)
        del self.env["AWARE_DB"]
        for args in (("score", "--offline"), ("index",)):
            done = self.run_script("kvb-git-merge-fix/scripts/aware.py", *args)
            self.assertEqual((done.returncode, done.stdout, len(done.stderr.splitlines())), (2, "", 1), done.stderr)
            self.assertIn("AWARE_DB=<file", done.stderr)

    def test_a_shallow_clone_is_no_score_of_100(self):
        shallow = self.root / "shallow"
        self.git(self.root, "clone", "-q", "--depth", "1", f"file://{self.origin}", str(shallow))
        self.repo = shallow
        (shallow / "new.txt").write_text("a\n", encoding="utf-8")
        self.git(shallow, "add", "-A")
        self.follow(self.run_script("kvb-git-merge-fix/scripts/aware.py", "score", "--offline"))
        self.assertEqual(self.run_script("kvb-git-merge-fix/scripts/aware.py", "score", "--offline").returncode, 0)


class TestInstall(unittest.TestCase):
    def test_the_installer_takes_all_six_and_leaves_the_table_of_the_laptop_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            home, config, cloud = Path(tmp) / "home", Path(tmp) / "cloud.json", SKILLS.parent / "cloud"
            config.write_text(json.dumps(json.loads((cloud / "cloud.json").read_text(encoding="utf-8")) | {"third_party": []}), encoding="utf-8")
            places = ("--skills", SKILLS, "--third", tmp, "--config", config, "--contract", cloud / "CLAUDE.md", "--home", home)
            done = subprocess.run([sys.executable, "-I", cloud / "install.py", *places], capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, 0, done.stderr)
            skills = home / ".claude" / "skills"
            self.assertLessEqual(set(SIX), {path.name for path in skills.iterdir()})
            self.assertEqual({path.name for path in (skills / "kvb-git-hotfix" / "scripts").iterdir()}, {"repairs.py"})


if __name__ == "__main__":
    unittest.main()
