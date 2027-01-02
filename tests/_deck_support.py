"""A deck under test: its content, its record and the program that builds it."""

from __future__ import annotations

import copy
import html
import importlib
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL = REPO_ROOT / "skills" / "kvb-create-deck"
PROGRAM = SKILL / "scripts" / "deck.py"
RECORD = REPO_ROOT / "tests" / "fixtures" / "deck" / "pull-185"
CONTENT = SKILL / "content" / "185-more-time.yml"
SIDE = re.compile(r'<div class="in side" lang="(de|en)">(.*?)(?=<div class="in side"|<aside|\Z)', re.DOTALL)
SLIDE = re.compile(r'<section class="slide[^"]*" id="([^"]+)">(.*?)</section>', re.DOTALL)
TAG = re.compile(r"<[^>]+>")


def shown(part: str) -> str:
    return html.unescape(" ".join(TAG.sub(" ", part).split()))


def sides(page: str, name: str) -> dict[str, str]:
    """Returns:
        What a slide says, per language.
    """
    return {language: shown(part) for language, part in SIDE.findall(dict(SLIDE.findall(page))[name])}


def module(name: str) -> ModuleType:
    """Args:
        name: a module of the deck program.
    """
    folder = str(PROGRAM.parent)
    if folder not in sys.path:
        sys.path.append(folder)
    return importlib.import_module(name)


class DeckCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "out"
        self.content = yaml.safe_load(CONTENT.read_text(encoding="utf-8"))

    def slide(self, name: str) -> dict:
        return next(slide for slide in self.content["slides"] if slide["id"] == name)

    def changed(self, name: str, **parts: object) -> None:
        self.slide(name).update(copy.deepcopy(parts))

    def recorded(self, **facts: object) -> tuple[str, ...]:
        """Returns:
            The options that build from RECORD with these facts in place of its own.
        """
        record = self.root / "record"
        record.mkdir(exist_ok=True)
        (record / "change.diff").write_bytes((RECORD / "change.diff").read_bytes())
        (record / "pull.json").write_text(json.dumps({**json.loads((RECORD / "pull.json").read_text(encoding="utf-8")), **facts}), encoding="utf-8")
        return "--record", str(record)

    def build(self, *options: str, env: dict[str, str] | None = None, bare: bool = False) -> subprocess.CompletedProcess:
        """Args:
            options: of deck.py; RECORD is the change unless they name one.
            bare: whether the deck has no change at all.
        """
        source = self.root / "deck.yml"
        source.write_text(yaml.safe_dump(self.content, allow_unicode=True, sort_keys=False), encoding="utf-8")
        change = [] if bare or {"--pull", "--record"} & set(options) else ["--record", str(RECORD)]
        argv = [sys.executable, "-I", str(PROGRAM), str(source), "--out", str(self.out), *change, *options]
        return subprocess.run(argv, capture_output=True, text=True, timeout=120, check=False, env=env)

    def page(self, *options: str) -> str:
        done = self.build(*options)
        self.assertEqual(done.returncode, 0, done.stderr)
        return (self.out / "deck.html").read_text(encoding="utf-8")

    def stopped(self, *words: str, options: tuple[str, ...] = (), bare: bool = False) -> str:
        """Returns:
            The line of a build that ends with 1, holds the words and leaves no deck.
        """
        done = self.build(*options, bare=bare)
        self.assertEqual((done.returncode, done.stdout), (1, ""), done.stderr)
        for word in words:
            self.assertIn(word, done.stderr)
        self.assertEqual(len(done.stderr.splitlines()), 1, done.stderr)
        self.assertFalse((self.out / "deck.html").exists())
        return done.stderr
