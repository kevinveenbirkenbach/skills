"""Run every command the planning and code skills give a cloud agent, for real, in an empty HOME beside stand-ins."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SKILLS = REPO_ROOT / "skills"
NAMES = ("kvb-create-plan", "kvb-code-scope-guard", "kvb-code-test", "kvb-code-tune", "kvb-code-transcend")
FENCE = re.compile(r"^( *)```bash\n(.*?)^\1```$", re.MULTILINE | re.DOTALL)
CALL = re.compile(r"`(cloud-agent [^`]+)`")
SIDE_FILE = re.compile(r"`(?:\$\{CLAUDE_SKILL_DIR\}/)?([a-z-]+\.md)`")
RESULT = re.compile(r"^(\S+): exit (\d+), \d+ s$", re.MULTILINE)
IDENTITY = {f"GIT_{role}_{key}": value for role in ("AUTHOR", "COMMITTER") for key, value in (("NAME", "t"), ("EMAIL", "t@example.com"))}

GH = """
import argparse, json, pathlib, subprocess, sys
from urllib.parse import parse_qs, urlsplit
parser = argparse.ArgumentParser()
parser.add_argument("word", choices=["api"])
parser.add_argument("path")
parser.add_argument("--method", default="GET")
parser.add_argument("--jq", required=True)
parser.add_argument("-F", dest="field")
args = parser.parse_args()
store = pathlib.Path(__file__).with_name("pulls.json")
pulls = json.loads(store.read_text())
url = urlsplit(args.path.format(owner="me", repo="thing"))
folder, _, number = url.path.partition("/pulls")
if folder != "repos/me/thing":
    sys.exit("HTTP 404")
if number:
    answer = next(pull for pull in pulls if number == f"/{pull['number']}")
else:
    answer = [pull for pull in pulls if parse_qs(url.query)["head"] == [f"me:{pull['branch']}"]]
if args.method == "PATCH":
    answer["body"] = pathlib.Path(args.field.removeprefix("body=@")).read_text()
    store.write_text(json.dumps(pulls))
sys.exit(subprocess.run(["jq", "-r", args.jq], input=json.dumps(answer), text=True).returncode)
"""

CLOUD_AGENT = """
import argparse, json, pathlib
parser = argparse.ArgumentParser()
words = parser.add_subparsers(dest="word", required=True)
words.add_parser("read")
ask = words.add_parser("ask")
ask.add_argument("--way", required=True)
ask.add_argument("--operator", choices=["money", "access", "delete", "public-name", "risk"])
ask.add_argument("question")
answer = words.add_parser("answer")
answer.add_argument("message")
answer.add_argument("text")
with pathlib.Path(__file__).with_name("asked.jsonl").open("a") as asked:
    asked.write(json.dumps(vars(parser.parse_args())) + "\\n")
"""

LIST = """
test-red:
	@echo start red >> journal; sleep 0.2; echo the daemon is away; echo end red >> journal; exit 1
test-skipped:
	@echo start skipped >> journal; echo 'linter not installed - left out'; echo end skipped >> journal
test-green:
	@echo start green >> journal; echo all is well; echo end green >> journal
