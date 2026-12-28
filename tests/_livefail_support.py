from __future__ import annotations

import collections
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[1] / "skills"
LIVEFAIL = SKILLS / "kvb-org-queue" / "pytest_plugin" / "livefail.py"
LOADER = LIVEFAIL.with_name("loader.py")
SAFEPLACE = LIVEFAIL.with_name("safeplace.py")
LEAKS = SKILLS / "kvb-check-leaks" / "scripts" / "leaks.py"
COUNCIL = SKILLS / "kvb-org-organize" / "scripts"
PROGRAMS = Path(__file__).with_name("fixtures") / "livefail"
SECONDS = re.compile(r"\d+\.\d+s")
DEADLINE = 60
FAILURES = collections.Counter([
    ("test_made.py::test_fails", "call", "assert 1 == 2"),
    ("test_made.py::test_setup_fails", "setup", "RuntimeError: no database"),
    ("test_made.py::TestParts::test_parts (part=nut)", "call", "AssertionError: 'nut' != 'bolt'"),
])
XDIST = unittest.skipUnless(importlib.util.find_spec("xdist"), "needs pytest-xdist")


def random_text(length: int) -> str:
    return "".join("aB3dE5gH7jK9mN1pQ2rS4tU6"[index * 7 % 24] for index in range(length))


def pieces_of(value: str, text: str) -> list[str]:
    return [value[at:at + 8] for at in range(len(value) - 7) if value[at:at + 8] in text]


def load(source: Path):
    spec = importlib.util.spec_from_file_location("livefail_under_test", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def named(rows: list[dict]) -> collections.Counter:
    """Returns:
        How often each failure stands in rows, without the quotes of a
        subtest's parameter: pytest 9.1 doubles them through pytest-xdist.
    """
    return collections.Counter((re.sub("[\"']", "", row["test"]), row["phase"], row["error"].splitlines()[0]) for row in rows)


@unittest.skipUnless(importlib.util.find_spec("pytest"), "needs pytest")
class LivefailCase(unittest.TestCase):
    def setUp(self) -> None:
        """Makes the folder of a run with a pytest.ini, as pytest else takes that of the folder of all users."""
        kept = tempfile.TemporaryDirectory()
        self.addCleanup(kept.cleanup)
        self.folder = Path(kept.name).resolve() / "made"
        self.folder.mkdir()
        (self.folder / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
        self.live = self.folder.parent / "live.jsonl"
        self.state = self.folder.parent / "state"
        self.state.mkdir(0o700)
        home = unittest.mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(self.state)})
        home.start()
        self.addCleanup(home.stop)
        path = os.pathsep.join(entry for entry in os.environ.get("PYTHONPATH", "").split(os.pathsep) if not Path(entry, "livefail.py").exists())
        self.plain = {key: value for key, value in os.environ.items() if not key.startswith(("PYTEST_", "KVB_LIVEFAIL", "PYTHONPATH", "PY_COLORS", "FORCE_COLOR"))}
        if path:
            self.plain["PYTHONPATH"] = path

    def made(self, *programs: str) -> None:
        """Args:
            programs: files of PROGRAMS, together the one test module of the run.
        """
        (self.folder / "test_made.py").write_bytes(b"".join((PROGRAMS / program).read_bytes() for program in programs))

    def also_made(self, program: str, name: str) -> None:
        shutil.copyfile(PROGRAMS / program, self.folder / name)

    def command(self, *args: str) -> list[str]:
        return [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *args]

    def loaded(self, live: Path | None) -> dict[str, str]:
        given = {} if live is None else {"KVB_LIVEFAIL": str(live)}
        return {**self.plain, "PYTHONPATH": str(LIVEFAIL.parent), **given}

    def run_made(self, *args: str, env: dict[str, str]) -> subprocess.CompletedProcess:
        return subprocess.run(self.command(*args), cwd=self.folder, env=env, capture_output=True, text=True, errors="backslashreplace", check=False, timeout=DEADLINE)

    def rows(self) -> list[dict]:
        return [json.loads(line) for line in self.live.read_text(encoding="utf-8").splitlines()] if self.live.exists() else []
