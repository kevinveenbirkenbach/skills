from __future__ import annotations

import ast
import contextlib
import io
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

from cloud_skills.realset import CLOUD, REPO_ROOT, install

sys.path[:0] = [str(CLOUD / "agent"), str(REPO_ROOT / "skills" / "kvb-org-parallel" / "scripts"), str(REPO_ROOT / "skills" / "kvb-org-route" / "scripts")]
import cloudlanes
import holder
import place
import words

CALL = re.compile(r"`cloud-agent ([^`]+)`|^ *cloud-agent ((?:.*\\\n)*.+)$", re.MULTILINE)
CHOICE = re.compile(r"([\w-]+)(?:\|[\w-]+)+")
BESIDE = re.compile(r"\$\{CLAUDE_SKILL_DIR\}/(\w[\w./-]*\w)(?=[`\s])")
NEXT_DOOR = re.compile(r"\$\{CLAUDE_SKILL_DIR\}/(\.\./\w[\w./-]*\w)(?=[`\s])")


def files(root: Path) -> set[str]:
    return {path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file() and "__pycache__" not in path.parts}


def runs_in_cloud(page: Path) -> object:
    """Returns:
        What the head of a SKILL.md gives as cloud: in its metadata, None
        without one.
    """
    head = yaml.safe_load(page.read_text(encoding="utf-8").split("---\n", 2)[1])
    return head["metadata"].get("cloud") if "metadata" in head else None


def silent(skills: Path) -> list[str]:
    """Returns:
        The skills whose head says neither cloud: true nor cloud: false.
    """
    return sorted(page.parent.name for page in skills.glob("*/SKILL.md") if not isinstance(runs_in_cloud(page), bool))


def filled(call: str) -> list[str]:
    """Returns:
        The words of a call as a page writes it, with 1 for each placeholder,
        the first of its choices and without what stands in brackets.
    """
    plain = re.sub(r"\$\(cat <[^>]*>\)|<[^>]*>", "1", re.sub(r"\[[^]]*\]|\\\n", "", call))
    return shlex.split(CHOICE.sub(r"\1", plain))


def by_name(node: ast.stmt | ast.Call) -> list[str]:
    """Returns:
        The neighbour a call of sibling() loads by its name.
    """
    named = isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "sibling"
    return [word.value for word in node.args if isinstance(word, ast.Constant)] if named else []


def imported(node: ast.stmt | ast.Call) -> list[str]:
    """Returns:
        The modules a statement imports, or the neighbour a call of sibling() loads.
    """
    if isinstance(node, ast.ImportFrom) and node.module:
        return [node.module]
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    return by_name(node)


