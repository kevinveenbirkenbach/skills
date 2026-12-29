from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest.mock
from pathlib import Path

mock = unittest.mock
REPO_ROOT = Path(__file__).resolve().parents[1]
PRINTF = shutil.which("printf")
WATCH =REPO_ROOT / "skills" / "kvb-org-organize" / "scripts" / "watch.py"
SHIPPED = REPO_ROOT / "skills" / "kvb-org-organize" / "config.default.json"
DEFAULT = json.loads(SHIPPED.read_text(encoding="utf-8"))
LIMITS = DEFAULT["thresholds_gb"]
OPEN_MEMORY = {
    "available": -1, "swap_free": -1, "psi_some": 1000, "psi_full": 1000, "swap_out_mb_min": 1e9, "container_swap_gb": 1e9,
}
SHUT_MEMORY = {"available": 101, "swap_free": 101, "psi_some": 0, "psi_full": 0, "swap_out_mb_min": 0, "container_swap_gb": 0}
LIVE_MEMORY = DEFAULT["memory_limits"]
BROWSER_IMPORTS = {
    "seleniumbase": "from seleniumbase import BaseCase", "nodriver": "import nodriver",
    "DrissionPage": "from DrissionPage import ChromiumPage", "splinter": "from splinter import Browser",
    "helium": "from helium import start_chrome", "camoufox": "from camoufox.sync_api import Camoufox",
}
PACKAGE_SCRIPTS = {
    "e2e": "playwright test", "test:e2e": "cypress run", "lint": "eslint .", "build": "vite build", "dev": "vite",
    "cy:run": "cypress run", "cy": "start-server-and-test dev http://localhost:3000 cy:run",
    "both": 'concurrently "npm:dev" "cypress run"', "pree2e2": "cypress run", "e2e2": "echo ok", "loop": "yarn loop",
}
OLD_MEMORY = {
    "warn": {"available": 15, "swap_free": 40, "psi_full": 5, "container_swap_gb": 4},
    "stop": {"available": 8, "swap_free": 10, "psi_full": 10, "container_swap_gb": 16},
}
CALM = {
    "available": 50.0, "swap_free": 80.0, "psi_some": 1.0, "psi_full": 0.0, "swap_out_mb_min": None, "container_swap_gb": 0.0,
}
PAGE = 4096


