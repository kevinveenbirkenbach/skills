from __future__ import annotations

import contextlib
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import unquote

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL = REPO_ROOT / "skills" / "kvb-create-requirement"
sys.path.insert(0, str(SKILL / "scripts"))

import next_number

FOLDER = "docs/requirements"
PAGE = re.compile(r"/pulls\?state=open&per_page=(\d+)&page=(\d+)")
TREE = re.compile(r"/git/trees/([^?/]+)\?recursive=1")
RUN = subprocess.run


def pull(number: int, base: str, *held: str) -> dict:
    """Args:
        base: the branch it goes to.
        held: every path its head commit holds; the base may have moved on.
    """
    return {"number": number, "base": base, "held": list(held)}


def answers(path: str) -> None:
    return None


class GitHub:
    """Stands in for `gh`; every other command runs for real.

    Args:
        branches: per branch the paths it holds below its root.
        pulls: the open pull requests, each made by pull().
        fails: given the asked path, the exception to raise, the text to
            print, or None for the real answer.
    """

    def __init__(self, branches: dict[str, list[str]], pulls: list[dict], fails) -> None:
        self.branches, self.pulls, self.fails = branches, pulls, fails
        self.asked: list[str] = []

    def __call__(self, argv: list[str], **options) -> subprocess.CompletedProcess:
        if argv[0] != "gh":
            return RUN(argv, **options)
        path = argv[2].removeprefix("repos/{owner}/{repo}")
        self.asked.append(path)
        failure = self.fails(path)
        if isinstance(failure, Exception):
            raise failure
        if failure is not None:
            return subprocess.CompletedProcess(argv, 0, failure, "")
        body = self.answer(path)
        if body is None:
            return subprocess.CompletedProcess(argv, 1, "", "gh: Not Found (HTTP 404)")
        return subprocess.CompletedProcess(argv, 0, json.dumps(body), "")

    def answer(self, path: str) -> dict | list | None:
        if page := PAGE.fullmatch(path):
            size, number = int(page[1]), int(page[2])
            return [{"number": one["number"], "base": {"ref": one["base"]}, "head": {"sha": f"sha{one['number']}"}} for one in self.pulls[size * (number - 1): size * number]]
        if tree := TREE.fullmatch(path):
            ref, _, folder = unquote(tree[1]).partition(":")
            heads = {f"sha{one['number']}": one["held"] for one in self.pulls}
            held = [name.removeprefix(f"{folder}/") for name in {**self.branches, **heads}[ref] if name.startswith(f"{folder}/")]
            return {"tree": [{"path": name} for name in held]} if held else None
        return {"default_branch": "main"} if path == "" else None


