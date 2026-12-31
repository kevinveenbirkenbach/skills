from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from cloud_skills import realset

REPO_ROOT = Path(__file__).resolve().parents[2]
NAMES = ("kvb-create-plan", "kvb-code-scope-guard", "kvb-code-test", "kvb-code-tune", "kvb-code-transcend")
FENCE = re.compile(r"^( *)```bash\n(.*?)^\1```$", re.MULTILINE | re.DOTALL)
CALL = re.compile(r"`(cloud-agent [^`]+)`")
HERE = "<folder of this page>"
BESIDE = re.compile(r"`(?:\$\{CLAUDE_SKILL_DIR\}/)?([a-z-]+\.md)`|" + HERE + r"/(scripts/\w+\.py)")
RESULT = re.compile(r"^(\S+): exit (\d+), \d+ s\n((?:  .*\n)*)", re.MULTILINE)
SPREAD = re.compile(r"fastest (\S+) median (\S+) slowest (\S+)\n")
IDENTITY = {f"GIT_{role}_{key}": value for role in ("AUTHOR", "COMMITTER") for key, value in (("NAME", "t"), ("EMAIL", "t@example.com"))}

# Exception: the real gh and GitHub have two habits a stand-in must share: only -F fills in {owner}, and a head without a branch name lists every pull request.
GH = """
import argparse, json, pathlib, sys
parser = argparse.ArgumentParser()
parser.add_argument("word", choices=["api"])
parser.add_argument("path")
parser.add_argument("--method", required=True)
parser.add_argument("-f", dest="raw", action="append", default=[])
parser.add_argument("-F", dest="typed", action="append", default=[])
args = parser.parse_args()
store = pathlib.Path(__file__).with_name("pulls.json")
pulls = json.loads(store.read_text())
fields = dict(field.split("=", 1) for field in args.raw + [field.replace("{owner}", "me") for field in args.typed])
folder, _, number = args.path.format(owner="me", repo="thing").partition("/pulls")
if folder != "repos/me/thing" or store.with_name("refused").exists():
    print('{"message": "Not Found"}')
    sys.exit("HTTP 404")
if number or args.method != "GET":
    sys.exit("nobody but cloud-agent writes")
print(json.dumps([pull for pull in pulls if fields["head"] in ("me:", f"me:{pull['branch']}")]))
"""

CLOUD_AGENT = f"""
import json, pathlib, subprocess, sys
sys.path.insert(0, {str(REPO_ROOT / "cloud" / "agent")!r})
import leak, words
given, here = vars(words.parser().parse_args()), pathlib.Path(__file__).parent
if given["word"] == "publish":
    text = given["file"].read_bytes().decode()
    try:
        leak.checked(text)
    except Exception as error:
        sys.exit(str(error))
    branch = subprocess.run(["git", "branch", "--show-current"], capture_output=True, text=True, check=True).stdout.strip()
    pulls = json.loads((here / "pulls.json").read_text())
    own = next(pull for pull in pulls if pull["branch"] == branch)
    own["body"] = text
    (here / "pulls.json").write_text(json.dumps(pulls))
    sys.exit(print("published: " + own["html_url"]))
for name in ("way", "text"):
    if name in given:
        words.line(given[name], words.TEXT)
with (here / "asked.jsonl").open("a") as asked:
    asked.write(json.dumps(given) + "\\n")
"""

LIST = """
test-red:
	@echo start red >> journal; sleep 0.2; seq 100; echo the daemon is away >&2; echo end red >> journal; exit 1
test-skipped:
	@echo start skipped >> journal; printf 'linter not installed\\377\\000 - left out\\n'; seq 100; echo end skipped >> journal
test-green:
	@echo start green >> journal; echo all is well; echo end green >> journal
test-stale: journal
"""