"""


def blocks(name: str) -> list[str]:
    """Returns:
        The command blocks of the skill's cloud.md in their order.
    """
    return [textwrap.dedent(found[2]) for found in FENCE.finditer((SKILLS / name / "cloud.md").read_text(encoding="utf-8"))]


def written(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class Session(unittest.TestCase):
    """A clone on a work branch, an empty HOME and the stand-ins: all a cloud agent has."""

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
        return {"PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "HOME": str(self.home), "CLAUDE_CODE_REMOTE": "true", "GIT_CONFIG_NOSYSTEM": "1", **IDENTITY, **names}

    def git(self, where: Path, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=where, env=self.env({}), capture_output=True, text=True, check=True, timeout=60).stdout

    def commit(self, where: Path, files: dict[str, str]) -> None:
        for name, text in files.items():
            written(where / name, text)
        self.git(where, "add", "--", *files)
        self.git(where, "commit", "--quiet", "--message", "c")

    def bash(self, script: str, **names: object) -> subprocess.CompletedProcess:
        """Args:
            script: run as an agent runs it: a fresh shell in the clone.
            names: the variables the skill tells the agent to set.
        """
        return subprocess.run(["bash", "-c", script], cwd=self.clone, env=self.env({key: str(value) for key, value in names.items()}),
                              capture_output=True, text=True, check=False, timeout=120)


class TestInstalled(Session):
    def test_an_empty_home_receives_the_five_skills_with_every_side_file_they_name(self):
        source, target = self.base / "skills", self.home / ".claude" / "skills"
        for name in NAMES:
            shutil.copytree(SKILLS / name, source / name)
        config = written(self.base / "cloud.json", json.dumps({"third_party": [], "exclude": []}))
        contract = written(self.base / "contract.md", "contract\n")
        argv = [sys.executable, "-I", str(REPO_ROOT / "cloud" / "install.py"), "--skills", str(source), "--third", str(self.base), "--config", str(config),
                "--contract", str(contract), "--home", str(self.home)]
        done = subprocess.run(argv, env=self.env({}), capture_output=True, text=True, check=False, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual({path.name for path in target.iterdir()}, set(NAMES))
        missing = [f"{page.parent.name}: {name}" for page in target.glob("*/*.md") for name in SIDE_FILE.findall(page.read_text(encoding="utf-8"))
                   if not (page.parent / name).is_file()]
        self.assertEqual(missing, [])


class TestQuestions(Session):
    def test_every_skill_has_a_question_that_waits_for_nobody_and_cloud_agent_takes_each_call(self):
        for name in NAMES:
            pages = [page.read_text(encoding="utf-8") for page in (SKILLS / name).glob("*.md")]
            calls = [block for block in blocks(name) if block.startswith("cloud-agent ")]
            calls += [" ".join(call.split()) for page in pages for call in CALL.findall(FENCE.sub("", page))]
            with self.subTest(skill=name):
                self.assertTrue([call for call in calls if call.startswith("cloud-agent ask ")], "nothing tells the agent where its question goes")
                for call in calls:
                    done = self.bash(shlex.join(shlex.split(call)))
                    self.assertEqual(done.returncode, 0, f"{call}\n{done.stderr}")


@unittest.skipUnless(shutil.which("jq"), "jq missing")
class TestPlan(Session):
    def setUp(self):
        super().setUp()
        _, self.read, self.write = blocks("kvb-create-plan")
        self.plan = self.scratch / "plan.md"
        self.pulls = written(self.bin / "pulls.json", json.dumps([
            {"number": 4, "branch": "cloud/other", "body": "of another agent", "html_url": "u4"},
            {"number": 7, "branch": "cloud/work", "body": "What the owner asked for.", "html_url": "u7"},
        ]))

    def bodies(self) -> dict[int, str]:
        return {pull["number"]: pull["body"] for pull in json.loads(self.pulls.read_text(encoding="utf-8"))}

    def test_the_plan_lands_in_the_description_of_the_own_pull_request_beside_what_stood_there(self):
        done = self.bash(self.read, plan=self.plan)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.plan.read_text(encoding="utf-8"), "What the owner asked for.\n")
        with self.plan.open("a", encoding="utf-8") as plan:
            plan.write("\n## Plan\n\n- [ ] 1. Outcome.\n")
        done = self.bash(self.write, plan=self.plan, number=7)
        self.assertEqual((done.returncode, done.stdout), (0, "u7\n"), done.stderr)
        self.assertEqual(self.bodies(), {4: "of another agent", 7: "What the owner asked for.\n\n## Plan\n\n- [ ] 1. Outcome.\n"})

    def test_a_branch_without_a_pull_request_says_so_and_leaves_the_plan_file_alone(self):
        self.git(self.clone, "switch", "--quiet", "--create", "cloud/new")
        written(self.plan, "the plan so far\n")
        done = self.bash(self.read, plan=self.plan)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("no open pull request", done.stderr)
        self.assertEqual(self.plan.read_text(encoding="utf-8"), "the plan so far\n")

    def test_a_forgotten_variable_stops_the_write_before_github_hears_of_it(self):
        before = self.bodies()
        for names in ({"plan": written(self.plan, "x\n")}, {"number": 7}):
            with self.subTest(given=sorted(names)):
                self.assertNotEqual(self.bash(self.write, **names).returncode, 0)
                self.assertEqual(self.bodies(), before)


class TestTargets(Session):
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
        done = self.bash(blocks("kvb-code-test")[0], base="main")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(sorted(done.stdout.split()), ["committed.py", "kept.py", "new.py", "renamed.py"])

    def test_the_whole_list_runs_one_after_the_other_past_a_red_target_and_shows_why_something_did_not_run(self):
        written(self.clone / "Makefile", LIST)
        done = self.bash(blocks("kvb-code-test")[1], targets="test-red test-skipped test-green", logs=self.scratch)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([(target, code != "0") for target, code in RESULT.findall(done.stdout)], [("test-red", True), ("test-skipped", False), ("test-green", False)])
        journal = (self.clone / "journal").read_text(encoding="utf-8").splitlines()
        self.assertEqual(journal, [f"{when} {name}" for name in ("red", "skipped", "green") for when in ("start", "end")])
        self.assertIn("the daemon is away", done.stdout)
        self.assertNotIn("all is well", done.stdout)
        named = {name for name in ("test-red", "test-skipped", "test-green") if f"{self.scratch / name}.log:" in done.stdout}
        self.assertEqual(named, {"test-skipped"})


class TestNumbers(Session):
    def setUp(self):
        super().setUp()
        self.measure, self.numbers = blocks("kvb-code-tune")[0], self.scratch / "round-1"

    def test_a_measurement_shows_fastest_median_and_slowest_of_five_runs_and_a_second_one_starts_from_zero(self):
        pauses = written(self.base / "pauses", "0.4\n0.8\n0.1\n0.8\n0.1\n")
        slow = f"sleep $(head -n 1 {pauses}); sed -i 1d {pauses}"
        quick = self.bash(self.measure, command="true", numbers=self.numbers)
        self.assertLess(max(map(float, quick.stdout.split())), 0.4)
        done = self.bash(self.measure, command=slow, numbers=self.numbers)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(pauses.read_text(encoding="utf-8"), "")
        fastest, median, slowest = map(float, done.stdout.split())
        self.assertTrue(0.1 <= fastest < 0.4 <= median < 0.8 <= slowest, done.stdout)

    def test_a_command_that_fails_gives_no_number_but_its_log(self):
        done = self.bash(self.measure, command="echo broken input; exit 3", numbers=self.numbers)
        self.assertNotEqual(done.returncode, 0)
        self.assertEqual(done.stdout, "")
        self.assertIn(f"{self.numbers}.log", done.stderr)
        self.assertEqual(Path(f"{self.numbers}.log").read_text(encoding="utf-8"), "broken input\n")


class TestScratch(Session):
    def test_the_inventory_lists_scripts_tests_and_helpers_and_nothing_else(self):
        first, second = self.base / "one", self.base / "two"
        kept = [written(first / "test_cause.py", "1\n"), written(first / "deep" / "probe.sh", "1\n"), written(second / "bench", "1\n")]
        kept[2].chmod(0o755)
        for name in ("notes.md", ".git/hooks/pre.py", "node_modules/a/index.js", "__pycache__/a.py"):
            written(first / name, "1\n")
        written(second / "dump.py", "x" * 1_100_000)
        written(self.clone / "helper.py", "1\n")
        done = self.bash(blocks("kvb-code-transcend")[0], scratch=f"{first} {second}")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(sorted(done.stdout.split()), sorted([*map(str, kept), "helper.py"]))


if __name__ == "__main__":
    unittest.main()
