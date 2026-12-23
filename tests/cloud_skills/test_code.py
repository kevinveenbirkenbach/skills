from __future__ import annotations

import json
import os
import re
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

# Two habits of the real gh and GitHub that a stand-in must share: only -F fills in {owner}, and a head without a branch name lists every pull request.
GH = """
import argparse, json, pathlib, subprocess, sys
parser = argparse.ArgumentParser()
parser.add_argument("word", choices=["api"])
parser.add_argument("path")
parser.add_argument("--method", default="GET")
parser.add_argument("--jq", required=True)
parser.add_argument("-f", dest="raw", action="append", default=[])
parser.add_argument("-F", dest="typed", action="append", default=[])
args = parser.parse_args()
store = pathlib.Path(__file__).with_name("pulls.json")
pulls = json.loads(store.read_text())
fields = dict(field.split("=", 1) for field in args.raw + [field.replace("{owner}", "me") for field in args.typed])
path = args.path.format(owner="me", repo="thing")
folder, _, number = path.partition("/pulls")
if folder != "repos/me/thing" or path == store.with_name("refused").read_text():
    print('{"message": "Not Found"}')
    sys.exit("HTTP 404")
if number:
    answer = next(pull for pull in pulls if number == f"/{pull['number']}")
else:
    branch = fields["head"].partition(":")[2]
    answer = [pull for pull in pulls if not branch or fields["head"] == f"me:{pull['branch']}"]
if args.method == "PATCH":
    answer["body"] = pathlib.Path(fields["body"].removeprefix("@")).read_text()
    store.write_text(json.dumps(pulls))
sys.exit(subprocess.run(["jq", "-r", args.jq], input=json.dumps(answer), text=True).returncode)
"""

CLOUD_AGENT = """
import argparse, json, pathlib
def text(value):
    if not 0 < len(value) <= 500:
        raise argparse.ArgumentTypeError("1 to 500 characters")
    return value
parser = argparse.ArgumentParser()
words = parser.add_subparsers(dest="word", required=True)
words.add_parser("read")
ask = words.add_parser("ask")
ask.add_argument("--way", type=text, required=True)
ask.add_argument("--operator", choices=["money", "access", "delete", "public-name", "risk"])
ask.add_argument("question", type=text)
answer = words.add_parser("answer")
answer.add_argument("message")
answer.add_argument("text", type=text)
with pathlib.Path(__file__).with_name("asked.jsonl").open("a") as asked:
    asked.write(json.dumps(vars(parser.parse_args())) + "\\n")
"""

