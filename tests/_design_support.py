"""A small site under test, the pictures of its pages and the program that judges them."""

from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

from review_support import GIT_ENV, git

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL = REPO_ROOT / "skills" / "kvb-check-design"
REVIEW = REPO_ROOT / "skills" / "kvb-code-review" / "scripts"
PROGRAM = SKILL / "scripts" / "design.py"
CAMERA = REPO_ROOT / "tests" / "fixtures" / "design" / "camera.py"
PAGE = "site/index.html"
STYLE = "site/look.css"
NAMES_CAMERA = ".design.json"
FINE = {"findings": [], "problem": None, "skipped": None}
SITE = {
    NAMES_CAMERA: json.dumps({"camera": [sys.executable, "-I", str(CAMERA)]}),
    PAGE: '<!doctype html><title>Shop</title><link rel="stylesheet" href="look.css"><script src="act.js"></script><h1>Shop</h1>\n',
    "site/about.html": "<!doctype html><title>About</title><h1>About</h1>\n",
    STYLE: "h1 { color: teal; }\n",
    "site/act.js": "document.title = 'Shop';\n",
    "README.md": "# Shop\n",
}


def module(name: str) -> ModuleType:
    """Args:
        name: a module of the program, or one of the review it uses.
    """
    for folder in (str(PROGRAM.parent), str(REVIEW)):
        if folder not in sys.path:
            sys.path.append(folder)
    return importlib.import_module(name)


def answer(mark: int, **odd: object) -> dict:
    """Args:
        mark: what every mark is.
        odd: per name of a mark the number, or the parts, it has instead.
    """
    entry = {"mark": mark, "view": "wide-light", "place": "left column", "sentence": "In the left column the lines stand even."}
    found = {name: dict(entry) for name in module("look.marks").MARKS}
    for name, other in odd.items():
        found[name].update(other if isinstance(other, dict) else {"mark": other})
    return found


class DesignCase(unittest.TestCase):
    program = PROGRAM
    switch = ("--own",)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.root), "AGENTS_COUNCIL_ROOT": str(self.root / "council"), **GIT_ENV}
        git(self.repo, "init", "-q", "-b", "main")
        self.base = self.commit(SITE)

    def commit(self, files: dict[str, str | None]) -> str:
        """Args:
            files: per path its text, None to delete it.

        Returns:
            The new commit.
        """
        for name, text in files.items():
            path = self.repo / name
            if text is None:
                path.unlink()
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "state")
        return git(self.repo, "rev-parse", "HEAD").strip()

    def call(self, step: str, *options: str) -> subprocess.CompletedProcess:
        """Args:
            step: of design.py, over everything since self.base; take gets
                self.switch.
        """
        own, command = (options[:options.index("--")], options[options.index("--"):]) if "--" in options else (options, ())
        ends = ["--base", self.base, "--head", "HEAD"]
        argv = [sys.executable, "-I", str(self.program), step, "--repo", str(self.repo), *([] if {"--base", "--judged"} & set(own) else ends), *(self.switch if step == "take" else ()), *own, *command]
        return subprocess.run(argv, env=self.env, capture_output=True, text=True, timeout=120, check=False)

    def ok(self, step: str, *options: str) -> str:
        done = self.call(step, *options)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def stopped(self, step: str, *options: str, words: tuple[str, ...]) -> None:
        done = self.call(step, *options)
        self.assertEqual((done.returncode, len(done.stderr.splitlines())), (1, 1), done.stderr)
        for word in words:
            self.assertIn(word, done.stderr)

    def take(self, *states: str) -> None:
        """Args:
            states: before, after or both; the stand-in camera draws the text
                of a page and of its style, so an equal page gives equal
                pictures.
        """
        for state in states:
            self.ok("take", "--state", state, "--", sys.executable, "-I", str(CAMERA))

    def report(self) -> dict:
        return json.loads(self.ok("check"))

    def total(self, state: str) -> str:
        return module("look.pictures").total(self.repo / "build" / "design" / state / PAGE)

    def sets(self) -> dict[str, Path]:
        """Returns:
            Per sum the brief asks for the folder of its pictures.
        """
        found = {}
        for part in self.ok("brief").split("## Pictures ")[1:]:
            lines = part.split("\n")
            found[lines[0]] = Path(lines[2].removeprefix("- ")).parent
        return found

    def record(self, answers: dict) -> str:
        path = self.root / "marks.json"
        path.write_text(json.dumps(answers), encoding="utf-8")
        return self.ok("record", "--marks", str(path))

    def judge(self, before: dict, after: dict) -> None:
        """Args:
            before: the answer() for each page as it was.
            after: the one for each page as it is.
        """
        self.record({digest: before if digest == self.total("before") else after for digest in self.sets()})
