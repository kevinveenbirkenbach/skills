"""A copy of the files that hold pinned versions, and stand-ins for what raises them."""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cloud"))
import raise_pins

MOVED = "f" * 40
LONG_AGO = "2020-01-01T00:00:00Z"


class RaiseCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "repository"
        self.text = Path(tmp.name) / "pins.md"
        for path in {path for paths in raise_pins.FILES.values() for path in paths}:
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / path, self.root / path)
        self.before = self.tools()
        self.tags = self.tagged(self.before["quality"]["releases"])
        self.answers = {name: self.before["programs"][name]["version"] for names in raise_pins.PARTS.values() for name in names}
        self.times: dict[str, str] = {}
        self.taken_back: set[str] = set()
        self.ran: list[tuple[list[str], str]] = []
        self.broken = ""
        self.compiled = "the new list\n"
        self.made = dict.fromkeys(("requirements-ci.txt", "tools/package-lock.json"), "made anew\n")
        for name, stand_in in (("ROOT", self.root), ("printed", self.printed), ("dated", self.dated), ("scanners", lambda _tools: {"trivy": "99.1.0"})):
            self.enterContext(unittest.mock.patch.object(raise_pins, name, stand_in))

    @staticmethod
    def tagged(releases: dict[str, str]) -> list[str]:
        return [f"{commit}\trefs/tags/v{version}" for version, commit in releases.items()]

    def dated(self, name: str) -> tuple[str, dict[str, str]]:
        held = {} if name in self.taken_back else {self.before["programs"][name]["version"]: LONG_AGO}
        return self.answers[name], {**held, self.answers[name]: LONG_AGO, **self.times}

    def printed(self, words: list[str], folder: Path, given: str) -> str:
        if words[0] == "git":
            return "\n".join(self.tags) + "\n"
        self.ran.append((words, given))
        if words[0] == self.broken:
            raise subprocess.CalledProcessError(1, words)
        for name, path in (("-o", "requirements-ci.txt"), ("--package-lock-only", "tools/package-lock.json")):
            if name in words:
                (folder / path).write_text(self.made[path], encoding="utf-8")
        return self.compiled

    def tools(self) -> dict:
        return json.loads((self.root / raise_pins.TOOLS).read_text(encoding="utf-8"))

    def files(self) -> dict[str, bytes]:
        return {str(path.relative_to(self.root)): path.read_bytes() for path in self.root.rglob("*") if path.is_file()}

    def raised(self, part: str) -> tuple[int, str]:
        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            return raise_pins.main([part, str(self.text)]), said.getvalue()

    def read(self, path: str) -> str:
        return (self.root / path).read_text(encoding="utf-8")