class TestRealSet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.skills = install(Path(tmp.name))

    def test_every_skill_says_where_it_runs(self):
        self.assertEqual(silent(REPO_ROOT / "skills"), [])

    def test_a_skill_that_does_not_say_where_it_runs_is_named(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, head in {"laptop": "metadata:\n  cloud: false\n", "quiet": "", "text": "description: >\n  cloud: true\n", "maybe": "metadata:\n  cloud: later\n"}.items():
                page = Path(folder) / name / "SKILL.md"
                page.parent.mkdir()
                page.write_text(f"---\nname: {name}\n{head}---\nText\n", encoding="utf-8")
            self.assertEqual(silent(Path(folder)), ["maybe", "quiet", "text"])

    def test_every_marked_skill_arrives_with_all_its_files_but_the_excluded_ones(self):
        config = json.loads((CLOUD / "cloud.json").read_text(encoding="utf-8"))
        marked = [page.parent for page in (REPO_ROOT / "skills").glob("*/SKILL.md") if runs_in_cloud(page) is True]
        self.assertTrue(marked)
        wanted = {f"{skill.name}/{name}" for skill in marked for name in files(skill)} - set(config["exclude"])
        self.assertEqual(files(self.skills), wanted | set(config["carry"]))

    def test_nobody_starts_an_agent_on_a_branch_it_could_not_open(self):
        for branch, known in (("feature/vpn-proof", True), ("fix/a.b/c_d", True), ("feature/VPN-proof", False), ("cloud/vpn", False), ("feature/", False)):
            with self.subTest(branch=branch):
                told = [re.fullmatch(cloudlanes.OWN_BRANCH, branch), place.BRANCH.fullmatch(branch), words.BRANCH.fullmatch(branch)]
                self.assertEqual([bool(each) for each in told], [known] * 3)
        self.assertFalse(place.BRANCH.fullmatch("update/flake.lock") or words.BRANCH.fullmatch("update/flake.lock"))

    def test_a_skill_with_a_page_for_the_cloud_is_marked_for_it(self):
        pages = {page.parent.name for page in (REPO_ROOT / "skills").glob("*/cloud.md")}
        self.assertEqual(pages - {path.name for path in self.skills.iterdir()}, set())

    def test_every_file_a_page_sends_a_cloud_agent_to_is_there(self):
        pages = list(self.skills.glob("*/*.md"))
        self.assertTrue(any(BESIDE.search(page.read_text(encoding="utf-8")) for page in pages))
        for page in pages:
            text = page.read_text(encoding="utf-8")
            for name in BESIDE.findall(text) + (NEXT_DOOR.findall(text) if page.name == "cloud.md" else []):
                with self.subTest(page=f"{page.parent.name}/{page.name}", names=name):
                    self.assertTrue((page.parent / name).exists())

    def test_no_program_imports_a_neighbour_that_stays_on_the_laptop(self):
        scripts = list(self.skills.glob("*/scripts/**/*.py"))
        self.assertTrue(any(imported(node) for script in scripts for node in ast.parse(script.read_text(encoding="utf-8")).body))
        for script in scripts:
            near = script.parents[script.parent.name == "parts"]
            beside = REPO_ROOT / "skills" / near.relative_to(self.skills)
            tree = ast.parse(script.read_text(encoding="utf-8"))
            for node in [*tree.body, *(call for call in ast.walk(tree) if isinstance(call, ast.Call))]:
                for name in imported(node):
                    with self.subTest(script=script.relative_to(self.skills).as_posix(), name=name):
                        self.assertTrue((near / f"{name}.py").exists() or not (beside / f"{name}.py").exists())

    def test_the_programs_need_no_checkout_of_these_skills(self):
        calls = (("kvb-org-rasci/scripts/rasci.py", "set", "topic", "--objective", "a goal"), ("kvb-org-rasci/scripts/rasci.py", "set", "topic", "--status", "done"),
                 ("kvb-git-merge-fix/scripts/aware.py", "index"),
                 ("kvb-org-organize/scripts/councilroot.py", "migrate"),
                 ("kvb-check-score/scripts/score.py", "--fix", "95", "--break", "2", "--efficiency", "-", "--speed", "-", "--security", "100", "--critical", "0"),
                 ("kvb-org-route/scripts/route.py", "resolve", "spec-fix", "--harness", "claude-code", "--caller", "opus", "--files", "a.py", "--log", "a package"),
                 ("kvb-org-perform/scripts/log.py", "feedback", "--description", "a package", "--completed", "yes", "--tests", "pass", "--redo", "no"),
                 ("kvb-org-perform/scripts/log.py", "run", "--description", "a package", "--minutes", "1", "--tokens", "unknown", "--outcome", "ok"))
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder) / "work"
            subprocess.run(["git", "init", "--quiet", work], check=True, timeout=60)
            for script, *said in calls:
                with self.subTest(script=script, said=said[0]):
                    env = {"HOME": folder, "PATH": os.environ["PATH"], "CLAUDE_CODE_REMOTE": "true", "CLAUDE_CODE_SESSION_ID": "11111111-2222-3333-4444-555555555555"}
                    done = subprocess.run([sys.executable, self.skills / script, *said], cwd=work, env=env,
                                          capture_output=True, text=True, check=False, timeout=60)
                    self.assertEqual(done.returncode, 0, done.stderr)

    def test_the_tool_takes_every_call_as_a_page_writes_it(self):
        parser, seen = words.parser(), set()
        for page in [CLOUD / "CLAUDE.md", *self.skills.glob("*/cloud.md")]:
            for found in CALL.finditer(page.read_text(encoding="utf-8")):
                call = filled(found[1] or found[2])
                if len(call) == 1 and call[0] not in holder.WHILE_STOPPED:
                    continue
                seen.add(call[0])
                with self.subTest(page=page.parent.name, call=call), contextlib.redirect_stderr(io.StringIO()) as said:
                    try:
                        parser.parse_args(call)
                    except SystemExit:
                        self.fail(said.getvalue())
        self.assertLessEqual({"ask", "publish", "step", "skill"}, seen)


if __name__ == "__main__":
    unittest.main()