LIST = """
test-red:
	@echo start red >> journal; sleep 0.2; echo the daemon is away; echo end red >> journal; exit 1
test-skipped:
	@echo start skipped >> journal; printf 'linter not installed\\000 - left out\\n'; echo end skipped >> journal
test-green:
	@echo start green >> journal; echo all is well; echo end green >> journal
test-stale: journal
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
    def test_cloud_agent_takes_every_call_of_every_skill_as_written_and_holds_a_question_with_its_way_afterwards(self):
        asked = self.bin / "asked.jsonl"
        for name in NAMES:
            pages = [page.read_text(encoding="utf-8") for page in (SKILLS / name).glob("*.md")]
            calls = [block for block in blocks(name) if block.startswith("cloud-agent ")]
            calls += [call for page in pages for call in CALL.findall(FENCE.sub("", page))]
            with self.subTest(skill=name):
                asked.unlink(missing_ok=True)
                for call in calls:
                    done = self.bash(call)
                    self.assertEqual(done.returncode, 0, f"{call}\n{done.stderr}")
                held = [json.loads(line) for line in asked.read_text(encoding="utf-8").splitlines()]
                self.assertTrue([entry for entry in held if entry["word"] == "ask" and entry["way"] and entry["question"]])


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
        self.refused = written(self.bin / "refused", "")

    def bodies(self) -> dict[int, str]:
        return {pull["number"]: pull["body"] for pull in json.loads(self.pulls.read_text(encoding="utf-8"))}

    def test_the_plan_lands_in_the_description_of_the_own_pull_request_beside_what_stood_there(self):
        done = self.bash(self.read, plan=self.plan)
        self.assertEqual((done.returncode, done.stdout), (0, "7\n"), done.stderr)
        self.assertEqual(self.plan.read_text(encoding="utf-8"), "What the owner asked for.\n")
        with self.plan.open("a", encoding="utf-8") as plan:
            plan.write("\n## Plan\n\n- [ ] 1. Outcome.\n")
        done = self.bash(self.write, plan=self.plan, number=7)
        self.assertEqual((done.returncode, done.stdout), (0, "u7\n"), done.stderr)
        self.assertEqual(self.bodies(), {4: "of another agent", 7: "What the owner asked for.\n\n## Plan\n\n- [ ] 1. Outcome.\n"})

    def test_what_somebody_wrote_in_between_is_not_overwritten(self):
        self.bash(self.read, plan=self.plan)
        written(self.pulls, self.pulls.read_text(encoding="utf-8").replace("What the owner asked for.", "What the owner asked for. And this."))
        before = self.bodies()
        written(self.plan, "the plan\n")
        done = self.bash(self.write, plan=self.plan, number=7)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("differ", done.stdout + done.stderr)
        self.assertEqual(self.bodies(), before)

    def test_without_a_pull_request_of_its_own_the_read_says_why_and_leaves_the_plan_file_alone(self):
        written(self.plan, "the plan so far\n")
        for state, args, reason in (("new branch", ("--create", "cloud/new"), "no open pull request"), ("no branch", ("--detach",), "no branch is checked out")):
            with self.subTest(state=state):
                self.git(self.clone, "switch", "--quiet", *args)
                done = self.bash(self.read, plan=self.plan)
                self.assertNotEqual(done.returncode, 0)
                self.assertIn(reason, done.stderr)
                self.assertEqual(self.plan.read_text(encoding="utf-8"), "the plan so far\n")

    def test_an_answer_that_is_an_error_never_becomes_the_plan(self):
        written(self.plan, "the plan so far\n")
        for path in ("repos/me/thing/pulls", "repos/me/thing/pulls/7"):
            with self.subTest(refused=path):
                written(self.refused, path)
                self.assertNotEqual(self.bash(self.read, plan=self.plan).returncode, 0)
                self.assertEqual(self.plan.read_text(encoding="utf-8"), "the plan so far\n")

    def test_a_forgotten_variable_stops_the_write_before_github_hears_of_it(self):
        self.bash(self.read, plan=self.plan)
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
        names, logs = ("test-red", "test-skipped", "test-green", "test-stale"), self.scratch / "logs"
        done = self.bash(blocks("kvb-code-test")[1], targets=" ".join(names), logs=logs)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([(target, code != "0") for target, code in RESULT.findall(done.stdout)], [(name, name == "test-red") for name in names])
        journal = (self.clone / "journal").read_text(encoding="utf-8").splitlines()
        self.assertEqual(journal, [f"{when} {name}" for name in ("red", "skipped", "green") for when in ("start", "end")])
        self.assertIn("the daemon is away", done.stdout)
        self.assertNotIn("all is well", done.stdout)
        self.assertEqual({name for name in names if f"{logs / name}.log:" in done.stdout}, {"test-skipped", "test-stale"})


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

    def test_three_runs_of_a_long_command_show_their_median_too(self):
        pauses = written(self.base / "pauses", "0.4\n0.8\n0.1\n")
        done = self.bash(self.measure.replace("1 2 3 4 5", "1 2 3"), command=f"sleep $(head -n 1 {pauses}); sed -i 1d {pauses}", numbers=self.numbers)
        fastest, median, slowest = map(float, done.stdout.split())
        self.assertTrue(0.1 <= fastest < 0.4 <= median < 0.8 <= slowest, done.stdout)

    def test_a_forgotten_command_is_named_and_measures_nothing(self):
        done = self.bash(self.measure, numbers=self.numbers)
        self.assertNotEqual(done.returncode, 0)
        self.assertEqual(done.stdout, "")
        self.assertRegex(done.stderr, "command: .*(null|not set)")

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
        for name in ("notes.md", ".git/hooks/pre.py", "node_modules/a/index.js", "__pycache__/a.py", "venv/lib/site-packages/a.py"):
            written(first / name, "1\n")
        written(second / "dump.py", "x" * 1_100_000)
        written(self.clone / "helper.py", "1\n")
        done = self.bash(blocks("kvb-code-transcend")[0], scratch=f"{first} {second}")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(sorted(done.stdout.split()), sorted([*map(str, kept), "helper.py"]))


if __name__ == "__main__":
    unittest.main()