class NumberCase(unittest.TestCase):
    def setUp(self):
        self.fresh()

    def fresh(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()
        RUN(["git", "init", "--quiet", str(self.repo)], check=True)

    def holds(self, *names: str) -> list[str]:
        for name in names:
            (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / name).write_text("x\n", encoding="utf-8")
        return list(names)

    def run_with(self, github: GitHub, *flags: str) -> tuple[int, dict[str, str], str]:
        """Returns:
            The exit code, stdout as label and value per line, and stderr.
        """
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(next_number.subprocess, "run", github), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = next_number.main(["--repo", str(self.repo), *flags])
        lines = [re.split(r": | adds ", line, maxsplit=1) for line in out.getvalue().splitlines()]
        return code, dict(lines), err.getvalue()

    def number(self, github: GitHub, *flags: str) -> str:
        code, said, err = self.run_with(github, *flags)
        self.assertEqual((code, err), (0, ""))
        return said["number"]


class TestOpenPullRequests(NumberCase):
    def test_two_open_pull_requests_that_both_add_one_leave_the_number_behind_both(self):
        base = self.holds(f"{FOLDER}/README.md", f"{FOLDER}/001-a.md", f"{FOLDER}/002-b.md")
        github = GitHub({"main": base}, [pull(8, "main", *base, f"{FOLDER}/003-c.md"), pull(7, "main", *base, f"{FOLDER}/003-d.md"), pull(6, "main", *base, "README.md")], answers)
        code, said, err = self.run_with(github)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(said, {"number": "004", "branches read": "main", "pull requests read": "#8, #7, #6", "#8": "003", "#7": "003", "folder": FOLDER})

    def test_every_page_of_the_open_pull_requests_counts(self):
        base = self.holds(f"{FOLDER}/1-a.md")
        github = GitHub({"main": base}, [pull(number, "main") for number in range(300, 199, -1)] + [pull(9, "main", f"{FOLDER}/40-old.md")], answers)
        self.assertEqual(self.number(github), "41")

    def test_a_branch_that_moved_on_and_the_base_of_another_pull_request_count(self):
        base = self.holds(f"{FOLDER}/001-a.md")
        merged = GitHub({"main": [*base, f"{FOLDER}/002-merged.md"]}, [], answers)
        self.assertEqual(self.number(merged), "003")
        released = GitHub({"main": base, "release/v2": [*base, f"{FOLDER}/006-released.md"]}, [pull(3, "release/v2", *base)], answers)
        self.assertEqual(self.number(released), "007")

    def test_a_pull_request_without_the_folder_adds_nothing(self):
        base = self.holds(f"{FOLDER}/001-a.md")
        github = GitHub({"main": base, "pages": ["index.html"]}, [pull(5, "pages", "style.css")], answers)
        self.assertEqual(self.number(github), "002")


class TestTheProjectsNaming(NumberCase):
    def test_a_gap_stays_a_gap(self):
        base = self.holds(f"{FOLDER}/001-a.md", f"{FOLDER}/002-b.md", f"{FOLDER}/005-e.md")
        self.assertEqual(self.number(GitHub({"main": base}, [], answers)), "006")

    def test_the_index_of_a_folder_is_no_document(self):
        base = self.holds(f"{FOLDER}/README.md", f"{FOLDER}/area/index.md", f"{FOLDER}/1-a.md")
        self.assertEqual(self.number(GitHub({"main": base}, [], answers)), "2")

    def test_prefix_and_width_follow_the_documents(self):
        for last, expected in (("REQ-0099-a.md", "REQ-0100"), ("099-a.md", "100"), ("9-a.md", "10"), ("req_7.md", "req_8"), ("areas/ui/012-a.md", "013")):
            with self.subTest(last=last):
                self.fresh()
                base = self.holds(f"{FOLDER}/{last}")
                self.assertEqual(self.number(GitHub({"main": base}, [], answers)), expected)

    def test_a_project_without_numbers_gets_none_and_the_reason(self):
        for names, reason in (
            ([f"{FOLDER}/login.md", f"{FOLDER}/oauth2-login.md"], "0 of 2 documents"),
            ([f"{FOLDER}/2026-12-23-login.md", f"{FOLDER}/2026-12-24-logout.md"], "0 of 2 documents"),
            ([f"{FOLDER}/login.md", f"{FOLDER}/logout.md", f"{FOLDER}/3-steps.md"], "1 of 3 documents"),
            (["README.md"], "--folder"),
        ):
            with self.subTest(names=names):
                self.fresh()
                github = GitHub({"main": self.holds(*names)}, [], answers)
                code, said, err = self.run_with(github)
                self.assertEqual((code, said["number"], err, github.asked), (0, "none", "", []))
                self.assertIn(reason, said["reason"])

    def test_several_folders_are_refused_until_one_is_named(self):
        base = self.holds("app/requirements/3-a.md", "lib/requirements/8-b.md")
        github = GitHub({"main": base}, [], answers)
        code, said, err = self.run_with(github)
        self.assertEqual((code, said), (2, {}))
        self.assertIn("app/requirements, lib/requirements", err)
        self.assertEqual(self.number(github, "--folder", "app/requirements/"), "4")

    def test_a_folder_without_a_checkout_is_refused(self):
        with tempfile.TemporaryDirectory() as plain:
            self.repo = Path(plain)
            code, said, err = self.run_with(GitHub({}, [], answers))
        self.assertEqual((code, said), (2, {}))
        self.assertIn("no git checkout", err)


class TestSilentGitHub(NumberCase):
    def test_a_silent_github_gives_the_number_of_the_checkout_plus_one_and_a_warning(self):
        base = self.holds(f"{FOLDER}/001-a.md", f"{FOLDER}/002-b.md")
        for failure in (FileNotFoundError("gh"), subprocess.TimeoutExpired("gh", 30), "<html>busy</html>"):
            with self.subTest(failure=failure):
                github = GitHub({"main": base}, [pull(4, "main", f"{FOLDER}/009-x.md")], lambda path, failure=failure: failure)
                code, said, err = self.run_with(github)
                self.assertEqual((code, said["number"], said["pull requests read"]), (0, "003", "none"))
                self.assertTrue(err.startswith("warning: "), err)

    def test_what_was_read_before_github_fell_silent_still_counts_and_the_warning_names_the_call(self):
        base = self.holds(f"{FOLDER}/001-a.md")
        github = GitHub({"main": base}, [pull(6, "main", f"{FOLDER}/004-x.md"), pull(5, "main", f"{FOLDER}/009-y.md")], lambda path: OSError("gone") if "sha5" in path else None)
        code, said, err = self.run_with(github)
        self.assertEqual((code, said["number"], said["pull requests read"]), (0, "005", "#6"))
        self.assertIn("sha5", err)

    def test_a_repository_github_does_not_know_is_a_warning_too(self):
        base = self.holds(f"{FOLDER}/001-a.md")
        github = GitHub({"main": base}, [], answers)
        github.answer = lambda path: None
        code, said, err = self.run_with(github)
        self.assertEqual((code, said["number"]), (0, "002"))
        self.assertIn("HTTP 404", err)


class TestCloudInstall(unittest.TestCase):
    def test_the_installer_of_the_cloud_takes_the_skill_with_its_script_and_its_cloud_rules(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            (base / "skills").mkdir()
            (base / "skills" / SKILL.name).symlink_to(SKILL)
            (base / "cloud.json").write_text(json.dumps({"third_party": [], "exclude": []}), encoding="utf-8")
            argv = [sys.executable, "-I", str(REPO_ROOT / "cloud" / "install.py"), "--skills", str(base / "skills"), "--third", str(base), "--config", str(base / "cloud.json"),
                    "--contract", str(REPO_ROOT / "cloud" / "CLAUDE.md"), "--home", str(base / "home")]
            done = RUN(argv, capture_output=True, text=True, check=False, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)
            installed = base / "home" / ".claude" / "skills" / SKILL.name
            self.assertEqual({path.relative_to(installed).as_posix() for path in installed.rglob("*") if path.is_file()}, {"SKILL.md", "cloud.md", "scripts/next_number.py"})


if __name__ == "__main__":
    unittest.main()
