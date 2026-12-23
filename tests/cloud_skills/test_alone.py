from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[2] / "skills"
ALONE = ("kvb-org-robot", "kvb-org-route", "kvb-org-perform", "kvb-org-parallel", "kvb-org-serial", "kvb-org-swarm", "kvb-org-coordinate", "kvb-help")
FOLDER_OF_THE_SESSION = "import os\nfrom pathlib import Path\n\n\ndef root():\n    return Path(os.environ['HOME']) / 'session'\n\n\ndurable = root\n"
FAKE_GH = """#!{python}
import json, sys
from pathlib import Path
folder, args = Path(__file__).parent, sys.argv[1:]
if "POST" in args:
    sys.exit((folder / "posts.jsonl").open("a").write(json.dumps([args[1], args[-1].removeprefix("body=")]) + chr(10)) and 0)
path, _, query = args[1].partition("?")
page = int(dict(part.split("=") for part in query.split("&") if part).get("page", 1))
answer = json.loads((folder / "answers.json").read_text()).get(path)
if answer is None:
    sys.exit("HTTP 404: " + path)
print(json.dumps(answer if isinstance(answer, dict) else answer[(page - 1) * 100 : page * 100]))
"""
HAND_BACK = "Hand-back:\nVerdict: ready, done\nScore: 90\nEvidence: proven\nResiduals: none\nCI runs: none\nCommands: true\n"


class CloudCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home, self.skills, self.bin = self.base / "home", self.base / "skills", self.base / "bin"
        self.folder = self.base
        for folder in (self.home, self.bin):
            folder.mkdir()
        for name in ALONE:
            shutil.copytree(SKILLS / name, self.skills / name, ignore=shutil.ignore_patterns("__pycache__"))
        stand_in = self.skills / "kvb-org-organize" / "scripts" / "councilroot.py"
        stand_in.parent.mkdir(parents=True)
        stand_in.write_text(FOLDER_OF_THE_SESSION, encoding="utf-8")
        self.env = {"PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "HOME": str(self.home), "CLAUDE_CODE_REMOTE": "true", "CLAUDE_CODE_SESSION_ID": "s1", "PYTHONDONTWRITEBYTECODE": "1"}

    def run_script(self, script: str, *args: object) -> subprocess.CompletedProcess:
        """Args:
            script: SKILL/NAME of a script of the eight skills.
            args: its command line.
        """
        skill, name = script.split("/")
        starter = ["bash"] if name.endswith(".sh") else [sys.executable, "-I", "-B"]
        return subprocess.run([*starter, str(self.skills / skill / "scripts" / name), *map(str, args)], cwd=self.folder, env=self.env, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False, timeout=60)

    def printed(self, script: str, *args: object) -> list[str]:
        done = self.run_script(script, *args)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done.stdout.splitlines()


class TestRoute(CloudCase):
    CLASSES = (("small", "fast", False), ("normal", "balanced", False), ("deep", "deep", False), ("checked", "balanced", True))

    def setUp(self):
        super().setUp()
        matrix = json.loads((SKILLS / "kvb-org-route" / "matrix.json").read_text(encoding="utf-8"))
        some = next(iter(matrix["classes"].values()))
        matrix["classes"] = {name: {**some, "tier": tier, "checked": checked} for name, tier, checked in self.CLASSES}
        self.matrix = self.base / "matrix.json"
        self.matrix.write_text(json.dumps(matrix), encoding="utf-8")

    def spawn(self, task_class: str, *args: str) -> dict[str, str]:
        return dict(line.split(": ", 1) for line in self.printed("kvb-org-route/route.py", "resolve", task_class, "--matrix", self.matrix, "--harness", "claude-code", *args))

    def test_small_work_runs_on_haiku_and_all_other_work_on_opus_for_a_caller_that_costs_as_much(self):
        for caller in ("claude-opus-9", "fable"):
            for task_class, model in (("small", "haiku"), ("normal", "opus"), ("deep", "opus")):
                with self.subTest(caller=caller, task_class=task_class):
                    self.assertEqual(self.spawn(task_class, "--caller", caller)["model"], model)

    def test_a_spawn_never_costs_more_than_its_caller(self):
        for args in (("--caller", "sonnet"), ("--caller", "haiku"), ()):
            with self.subTest(args=args):
                self.assertNotIn("model", self.spawn("deep", *args))
                self.assertEqual(self.spawn("small", *args)["model"], "haiku")

    def test_a_checked_class_starts_small_and_goes_up_once_on_red(self):
        self.assertEqual(self.spawn("checked", "--caller", "opus")["model"], "haiku")
        self.assertEqual(self.spawn("checked", "--caller", "opus", "--red")["model"], "opus")

    def test_disjoint_files_run_in_three_lanes_and_any_overlap_one_after_another(self):
        self.assertEqual(self.spawn("deep", "--files", "src/a.py", "--busy", "src/b.py", "docs")["mode"], "parallel, lanes 3")
        for files, busy in ((["src/a.py"], ["src/a.py"]), (["src/a.py"], ["src"]), (["src"], ["./src/a.py"]), ([], ["src"])):
            with self.subTest(files=files, busy=busy):
                self.assertEqual(self.spawn("deep", "--files", *files, "--busy", *busy)["mode"], "serial")

    def test_no_other_session_starts_whatever_the_spawn_names(self):
        self.assertEqual(self.spawn("deep", "--files", "a.py", "--branch", "cloud/x", "--ci-jobs", "1")["where"], "local")

    def test_another_harness_and_the_laptops_commands_are_refused_with_the_reason(self):
        for args in (("resolve", "judgement", "--harness", "codex"), ("resolve", "judgement", "--harness", "claude-code", "--caller", "gpt-5"),
                     ("downgrades",), ("downgrade", "judgement", "fast"), ("session", "t", "--harness", "claude-code", "--agent", "a", "--url", "https://claude.ai/code/x")):
            with self.subTest(args=args):
                done = self.run_script("kvb-org-route/route.py", *args)
                self.assertEqual((done.returncode, done.stdout), (2, ""))
                self.assertTrue(done.stderr.strip())

    def test_the_classes_are_listed(self):
        self.assertEqual({line.split("\t")[0] for line in self.printed("kvb-org-route/route.py", "classes", "--matrix", self.matrix)}, {name for name, _, _ in self.CLASSES})

    def test_without_the_spawn_log_the_answer_still_comes(self):
        for gone in ("kvb-org-organize", "kvb-org-perform"):
            shutil.rmtree(self.skills / gone)
            done = self.run_script("kvb-org-route/route.py", "resolve", "lookup", "--harness", "claude-code", "--log", "find it")
            self.assertEqual((done.returncode, "not logged" in done.stderr, "model: " in done.stdout), (0, True, True), done.stderr)


class TestPerform(CloudCase):
    LOG = "kvb-org-perform/log.py"

    def test_a_routed_spawn_is_rated_and_counted_without_any_hook(self):
        spawn = dict(line.split(": ", 1) for line in self.printed("kvb-org-route/route.py", "resolve", "lookup", "--harness", "claude-code", "--log", "find it"))
        self.printed(self.LOG, "run", "--description", "find it", "--minutes", "2", "--tokens", "10", "--outcome", "ok")
        self.printed(self.LOG, "feedback", "--description", "find it", "--completed", "yes", "--tests", "none", "--redo", "no")
        self.assertEqual(self.printed(self.LOG, "report")[1:], [f"lookup\t{spawn['model']}\t{spawn['effort']}\t1\t1\t1\t100%\tno"])
        written = [json.loads(line) for line in (self.home / "session" / "subagent-model.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([line["kind"] for line in written], ["spawn", "run", "feedback"])

    def test_a_link_in_place_of_the_log_is_never_written_through(self):
        (self.home / "session").mkdir()
        elsewhere = self.home / "elsewhere"
        elsewhere.write_text("", encoding="utf-8")
        (self.home / "session" / "subagent-model.jsonl").symlink_to(elsewhere)
        self.assertTrue(self.printed(self.LOG, "followup", "--description", "d", "--text", "t")[0].startswith("pending: "))
        self.assertEqual(elsewhere.read_text(encoding="utf-8"), "")

    def test_without_the_folder_of_the_session_one_sentence_says_what_to_set(self):
        (self.skills / "kvb-org-organize" / "scripts" / "councilroot.py").unlink()
        done = self.run_script(self.LOG, "report")
        self.assertEqual((done.returncode, done.stdout, len(done.stderr.splitlines())), (1, "", 1), done.stderr)
        self.env["SUBAGENT_MODEL_LOG"] = str(self.home / "log.jsonl")
        self.printed(self.LOG, "followup", "--description", "d", "--text", "t")
        self.assertTrue((self.home / "log.jsonl").is_file())

    def test_the_guard_of_the_laptop_stays_whatever_the_variable_says(self):
        shutil.copy2(SKILLS / "kvb-org-organize" / "scripts" / "nofollow.py", self.skills / "kvb-org-organize" / "scripts")
        elsewhere = self.home / "elsewhere"
        elsewhere.mkdir()
        (self.home / "session").symlink_to(elsewhere)
        self.assertTrue(self.printed(self.LOG, "followup", "--description", "d", "--text", "t")[0].startswith("pending: "))
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_the_model_lookup_names_the_router_instead_of_a_missing_hub(self):
        done = self.run_script("kvb-org-perform/models.py", "resolve", "judgement", "--harness", "claude-code")
        self.assertEqual(done.returncode, 2)
        self.assertIn("route.py resolve", done.stderr)
        table = self.base / "models.json"
        table.write_text(json.dumps({"resolved": {"judgement": {"claude-code": {"model": "opus", "effort": "high", "tier": "deep"}}}}), encoding="utf-8")
        self.assertEqual(self.printed("kvb-org-perform/models.py", "resolve", "judgement", "--harness", "claude-code", "--file", table), ["opus\thigh\tdeep"])


class RepositoryCase(CloudCase):
    def setUp(self):
        super().setUp()
        self.env.update({f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER") for what, value in (("NAME", "a"), ("EMAIL", "a@example.com"))})
        self.env["GIT_CONFIG_GLOBAL"] = os.devnull
        self.repo = self.base / "repo"
        self.git("init", "--quiet", "--initial-branch", "cloud/mine", str(self.repo), folder=self.base)
        self.folder = self.repo
        for name in ("a.py", "b.py"):
            (self.repo / name).write_text("1\n", encoding="utf-8")
        self.head = self.committed("start")

    def git(self, *args: str, folder: Path | None = None) -> str:
        return subprocess.run(["git", *args], cwd=folder or self.repo, env=self.env, capture_output=True, text=True, check=True).stdout.strip()

    def committed(self, message: str, folder: Path | None = None) -> str:
        self.git("add", "--all", folder=folder)
        self.git("commit", "--quiet", "--message", message, folder=folder)
        return self.git("rev-parse", "HEAD", folder=folder)


class TestParallel(RepositoryCase):
    BRIEF = "kvb-org-parallel/brief.py"

    def setUp(self):
        super().setUp()
        self.scratch = self.base / "scratch"

    def lane(self, name: str) -> Path:
        tree = self.scratch / "trees" / name
        self.git("worktree", "add", "--quiet", "-b", f"lane/{name}", str(tree), "HEAD")
        return tree

    def asked(self, task: str, *busy: str) -> tuple:
        return (self.BRIEF, task, "--class", "spec-fix", "--caller", "opus", "--objective", "Repair a", "--results", "the test passes", "--claims", "a is broken",
                "--scratch", self.scratch, "--files", "a.py", "--busy", *busy)

    def test_the_brief_of_a_lane_names_its_worktree_commit_model_files_and_answer(self):
        tree = self.lane("one")
        lines = self.printed(*self.asked("one", "b.py"))
        self.assertLessEqual({"task-class: spec-fix", "- a.py", "- [ ] the test passes", "Hand-back:"}, set(lines))
        for red in ((), ("--red",)):
            routed = self.printed("kvb-org-route/route.py", "resolve", "spec-fix", "--harness", "claude-code", "--caller", "opus", *red)
            self.assertLessEqual({line for line in routed if line.startswith(("model: ", "effort: "))}, set(self.printed(*self.asked("one"), *red)))
        self.assertTrue(any(str(tree) in line and self.head in line and "lane/one" in line for line in lines))

    def test_no_brief_leaves_without_a_clean_worktree_of_its_own_or_with_a_shared_file(self):
        self.lane("one")
        (self.lane("two") / "a.py").write_text("2\n", encoding="utf-8")
        self.git("switch", "--quiet", "--create", "lane/three", folder=self.lane("four"))
        (self.scratch / "trees" / "folder").mkdir()
        for case in (self.asked("missing"), self.asked("two"), self.asked("four"), self.asked("folder"), self.asked("one", "a.py")):
            with self.subTest(case=case[1:2] + case[-2:]):
                done = self.run_script(*case)
                self.assertEqual((done.returncode, done.stdout), (1, ""), done.stderr)
                self.assertTrue(done.stderr.startswith("brief: refused: "))
        self.assertEqual([self.run_script(*self.asked("one"), *wrong).returncode for wrong in (("--class", "nope"), ("--caller", "gpt"))], [2, 2])

    def test_a_file_of_a_running_lane_is_named_as_the_lane_names_its_own(self):
        self.lane("one")
        for path in (self.repo / "a.py", "docs/../a.py", "~/a.py", "*.py"):
            with self.subTest(path=path):
                self.assertEqual(self.run_script(*self.asked("one", path)).returncode, 2)
                self.assertEqual(self.run_script(*self.asked("one"), "--files", path).returncode, 2)
                for files, busy in (("a.py", path), (path, "a.py")):
                    self.assertEqual(self.run_script("kvb-org-route/route.py", "resolve", "judgement", "--harness", "claude-code", "--files", files, "--busy", busy).returncode, 2)

    def test_a_fourth_lane_waits_until_one_is_gone(self):
        for name in ("one", "two", "three", "four"):
            self.lane(name)
        self.git("switch", "--quiet", "--detach", folder=self.scratch / "trees" / "two")
        self.assertEqual(self.run_script(*self.asked("four")).returncode, 1)
        self.git("worktree", "move", str(self.scratch / "trees" / "three"), str(self.base / "elsewhere"))
        self.assertEqual(self.run_script(*self.asked("four")).returncode, 1)
        self.git("worktree", "lock", str(self.scratch / "trees" / "one"))
        shutil.rmtree(self.scratch / "trees" / "one")
        self.printed(*self.asked("four"))

    def test_without_the_router_the_brief_still_comes_and_says_what_is_missing(self):
        shutil.rmtree(self.skills / "kvb-org-route")
        self.lane("one")
        done = self.run_script(*self.asked("one"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("kvb-org-route is not installed", done.stderr)

    def test_the_answer_a_brief_asks_for_is_accepted_and_scores_only_with_the_score_skill(self):
        tree = self.lane("one")
        for scored in (False, True):
            with self.subTest(scored=scored):
                if scored:
                    script = self.skills / "kvb-check-score" / "scripts" / "score.py"
                    script.parent.mkdir(parents=True)
                    script.touch()
                asked = self.printed(*self.asked("one"))
                block = [line if line.startswith("Score: ") else re.sub(r"<.+>", "x", line) for line in asked[asked.index("Hand-back:"):]]
                self.git("commit", "--quiet", "--allow-empty", "--message", "\n".join(["fix: repair a", "", *block]), folder=tree)
                done = self.run_script("kvb-org-parallel/handback.py", "lane/one")
                self.assertEqual(done.returncode, int(scored), done.stderr)
                self.assertEqual("lacks Score" in done.stderr, scored)

    def test_a_joined_lane_hands_back_and_leaves_only_its_cited_log(self):
        tree = self.lane("one")
        (tree / "a.py").write_text("2\n", encoding="utf-8")
        self.committed(f"fix: repair a\n\n{HAND_BACK}", folder=tree)
        handed = self.run_script("kvb-org-parallel/handback.py", "lane/one")
        self.assertEqual((handed.returncode, handed.stdout), (0, HAND_BACK), handed.stderr)
        folder = self.scratch / "lanes" / "one"
        folder.mkdir(parents=True)
        for name in ("cited.log", "copy.py"):
            (folder / name).write_text("x", encoding="utf-8")
        message = self.scratch / "one.txt"
        message.write_text(f"see {folder}/cited.log\n{HAND_BACK}", encoding="utf-8")
        self.printed("kvb-org-parallel/lanes.py", "teardown", "one", "--scratch", self.scratch, "--logs", self.scratch / "logs", "--message", message)
        self.assertFalse(folder.exists())
        self.assertEqual([path.name for path in (self.scratch / "logs" / "lanes" / "one").iterdir()], ["cited.log"])

    def test_no_round_of_further_cloud_sessions_starts(self):
        done = self.run_script("kvb-org-parallel/cloud_round.sh", self.base, "cloud/x", "0" * 64, self.repo / "a.py")
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertIn("lanes are subagents", done.stderr)


class TestCoordinate(RepositoryCase):
    def setUp(self):
        super().setUp()
        self.git("remote", "add", "origin", "https://github.com/o/r.git")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        (self.bin / "gh").write_text(FAKE_GH.replace("{python}", sys.executable), encoding="utf-8")
        (self.bin / "gh").chmod(0o755)
        self.pulls = [self.pull(1, "cloud/mine", "o/r", self.head)]
        self.answers = {"repos/o/r/pulls": self.pulls, "repos/o/r/pulls/1/files": [{"filename": "a.py"}], "repos/o/r/issues/1/comments": [], "repos/o/r": {"full_name": "o/r"}}

    def pull(self, number: int, branch: str, home: str, commit: str) -> dict:
        return {"number": number, "base": {"ref": "main"}, "head": {"ref": branch, "sha": commit, "repo": {"full_name": home}}}

    def other(self, number: int, branch: str, files: list[dict]) -> None:
        self.pulls.append(self.pull(number, branch, "o/r", "0" * 40))
        self.answers[f"repos/o/r/pulls/{number}/files"] = files

    def overlap(self, *args: str) -> subprocess.CompletedProcess:
        (self.bin / "answers.json").write_text(json.dumps(self.answers), encoding="utf-8")
        return self.run_script("kvb-org-coordinate/overlap.py", *args)

    def posts(self) -> list[list[str]]:
        file = self.bin / "posts.jsonl"
        return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()] if file.exists() else []

    def named(self, *args: str) -> list[str]:
        done = self.overlap(*args)
        self.assertIn(done.returncode, (0, 3), done.stderr)
        return [line.split("PR ")[1][0] for line in done.stdout.splitlines() if line.startswith("overlap")]

    def write(self, *names: str) -> None:
        for name in names:
            (self.repo / name).write_text("2\n", encoding="utf-8")

    def test_only_cloud_branches_that_change_the_same_files_are_named(self):
        self.other(2, "cloud/same", [{"filename": "a.py"}, {"filename": "z.py"}])
        self.other(3, "cloud/apart", [{"filename": "z.py"}])
        self.other(4, "feature/same", [{"filename": "a.py"}])
        self.other(5, "cloud/begun", [])
        done = self.overlap()
        self.assertEqual(([line.split("PR ")[1][0] for line in done.stdout.splitlines()], done.returncode), (["2", "5"], 3), done.stderr)
        self.assertNotIn("z.py", done.stdout)

    def test_planned_folders_edits_moved_files_and_late_pages_count(self):
        self.other(2, "cloud/folder", [{"filename": "docs/x.md"}])
        self.other(3, "cloud/edited", [{"filename": "b.py"}])
        self.other(4, "cloud/moved", [{"filename": "new.py", "previous_filename": "a.py"}])
        self.other(5, "cloud/large", [*({"filename": f"z/{number}"} for number in range(100)), {"filename": "a.py"}])
        self.write("b.py")
        self.other(6, "cloud/link", [{"filename": "lib"}])
        self.assertEqual(self.named("docs", "lib/x.py"), ["2", "3", "4", "5", "6"])

    def test_an_overlap_is_told_once_and_only_on_the_own_pull_request(self):
        self.other(2, "cloud/same", [{"filename": "a.py"}])
        self.assertEqual((self.overlap().returncode, self.posts()), (3, []))
        self.overlap("--tell")
        [[path, body]] = self.posts()
        self.assertEqual(path, "repos/o/r/issues/1/comments")
        self.assertNotIn("#2", body)
        self.answers["repos/o/r/issues/1/comments"] = [{"body": body.replace("\n", "\r\n")}]
        self.assertIn("already", self.overlap("--tell").stdout)
        self.assertEqual(len(self.posts()), 1)

    def test_a_strangers_fork_is_no_cloud_agent_whatever_its_branch_is_called(self):
        self.pulls[0]["number"] = 9
        self.answers.update({"repos/o/r/pulls/9/files": [{"filename": "a.py"}], "repos/o/r/issues/9/comments": []})
        for number, branch in ((2, "cloud/same"), (3, "cloud/mine")):
            self.pulls.append(self.pull(number, branch, "stranger/r", "0" * 40))
            self.answers[f"repos/o/r/pulls/{number}/files"] = [{"filename": "a.py"}]
        self.pulls.append({"number": 4, "head": {"ref": "cloud/gone", "repo": None}})
        self.other(5, "cloud/real", [{"filename": "a.py"}])
        self.assertEqual(self.named("--tell"), ["5"])
        self.assertEqual([post[0] for post in self.posts()], ["repos/o/r/issues/9/comments"])

    def test_the_own_fork_and_a_renamed_repository_are_still_compared(self):
        self.other(2, "cloud/same", [{"filename": "a.py"}])
        self.answers.update({path.replace("o/r", "up/r"): answer for path, answer in self.answers.items()})
        self.answers.update({"repos/up/old": {"full_name": "up/r"}, "repos/up/r/pulls/3/files": [{"filename": "a.py"}]})
        self.pulls.append(self.pull(3, "cloud/upstream", "up/r", "0" * 40))
        self.assertEqual(self.named("--repo", "up/old", "--tell"), ["2", "3"])
        self.assertEqual(self.posts()[0][0], "repos/up/r/issues/1/comments")
        self.assertEqual(self.overlap("--repo", "up/r.git").returncode, 2)
        self.pulls.pop()
        for pull in self.pulls:
            pull["head"]["repo"]["full_name"] = "o/new"
        self.answers.update({path.replace("o/r", "o/new"): answer for path, answer in self.answers.items() if path.startswith("repos/o/r/")})
        self.answers["repos/o/r"] = {"full_name": "o/new"}
        self.assertEqual(self.named(), ["2"])

    def main_goes_on(self) -> None:
        self.git("switch", "--quiet", "--create", "main")
        self.write("theirs.py")
        self.git("update-ref", "refs/remotes/origin/main", self.committed("main goes on"))
        self.git("switch", "--quiet", "cloud/mine")

    def test_ones_own_is_every_difference_from_the_target_branch_and_nothing_a_merge_brought(self):
        self.answers["repos/o/r/pulls/1/files"] = []
        self.main_goes_on()
        self.write("c.py")
        self.committed("new")
        self.git("merge", "--quiet", "--no-commit", "main")
        self.write("in_the_merge.py")
        self.committed("merge main")
        self.git("mv", "a.py", "moved.py")
        self.git("update-ref", "refs/remotes/origin/cloud/backup", self.committed("move"))
        self.write("taken_back.py")
        self.committed("change")
        self.git("revert", "--no-edit", "HEAD")
        self.write("b.py", "untracked.py")
        self.git("add", "b.py")
        for number, name in enumerate(("theirs.py", "taken_back.py", "c.py", "in_the_merge.py", "a.py", "b.py", "untracked.py"), 2):
            self.other(number, f"cloud/{number}", [{"filename": name}])
        (self.repo / "below").mkdir()
        for folder in (self.repo, self.repo / "below"):
            self.folder = folder
            self.assertEqual(self.named(), ["4", "5", "6", "7", "8"])

    def test_git_that_cannot_tell_ones_own_work_is_never_an_answer(self):
        self.other(2, "cloud/same", [{"filename": "b.py"}])
        self.main_goes_on()
        self.write("c.py")
        self.committed("new")
        cases = {"--unshallow": ("update-ref", "refs/remotes/origin/main", self.git("commit-tree", "-m", "no parent", "HEAD^{tree}")),
                 "git fetch origin main": ("update-ref", "-d", "refs/remotes/origin/main"), "not finished": ("merge", "--no-commit", "main"),
                 "lane/x": ("switch", "--quiet", "--create", "lane/x"), "no branch": ("switch", "--quiet", "--detach")}
        for word, command in cases.items():
            with self.subTest(command=command):
                if word == "lane/x":
                    self.git("merge", "--abort")
                self.git(*command)
                done = self.overlap("--tell", "b.py")
                self.assertEqual((done.returncode, done.stdout, self.posts()), (1, "", []))
                self.assertIn(word, done.stderr)

    def test_another_agents_pull_request_is_never_taken_for_ones_own(self):
        self.other(2, "cloud/theirs", [{"filename": "a.py"}])
        self.other(3, "cloud/same", [{"filename": "b.py"}])
        self.git("switch", "--quiet", "--create", "cloud/theirs")
        self.write("b.py")
        done = self.overlap("--tell")
        self.assertEqual((done.returncode, done.stdout, self.posts()), (1, "", []))
        self.assertIn("PR 2", done.stderr)

    def test_a_head_counts_as_ones_own_once_it_is_pulled_and_after_it_is_amended(self):
        self.other(2, "cloud/same", [{"filename": "c.py"}])
        self.write("c.py")
        self.committed("not pushed yet")
        added = self.pulls[0]["head"]["sha"] = self.git("commit-tree", "-p", self.head, "-m", "update branch", f"{self.head}^{{tree}}")
        self.assertEqual(self.overlap().returncode, 1)
        self.git("merge", "--quiet", "--no-edit", added)
        self.assertEqual(self.named(), ["2"])
        self.pulls[0]["head"]["sha"] = self.git("rev-parse", "HEAD")
        self.git("commit", "--quiet", "--amend", "--message", "amended, not pushed yet")
        self.assertEqual(self.named(), ["2"])

    def test_a_list_github_cuts_off_is_no_answer(self):
        self.other(2, "cloud/huge", [{"filename": f"z/{number}"} for number in range(3000)])
        done = self.overlap()
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("PR 2", done.stderr)

    def test_the_oldest_own_pull_request_is_told_and_its_comment_stays_short(self):
        self.pulls.insert(0, self.pull(200, "cloud/mine", "o/r", self.head))
        self.answers["repos/o/r/pulls/200/files"] = []
        for number in range(100, 160):
            self.other(number, "cloud/" + "x" * 200 + str(number), [{"filename": f"docs/{file}" + "y" * 200} for file in range(40)])
        self.assertEqual(self.overlap("--tell", "docs").returncode, 3)
        [[path, body]] = self.posts()
        self.assertEqual(path, "repos/o/r/issues/1/comments")
        self.assertLess(len(body), 65536)

    def test_a_path_that_can_match_nothing_is_refused(self):
        for path in (str(self.repo / "a.py"), "../a.py", "~/a.py", "*.py", "?.py"):
            with self.subTest(path=path):
                self.assertEqual(self.overlap(path).returncode, 2)
        self.other(2, "cloud/odd", [{"filename": "~$[id].tsx"}])
        self.assertEqual(self.named("~$[id].tsx"), ["2"])

    def test_a_name_somebody_else_chose_stays_inside_its_code_span(self):
        self.other(2, "cloud/x`@all`", [{"filename": "docs/a`\n@all\U000e0101"}])
        self.overlap("--tell", "docs")
        spans = self.posts()[0][1].split("`")
        self.assertEqual([text for text in spans[::2] if "@all" in text], [])
        self.assertEqual(len(spans), 5)
        self.assertTrue(self.posts()[0][1].isascii())

    def test_before_the_own_pull_request_is_open_it_compares_with_a_named_target_and_tells_nothing(self):
        self.pulls.clear()
        self.write("b.py")
        self.git("update-ref", "refs/remotes/origin/cloud/mine", self.committed("pushed"))
        self.other(2, "cloud/planned", [{"filename": "a.py"}])
        self.other(3, "cloud/pushed", [{"filename": "b.py"}])
        self.assertEqual(self.named("--base", "main", "a.py"), ["2", "3"])
        for args in (("a.py",), ("--base", "main", "--tell", "a.py")):
            with self.subTest(args=args):
                self.assertEqual((self.overlap(*args).returncode, self.posts()), (2, []))

    def test_a_mirror_git_fetches_from_does_not_hide_the_repository(self):
        self.git("config", "url./srv/mirror/of/.insteadOf", "https://github.com/o/")
        self.other(2, "cloud/same", [{"filename": "a.py"}])
        self.assertEqual((self.overlap().returncode, self.overlap().stderr), (3, ""))

    def test_a_silent_github_is_never_no_overlap(self):
        self.other(2, "cloud/same", [])
        del self.answers["repos/o/r/pulls/2/files"]
        done = self.overlap()
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("404", done.stderr)
        self.other(3, "cloud/also", [{"filename": "a.py"}])
        done = self.overlap()
        self.assertEqual((done.returncode, done.stdout.count("PR 3")), (1, 1))


if __name__ == "__main__":
    unittest.main()