def written(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def blocks(page: Path) -> list[str]:
    return [textwrap.dedent(found[2]) for found in FENCE.finditer(page.read_text(encoding="utf-8"))]


def questions_and_answers(folder: Path) -> list[str]:
    calls = [block for block in blocks(folder / "cloud.md") if block.startswith("cloud-agent ")]
    for page in folder.glob("*.md"):
        calls += CALL.findall(FENCE.sub("", page.read_text(encoding="utf-8")))
    return calls


class Session(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.skills = realset.install(Path(tmp.name))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.home, self.bin, self.scratch = (self.base / name for name in ("home", "bin", "scratch dir"))
        self.origin, self.clone = self.base / "origin.git", self.base / "clone"
        for folder in (self.home, self.bin, self.scratch):
            folder.mkdir()
        for name, code in (("gh", GH), ("cloud-agent", CLOUD_AGENT)):
            written(self.bin / name, f"#!{sys.executable}\n{code}").chmod(0o755)
        self.git(self.base, "init", "--quiet", "--bare", "--initial-branch", "main", str(self.origin))
        self.git(self.base, "clone", "--quiet", str(self.origin), str(self.clone))
        self.git(self.clone, "switch", "--quiet", "--create", "main")
        self.commit(self.clone, {"kept.py": "1\n", ".gitignore": "build/\n"})
        self.git(self.clone, "push", "--quiet", "origin", "main")
        self.git(self.clone, "switch", "--quiet", "--create", "cloud/work")

    def env(self, names: dict[str, str]) -> dict[str, str]:
        return {"PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "HOME": str(self.home), "CLAUDE_CODE_REMOTE": "true", "GIT_CONFIG_NOSYSTEM": "1",
                "PYTHONDONTWRITEBYTECODE": "1", **IDENTITY, **names}

    def git(self, where: Path, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=where, env=self.env({}), capture_output=True, text=True, check=True, timeout=60).stdout

    def commit(self, where: Path, files: dict[str, str]) -> None:
        for name, text in files.items():
            written(where / name, text)
        self.git(where, "add", "--", *files)
        self.git(where, "commit", "--quiet", "--message", "c")

    def bash(self, script: str, names: dict[str, str]) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", "-c", script], cwd=self.clone, env=self.env(names), capture_output=True, text=True, check=False, timeout=120)

    def follow(self, skill: str, part: str, filled: dict[str, object], **names: object) -> subprocess.CompletedProcess:
        """Args:
            skill: whose installed cloud.md is followed.
            part: what the one command block that is run holds.
            filled: what the agent writes in place of each <placeholder>.
            names: the variables the page tells the agent to set.
        """
        script, = (block for block in blocks(self.skills / skill / "cloud.md") if part in block)
        script = script.replace(HERE, str(self.skills / skill))
        for placeholder, value in filled.items():
            self.assertIn(placeholder, script)
            script = script.replace(placeholder, str(value))
        return self.bash(script, {key: str(value) for key, value in names.items()})


class TestPages(Session):
    def test_every_page_and_script_a_skill_names_is_installed_beside_it(self):
        pages = [page for name in NAMES for page in (self.skills / name).glob("*.md")]
        self.assertEqual({page.parent.name for page in pages}, set(NAMES))
        for page in pages:
            for names in BESIDE.findall(page.read_text(encoding="utf-8")):
                with self.subTest(page=str(page.relative_to(self.skills)), names="".join(names)):
                    self.assertTrue((page.parent / "".join(names)).is_file())

    def test_cloud_agent_takes_every_call_as_written_and_holds_a_question_with_its_way_afterwards(self):
        asked = self.bin / "asked.jsonl"
        for name in NAMES:
            with self.subTest(skill=name):
                asked.unlink(missing_ok=True)
                for call in questions_and_answers(self.skills / name):
                    done = self.bash(call, {})
                    self.assertEqual(done.returncode, 0, f"{call}\n{done.stderr}")
                ways = [entry["way"] for entry in map(json.loads, asked.read_text(encoding="utf-8").splitlines()) if entry["word"] == "ask"]
                self.assertTrue(all(ways) and ways)


class TestPlan(Session):
    def setUp(self):
        super().setUp()
        self.plan = self.scratch / "plan.md"
        self.pulls = written(self.bin / "pulls.json", json.dumps([
            {"number": 4, "branch": "cloud/other", "body": "of another agent", "html_url": "u4"},
            {"number": 7, "branch": "cloud/work", "body": "What the owner\r\nasked for: ✓", "html_url": "u7"},
            {"number": 9, "branch": "cloud/silent", "body": None, "html_url": "u9"},
        ]))

    def read(self) -> subprocess.CompletedProcess:
        return self.follow("kvb-create-plan", 'description.py" read', {"<file>": self.plan})

    def write(self) -> subprocess.CompletedProcess:
        return self.follow("kvb-create-plan", 'description.py" write', {"<file>": self.plan})

    def bodies(self) -> dict[int, str]:
        return {pull["number"]: pull["body"] for pull in json.loads(self.pulls.read_text(encoding="utf-8"))}

    def test_the_plan_lands_in_the_description_of_the_own_pull_request_beside_what_stood_there(self):
        self.assertEqual(self.read().stdout, "u7\n")
        body = self.plan.read_bytes() + b"\n\n## Plan\n\n- [ ] 1. Outcome.\n"
        for tick in (b"", b"- [x] 1. Outcome.\n"):
            self.plan.write_bytes(body + tick)
            done = self.write()
            self.assertEqual((done.returncode, done.stdout), (0, "published: u7\nu7\n"), done.stderr)
            self.assertEqual(self.bodies(), {4: "of another agent", 7: (body + tick).decode(), 9: None})
        self.assertTrue(self.bodies()[7].startswith("What the owner\r\nasked for: ✓"))

    def test_an_empty_description_can_be_filled(self):
        self.git(self.clone, "switch", "--quiet", "--create", "cloud/silent")
        self.assertEqual(self.read().returncode, 0)
        self.assertEqual(self.plan.read_bytes(), b"")
        written(self.plan, "## Plan\n")
        self.assertEqual(self.write().returncode, 0)
        self.assertEqual(self.bodies()[9], "## Plan\n")

    def test_what_somebody_wrote_in_between_is_not_overwritten(self):
        self.read()
        written(self.pulls, self.pulls.read_text(encoding="utf-8").replace("What the owner", "Now what the owner"))
        before = self.bodies()
        written(self.plan, "the plan\n")
        done = self.write()
        self.assertEqual(done.returncode, 1)
        self.assertIn("somebody changed the description", done.stderr)
        self.assertEqual((self.bodies(), self.plan.read_text(encoding="utf-8")), (before, "the plan\n"))
        first, self.plan = self.plan, self.scratch / "second.md"
        self.read()
        self.plan.write_bytes(self.plan.read_bytes() + first.read_bytes())
        self.assertEqual(self.write().returncode, 0)
        self.assertEqual(self.bodies()[7], "Now what the owner\r\nasked for: ✓the plan\n")

    def test_a_refusal_names_its_reason_and_changes_neither_the_file_nor_a_description(self):
        written(self.plan, "the plan so far\n")
        before = self.bodies()
        states = (("read before you write", ()), ("cloud/new has no open pull request", ("switch", "--quiet", "--create", "cloud/new")), ("no branch is checked out", ("switch", "--quiet", "--detach")))
        for reason, change in states:
            with self.subTest(reason=reason):
                if change:
                    self.git(self.clone, *change)
                    written(Path(f"{self.plan}.old"), "of another agent")
                    self.assertIn(reason, self.read().stderr)
                done = self.write()
                self.assertEqual(done.returncode, 1)
                self.assertIn(reason, done.stderr)
                self.assertEqual((self.bodies(), self.plan.read_text(encoding="utf-8")), (before, "the plan so far\n"))

    def test_a_plan_with_a_key_in_it_stays_here(self):
        self.read()
        before = self.bodies()
        written(self.plan, "log in with ghp_" + "aB3dE6gH9jK2mN5pQ8sT1vW4\n")
        done = self.write()
        self.assertEqual((done.returncode, self.bodies()), (1, before))
        self.assertIn("a token", done.stderr)

    def test_an_answer_that_is_an_error_never_becomes_the_plan(self):
        written(self.plan, "the plan so far\n")
        written(self.bin / "refused", "")
        done = self.read()
        self.assertEqual(done.returncode, 1)
        self.assertIn("HTTP 404", done.stderr)
        self.assertEqual(self.plan.read_text(encoding="utf-8"), "the plan so far\n")


class TestTargets(Session):
    def run_all(self, *names: str) -> subprocess.CompletedProcess:
        self.logs = self.scratch / "the end" / "logs"
        return self.follow("kvb-code-test", "targets.py", {"<folder outside the repository>": self.logs, "<targets>": " ".join(names)})

    def test_the_change_is_what_this_branch_did_and_not_what_came_to_the_base_since(self):
        self.git(self.clone, "mv", "kept.py", "renamed.py")
        self.commit(self.clone, {"committed.py": "2\n"})
        written(self.clone / "committed.py", "3\n")
        written(self.clone / "new.py", "1\n")
        written(self.clone / "build" / "output.py", "1\n")
        other = self.base / "other"
        self.git(self.base, "clone", "--quiet", str(self.origin), str(other))
        self.commit(other, {"theirs.py": "4\n"})
        self.git(other, "push", "--quiet", "origin", "main")
        done = self.follow("kvb-code-test", "git diff", {}, base="main")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(sorted(done.stdout.split()), ["committed.py", "kept.py", "new.py", "renamed.py"])

    def test_the_whole_list_runs_one_after_the_other_past_a_red_target_and_shows_why_something_did_not_run(self):
        written(self.clone / "Makefile", LIST)
        names = ("test-red", "test-skipped", "test-green", "test-stale")
        done = self.run_all(*names)
        self.assertEqual(done.returncode, 1, done.stderr)
        found = {target: (int(code) != 0, shown) for target, code, shown in RESULT.findall(done.stdout)}
        self.assertEqual({target: red for target, (red, _) in found.items()}, {name: name == "test-red" for name in names})
        journal = (self.clone / "journal").read_text(encoding="utf-8").splitlines()
        self.assertEqual(journal, [f"{when} {name}" for name in ("red", "skipped", "green") for when in ("start", "end")])
        self.assertIn("the daemon is away", found["test-red"][1])
        self.assertIn("linter not installed", found["test-skipped"][1])
        self.assertIn("test-stale", found["test-stale"][1])
        self.assertEqual(found["test-green"][1], "")
        self.assertTrue(all(len(shown.splitlines()) < 100 for _, shown in found.values()))
        self.assertIn("all is well", (self.logs / "test-green.log").read_text(encoding="utf-8"))

    def test_a_target_with_a_slash_in_its_name_runs_and_keeps_its_own_log(self):
        written(self.clone / "Makefile", "test/unit:\n\t@echo with a slash\ntest_unit:\n\t@echo without one\n")
        done = self.run_all("test/unit", "test_unit")
        self.assertEqual([line.split(",")[0] for line in done.stdout.splitlines()], ["test/unit: exit 0", "test_unit: exit 0"], done.stderr)
        self.assertEqual(sorted(log.read_text(encoding="utf-8") for log in self.logs.rglob("*.log")), ["with a slash\n", "without one\n"])

    def test_a_target_that_is_green_now_can_run_again_beside_its_old_log(self):
        for recipe, code in (("@echo program missing; exit 1", 1), ("@echo program found", 0)):
            written(self.clone / "Makefile", f"test-tool:\n\t{recipe}\n")
            done = self.run_all("test-tool")
            self.assertEqual(done.returncode, code, done.stderr)
        self.assertEqual((self.logs / "test-tool.log").read_text(encoding="utf-8"), "program found\n")


class TestNumbers(Session):
    def measure(self, command: str, runs: int) -> subprocess.CompletedProcess:
        self.log = self.scratch / "round 1.log"
        return self.follow("kvb-code-tune", "measure.py", {"--runs 5": f"--runs {runs}", "<file outside the repository>": self.log, "<command>": command})

    def test_a_measurement_shows_the_fastest_the_median_and_the_slowest_of_its_runs(self):
        for pauses in ("0.2 1.1 0.1 1.1 0.1", "0.2 1.1 0.1"):
            with self.subTest(pauses=pauses):
                left = written(self.base / "pauses", pauses.replace(" ", "\n") + "\n")
                done = self.measure(f"bash -c 'head -n 1 {left}; sleep $(head -n 1 {left}); tail -n +2 {left} > {left}.new; mv {left}.new {left}'", len(pauses.split()))
                self.assertEqual(done.returncode, 0, done.stderr)
                fastest, median, slowest = map(float, SPREAD.fullmatch(done.stdout).groups())
                self.assertTrue(0.1 <= fastest < median and 0.2 <= median < 0.45 and slowest >= 1.1, done.stdout)
                self.assertEqual(self.log.read_text(encoding="utf-8").split(), pauses.split())

    def test_a_command_that_fails_gives_no_number_but_its_log(self):
        done = self.measure("bash -c 'echo broken input; exit 3'", 5)
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn(str(self.log), done.stderr)
        self.assertEqual(self.log.read_text(encoding="utf-8"), "broken input\n")


    def test_a_program_that_is_not_there_gives_no_number_and_says_which(self):
        done = self.measure("no-such-program", 2)
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertRegex(done.stderr, r"^no number: .*no-such-program.*\n$")


class TestScratch(Session):
    def test_the_inventory_lists_scripts_tests_and_helpers_and_nothing_else(self):
        first, second = self.base / "one", self.base / "two"
        kept = [written(first / "test_cause.py", "1\n"), written(first / "deep" / "probe.sh", "1\n"), written(second / "bench", "1\n")]
        kept[2].chmod(0o755)
        for name in ("notes.md", ".git/hooks/pre.py", "node_modules/a/index.js", "__pycache__/a.py", "venv/lib/site-packages/a.py"):
            written(first / name, "1\n")
        written(second / "dump.py", "x" * 1_100_000)
        written(self.clone / "helper.py", "1\n")
        done = self.follow("kvb-code-transcend", "find ", {}, scratch=f"{first} {second}")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(sorted(done.stdout.split()), sorted([*map(str, kept), "helper.py"]))


if __name__ == "__main__":
    unittest.main()