def _load():
    spec = importlib.util.spec_from_file_location("watch", WATCH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


REPO_FILES = (
    ("tests/__init__.py", ""),
    ("tests/test_unit.py", "import unittest\n"),
    ("tests/helper.py", "from playwright.sync_api import sync_playwright\n"),
    ("tests/test_indirect.py", "from tests import helper\n"),
    ("tests/test_relative.py", "from .helper import sync_playwright\n"),
    ("tests/test_beside.py", "import helper\n"),
    ("tests/test_fixture.py", "def test_home(page):\n    page.goto('/')\n"),
    ("tests/test_dynamic.py", "import importlib\nimportlib.import_module('playwright.sync_api')\n"),
    ("tests/test_dunder.py", "__import__('playwright')\n"),
    ("tests/test_suite_runner.py", "def load_tests(loader, tests, pattern):\n    return loader.discover('.')\n"),
    ("tests/test_chain.py", "import deep.a\n"),
    ("tests/test_cyclic.py", "import loop.a\n"),
    ("deep/__init__.py", ""),
    ("deep/a.py", "from deep import b\n"),
    ("deep/b.py", "import playwright\n"),
    ("loop/__init__.py", ""),
    ("loop/a.py", "from loop import b\n"),
    ("loop/b.py", "from loop import a\n"),
    ("tests/fx/conftest.py", (
        "import pytest\n\n\n@pytest.fixture\ndef logged_in(page):\n    return page\n\n\n"
        "@pytest.fixture\ndef admin(logged_in):\n    return logged_in\n"
    )),
    ("tests/fx/test_admin.py", "def test_panel(admin):\n    assert admin\n"),
    ("tests/local_fixture.py", (
        "import pytest\n\n\n@pytest.fixture\ndef shop(page):\n    return page\n\n\ndef test_cart(shop):\n    assert shop\n"
    )),
    ("tests/test_selenium.py", "from selenium import webdriver\n"),
    ("tests/test_named.py", "import playwright_report\n"),
    ("playwright_report.py", "VALUE = 1\n"),
    ("web/conftest.py", "pytest_plugins = ['pytest_playwright']\n"),
    ("web/test_plain.py", "import unittest\n"),
    ("workers/pytest.ini", "[pytest]\naddopts = -n 4\n"),
    ("workers/test_x.py", "import unittest\n"),
    ("pyproject.toml", "[tool.pytest.ini_options]\npythonpath = [\n  'src',\n]\n"),
    ("src/app/__init__.py", ""),
    ("src/app/browser.py", "from playwright.sync_api import sync_playwright\n"),
    ("tests/test_src_layout.py", "from app.browser import sync_playwright\n"),
    ("tests/ui/conftest.py", (
        "import pytest\n\n\n@pytest.fixture(autouse=True)\ndef _login(page):\n    page.goto('/login')\n"
    )),
    ("tests/ui/test_autouse.py", "def test_home():\n    assert True\n"),
    ("tests/pl/conftest.py", "pytest_plugins = ['fixtures_browser']\n"),
    ("tests/pl/fixtures_browser.py", (
        "import pytest\nfrom playwright.sync_api import sync_playwright\n\n\n@pytest.fixture\ndef shop():\n"
        "    return sync_playwright().start()\n"
    )),
    ("tests/pl/test_plugin.py", "def test_x(shop):\n    assert shop\n"),
    ("tests/uf/test_usefixtures.py", "import pytest\n\n\n@pytest.mark.usefixtures('page')\ndef test_x():\n    assert True\n"),
    ("tests/rq/test_request.py", "def test_x(request):\n    request.getfixturevalue('page').goto('/')\n"),
    ("tests/bm/test_bigmod.py", "import bigmod\n"),
    ("tests/bm/bigmod.py", "x = 1\n" * 200_000 + "from playwright.sync_api import sync_playwright\n"),
    ("tests/ct/test_ct.spec.ts", "import { test } from '@playwright/experimental-ct-react';\n"),
    ("tests/rc/conftest.py", (
        "import pytest\n\n\n@pytest.fixture(autouse=True)\ndef _login(request):\n"
        "    request.getfixturevalue('page').goto('/')\n"
    )),
    ("tests/dy/conftest.py", (
        "import pytest\n\n\n@pytest.fixture(autouse=True)\ndef _login(request):\n"
        "    request.getfixturevalue('pa' + 'ge').goto('/')\n"
    )),
    ("tests/lb/conftest.py", (
        "import pytest\n\n\n@pytest.fixture(autouse=True)\ndef _go(launch_browser):\n    launch_browser().new_page()\n"
    )),
    ("tests/pr/conftest.py", "pytest_plugins = ['req_plugin']\n"),
    ("tests/pr/req_plugin.py", (
        "import pytest\n\n\n@pytest.fixture(autouse=True)\ndef shop(request):\n"
        "    return request.getfixturevalue('page')\n"
    )),
    *((f"tests/{folder}/test_x.py", "def test_x():\n    assert True\n") for folder in ("rc", "dy", "lb", "pr")),
    ("tools/chromium.mjs", "const pw = require('playwright-chromium');\n"),
    ("tools/pup.mjs", "import puppeteer from 'puppeteer-core';\n"),
    ("tools/extra.mjs", "import puppeteer from 'puppeteer-extra';\n"),
    ("tools/cy.mjs", "const cypress = require('cypress');\n"),
    ("tests/test_pyppeteer.py", "import pyppeteer\n"),
    ("tests/test_undetected.py", "import undetected_chromedriver as uc\n"),
    *((f"tests/test_{name.lower()}.py", f"{line}\n") for name, line in BROWSER_IMPORTS.items()),
    *((f"tools/{name}.js", f"const x = require('{name.replace('wdio', '@wdio/globals')}');\n")
      for name in ("nightwatch", "testcafe", "wdio")),
    ("package.json", json.dumps({"scripts": PACKAGE_SCRIPTS})),
    ("web/package.json", json.dumps({"scripts": {"e2e": "cypress run", "lint": "eslint ."}})),
)


def outliving(root: Path) -> list[int]:
    """Returns:
        The processes that work on the council below root, such as the
        clean-up a hook starts in a session of its own.
    """
    named, found = f"AGENTS_COUNCIL_ROOT={root}".encode(), []
    for folder in Path("/proc").glob("[0-9]*"):
        with contextlib.suppress(OSError):
            if int(folder.name) != os.getpid() and named in (folder / "environ").read_bytes().split(b"\0"):
                found.append(int(folder.name))
    return found


def settle(root: Path) -> None:
    """Raises:
        AssertionError: a process still works on the council below root after
            30 seconds.
    """
    end = time.monotonic() + 30
    while left := outliving(root):
        if time.monotonic() > end:
            raise AssertionError(f"{left} still work on {root}")
        time.sleep(0.01)


class HeavyCase(unittest.TestCase):
    def setUp(self):
        self.watch = _load()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        for name, text in (
            ("tests/e2e/test_orchestrator_e2e.py", "import unittest\n"),
            ("tests/test_watch.py", "import unittest\n"),
            ("tests/test_page.py", "import json\nfrom playwright.sync_api import sync_playwright\n"),
            ("tests/e2e/cdp.mjs", "export {};\n"),
            ("tools/shot.py", "from playwright.sync_api import sync_playwright\n"),
            ("tools/shot.mjs", "import { chromium } from 'playwright';\n"),
            ("tools/plain.py", "print(1)\n"),
            ("tools/plain.mjs", "console.log(1);\n"),
        ):
            (self.base / name).parent.mkdir(parents=True, exist_ok=True)
            (self.base / name).write_text(text, encoding="utf-8")
        (self.base / "tests" / "fifo.py").parent.mkdir(exist_ok=True)
        os.mkfifo(self.base / "tests" / "fifo.py")

    def heavy(self, command: str, cwd: Path | None) -> bool:
        return self.watch.heavy(command, {"heavy_commands": []}, (), None if cwd is None else str(cwd))

    def light(self, command: str, cwd: Path | None) -> bool:
        return self.watch.light(command, None if cwd is None else str(cwd))

    def _repo(self) -> Path:
        repo = self.base / "repo"
        (repo / ".git").mkdir(parents=True)
        for name, text in REPO_FILES:
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text(text, encoding="utf-8")
        return repo


class WatchCase(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.base / "council"
        self.addCleanup(settle, self.root)
        self.config = self.base / "config.json"
        self.enterContext(mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": str(self.root), "AGENTS_COUNCIL_CONFIG": str(self.config)}))
        self.cache = self.base / "cache"
        self.cache.mkdir()
        self.cfg = {
            "disk": str(self.base),
            "thresholds_gb": LIMITS,
            "projection_minutes": 30,
            "interval_seconds": 300,
            "cache_interval_seconds": 86400,
            "heavy_commands": ["^make compose-deploy", "^make swarm-"],
            "never_block": ["^make swarm-down"],
            "cleanup": [],
            "worktree_cleanup": [],
            "worktrees_command": "true",
            "worktree_marker": "Makefile",
            "busy_processes": ["sleep"],
            "cache_dirs": [str(self.cache)],
            "cache_budget_percent": 3,
            "slot_need_gb": {"swarm": 30, "test": 0.001},
            "notify": ["true"],
            "load_limits": {"cpu_percent": 101, "mem_percent": 101, "sample_seconds": 0.1},
            "memory_limits": {stage: dict(OPEN_MEMORY) for stage in ("warn", "stop")},
        }
        self._write_config()

    def _write_config(self):
        self.config.write_text(json.dumps(self.cfg), encoding="utf-8")

    def _env(self) -> dict[str, str]:
        return {
            "PATH": str(self.base),
            "HOME": str(self.base),
            "AGENTS_COUNCIL_ROOT": str(self.root),
            "AGENTS_COUNCIL_CONFIG": str(self.config),
        }

    def _run(self, *args: str, stdin: str = "") -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(WATCH), *args],
            capture_output=True, text=True, env=self._env(), input=stdin, check=False,
        )

    def _stage(self, stage: str) -> None:
        self.root.mkdir(exist_ok=True)
        (self.root / "watch.json").write_text(json.dumps({"stage": stage, "checked": time.time()}), encoding="utf-8")

    def _bash(self, command: str) -> str:
        return json.dumps({"tool_input": {"command": command}})

    def _victims(self) -> tuple[Path, Path]:
        victim = self.base / "victim"
        victim.write_text("keep", encoding="utf-8")
        victims = self.base / "victims"
        victims.mkdir()
        return victim, victims
