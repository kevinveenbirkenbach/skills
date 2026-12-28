from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest.mock
from pathlib import Path
from types import ModuleType

mock = unittest.mock
importlib.import_module("hub_support")


REPO_ROOT = Path(__file__).resolve().parents[1]
ORGANIZE = REPO_ROOT / "skills" / "kvb-org-organize" / "scripts"
COUNCIL_ROOT = ORGANIZE / "councilroot.py"
QUEUE = REPO_ROOT / "skills" / "kvb-org-queue" / "scripts" / "queue.py"


def load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def rows(path: Path) -> list[str]:
    return [json.loads(line)["id"] for line in path.read_text(encoding="utf-8").splitlines()]


class Home(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home = self.base / "home"
        self.home.mkdir()
        patch = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        patch.start()
        self.addCleanup(patch.stop)
        for name in ("AGENTS_COUNCIL_ROOT", "XDG_STATE_HOME"):
            os.environ.pop(name, None)
        self.durable = self.home / ".local" / "state" / "agents-council"
        self.shared = self.home / ".local" / "state" / "agents-shared"
        self.councilroot = load(COUNCIL_ROOT, f"test_councilroot_{id(self)}")
        self.mover = self.councilroot.sibling("parts/councilmove")

    def cli(self, *args: str, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(COUNCIL_ROOT), *args], env={"PATH": os.environ["PATH"], "HOME": str(self.home), **env},
            capture_output=True, text=True, check=False,
        )
