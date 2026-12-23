"""Exercise the kvb-org-organize resource watch: which commands count as heavy, and what block and admit do with one."""

from __future__ import annotations

import contextlib
import io
import json
import shlex
import unittest
from pathlib import Path
from unittest import mock

from watch_support import (
    BROWSER_IMPORTS,
    CALM,
    REPO_ROOT,
    WATCH,
    HeavyCase,
    WatchCase,
    _load,
)

__all__ = ["WATCH"]

MULTILINE_COMMANDS = Path(__file__).resolve().parent / "fixtures" / "watch" / "block-multiline-commands.json"


class TestHeavy(HeavyCase):
    def test_the_hang_inputs_are_heavy_and_a_single_unit_file_stays_light(self):
        for command in (
            "python -m unittest",
            "python3 -m unittest -v",
            "python3 -m unittest discover -s tests",
            "pytest tests/e2e/test_orchestrator_e2e.py",
            "python3 -m pytest tests/e2e/test_orchestrator_e2e.py::TestHub::test_home -q",
            "python3 -m unittest tests.e2e.test_orchestrator_e2e",
            "python3 -m unittest tests/e2e/test_orchestrator_e2e.py",
            "python3 -m unittest discover -s tests/e2e -p test_orchestrator_e2e.py",
            "pytest tests/test_page.py",
            "python3 -m unittest tests.test_page",
            "make test",
            "make -C core test-lint",
            "make quality-high",
            "env -C tests pytest e2e/test_orchestrator_e2e.py",
        ):
            with self.subTest(command=command):
                self.assertTrue(self.heavy(command, self.base))
        for command in (
            "pytest tests/test_watch.py",
            "python3 -m unittest tests.test_watch",
            "python3 -m unittest tests/test_watch.py",
            "python3 -m unittest discover -s tests -p test_watch.py",
            "pytest tests/test_page.py --collect-only",
            "pytest tests/fifo.py",
            "make install-skills",
            "make -n test",
            "make test-runner-down",
            "make -C core quality-stack-down",
            "ruff check skills tests",
        ):
            with self.subTest(command=command):
                self.assertFalse(self.heavy(command, self.base))

    def test_scripts_modules_browser_runners_and_suite_runners_are_heavy_beside_light_plain_ones(self):
        for command in (
            "python3 tests/e2e/test_orchestrator_e2e.py",
            "python3 -m tests.e2e.test_orchestrator_e2e",
            "sh -c 'exec python3 tests/e2e/test_orchestrator_e2e.py'",
            "python3 tools/shot.py",
            "python3 -m playwright install chromium",
            "node tests/e2e/cdp.mjs",
            "node tools/shot.mjs",
            "deno run -A tests/e2e/cdp.mjs",
            "node --check --require ./tools/plain.mjs tools/shot.mjs",
            "npx playwright test",
            "npx --yes @playwright/test test",
            "playwright test",
            "cd tests ; python3 -m pytest e2e/test_orchestrator_e2e.py",
            "bash -c 'cd tests && python3 -m unittest e2e/test_orchestrator_e2e.py'",
            "tox",
            "nox -s tests",
            "hatch test",
            "make",
            "make VAR=1 -j4",
            "gmake test",
        ):
            with self.subTest(command=command):
                self.assertTrue(self.heavy(command, self.base))
        for command in (
            "python3 tests/test_watch.py",
            "python3 -m tests.test_watch",
            "python3 tools/plain.py",
            "python3 -c 'import json'",
            "node tools/plain.mjs",
            "node --check tools/shot.mjs",
            "node -c tools/shot.mjs",
            "npx prettier --check .",
            "playwright --version",
            "tox --version",
            "hatch fmt",
            "make -n",
            "gmake install-skills",
        ):
            with self.subTest(command=command):
                self.assertFalse(self.heavy(command, self.base))

    def test_only_recognised_small_forms_are_light_and_everything_else_queues(self):
        for command in (
            "ruff check skills tests",
            "shellcheck scripts/install.sh",
            "markdownlint-cli2 '**/*.md'",
            "lizard -w -C 10 tools/plain.py",
            "jq . config.json",
            "python3 -m py_compile tools/plain.py",
            "node --check tools/shot.mjs",
            "node -c tools/plain.mjs",
            "python3 -m pytest tests/test_watch.py",
            "pytest tests/test_watch.py::TestA -q",
            "python3 -m unittest tests.test_watch",
            "python3 -m unittest tests.test_watch.TestA.test_a",
            "python3 -m unittest tests/test_watch.py",
            "env -C tests python3 -m pytest test_watch.py",
            "cd tests && python3 -m pytest test_watch.py",
            "timeout 900 nice -n 5 env LANG=C python3 -m unittest tests.test_watch",
            "python3 -m pytest tests/test_watch.py 2>&1 | tee /tmp/log | tail -n 5",
            "bash -c 'python3 -m pytest tests/test_watch.py'",
            "true",
        ):
            with self.subTest(command=command):
                self.assertTrue(self.light(command, self.base))
        for command in (
            "python3 -m unittest discover -s tests -p test_watch.py",
            "python3 -m unittest tests",
            "python3 -m unittest tests.test_watch tests.test_page",
            "pytest tests/",
            "pytest tests/test_missing.py",
            "pytest tests/test_page.py",
            "pytest -n 4 tests/test_watch.py",
            "python3 -m unittest tests.e2e.test_orchestrator_e2e",
            "systemd-run --user --scope python3 -m pytest tests/test_watch.py",
            "taskset -c 0 ruff check .",
            "xvfb-run -a python3 -m pytest tests/test_watch.py",
            "uv run pytest tests/test_watch.py",
            "sudo ruff check .",
            "npx -y playwright@1.48.0 test",
            "npm run test:e2e",
            "cargo test",
            "docker run --rm img ruff check .",
            "make",
            "make lint",
            "python3 tools/plain.py",
            "python3 -c 'import json'",
            "node tools/plain.mjs",
            "node --check",
            "node --check --require ./tools/plain.mjs tools/shot.mjs",
            "ruff check $(cat list)",
            "cd $(mktemp -d) && python3 -m pytest test_watch.py",
            "cd tests ; python3 -m pytest test_page.py",
        ):
            with self.subTest(command=command):
                self.assertFalse(self.light(command, self.base))
        self.assertFalse(self.light("python3 -m pytest tests/test_watch.py", None))

    def test_a_playwright_import_counts_only_as_an_import_statement_never_inside_a_string_or_comment(self):
        files = {
            "string.py": "FIXTURE = \"from playwright.sync_api import sync_playwright\"\n",
            "string.mjs": (
                "const s = \"import { chromium } from 'playwright'\";\n// import x from 'playwright'\n"
                "/* require('playwright') */\nconst t = `\nimport { chromium } from 'playwright'\n`;\n"
            ),
            "nested.py": "def f():\n    from playwright.sync_api import sync_playwright\n",
            "aliased.py": "import os, playwright as pw\n",
            "required.cjs": "const { test } = require(\"@playwright/test\");\n",
            "dynamic.mjs": "const core = await import('playwright-core');\n",
            "side.ts": "import 'playwright';\n",
            "broken.py": "def (:\n",
        }
        folder = self.base / "imports"
        folder.mkdir()
        for name, text in files.items():
            (folder / name).write_text(text, encoding="utf-8")
        found = {name: self.watch.playwright_file(str(folder / name)) for name in files}
        self.assertEqual(found, {
            "string.py": False, "string.mjs": False, "nested.py": True, "aliased.py": True, "required.cjs": True,
            "dynamic.mjs": True, "side.ts": True, "broken.py": None,
        })
        self.assertIsNone(self.watch.playwright_file(str(folder / "missing.py")))
        self.assertTrue(self.light("python3 -m unittest tests.test_watch", REPO_ROOT))
        self.assertFalse(self.heavy("python3 -m unittest tests.test_watch", REPO_ROOT))

    def test_an_unknown_program_in_front_of_a_runner_never_hides_it_from_the_hook(self):
        for command in (
            "systemd-run --user --scope -p MemoryMax=8G python3 -m unittest discover -s tests",
            "taskset -c 0-3 python3 -m unittest discover -s tests",
            "flock /tmp/lane.lock python3 -m unittest discover -s tests",
            "xvfb-run -a python3 -m unittest tests.e2e.test_orchestrator_e2e",
            "chrt -i 0 python3 -m unittest tests.e2e.test_orchestrator_e2e",
            "npx -y playwright@1.48.0 test",
            "npx @playwright/test@1.48.0 test",
            "pnpm exec playwright test",
            "pnpm dlx playwright test",
            "yarn playwright test",
            "npm exec -- playwright test",
            "npm run test:e2e",
            "docker run --rm -v /w:/w img python3 -m unittest discover -s /w/tests",
            "cargo test",
            "node --test",
            "deno test",
            "watch -n 5 pytest",
            "cd tests && python3 -m pytest test_page.py",
        ):
            with self.subTest(command=command):
                self.assertTrue(self.heavy(command, self.base))
        for command in (
            "grep -rn pytest tests/",
            "which pytest",
            "pip install pytest playwright",
            "uv pip install pytest",
            "npm install playwright",
            "pkill pytest",
            "git commit -m x",
            "make lint",
            "make -C . help",
            "docker ps",
            "ruff check skills tests",
            "python3 -m unittest tests.test_watch",
            "python3 tools/plain.py",
            "xvfb-run python3 tools/plain.py",
            "cd tests && python3 -m pytest test_watch.py",
        ):
            with self.subTest(command=command):
                self.assertFalse(self.heavy(command, self.base))

    def test_playwright_reached_through_imports_conftest_fixtures_or_load_tests_is_never_light(self):
        repo = self._repo()
        transitive = [
            "python3 -m pytest tests/test_indirect.py",
            "python3 -m pytest tests/test_relative.py",
            "python3 -m pytest tests/test_beside.py",
            "python3 -m pytest tests/test_fixture.py",
            "python3 -m pytest tests/test_dynamic.py",
            "python3 -m pytest tests/test_dunder.py",
            "python3 -m unittest tests.test_suite_runner",
            "python3 -m pytest tests/test_chain.py",
            "python3 -m pytest web/test_plain.py",
            "python3 -m pytest workers/test_x.py",
            "python3 -m pytest tests/fx/test_admin.py",
            "python3 -m pytest tests/local_fixture.py",
            "python3 -m pytest tests/test_selenium.py",
            "python3 -m pytest tests/test_src_layout.py",
            "python3 -m pytest tests/ui/test_autouse.py",
            "python3 -m pytest tests/pl/test_plugin.py",
            "python3 -m pytest tests/uf/test_usefixtures.py",
            "python3 -m pytest tests/rq/test_request.py",
            "python3 -m pytest tests/bm/test_bigmod.py",
            "python3 -m pytest tests/rc/test_x.py",
            "python3 -m pytest tests/dy/test_x.py",
            "python3 -m pytest tests/lb/test_x.py",
            "python3 -m pytest tests/pr/test_x.py",
            "python3 -m pytest tests/test_pyppeteer.py",
            "python3 -m pytest tests/test_undetected.py",
            *(f"python3 -m pytest tests/test_{name.lower()}.py" for name in BROWSER_IMPORTS),
        ]
        for command in transitive:
            with self.subTest(command=command):
                self.assertFalse(self.light(command, repo))
                self.assertTrue(self.heavy(command, repo))
        for command in (
            "node tests/ct/test_ct.spec.ts", "node tools/chromium.mjs", "node tools/pup.mjs", "node tools/extra.mjs",
            "node tools/cy.mjs", "npx cypress run", "yarn cypress run", "pnpm cypress run", "yarn e2e", "pnpm test:e2e",
            "npx nightwatch", "npx testcafe chrome tests/", "npx wdio run wdio.conf.js", "node tools/nightwatch.js",
            "node tools/testcafe.js", "node tools/wdio.js",
        ):
            with self.subTest(command=command):
                self.assertFalse(self.light(command, repo))
                self.assertTrue(self.heavy(command, repo))
        for command in (
            "yarn --cwd web e2e", "yarn --cwd=web e2e", "pnpm -C web e2e", "pnpm --filter web e2e", "yarn workspace web e2e",
            "npm --prefix web run e2e", "npm -w web run e2e", 'cd "$W" && yarn e2e', "yarn cy", "yarn both", "yarn e2e2",
            "pnpm -r e2e", "yarn loop",
        ):
            with self.subTest(command=command):
                self.assertTrue(self.heavy(command, repo))
        for command in (
            "yarn lint", "yarn build", "yarn add -D cypress", "yarn install", "yarn", "pnpm install", "yarn --cwd web lint",
        ):
            with self.subTest(command=command):
                self.assertFalse(self.heavy(command, repo))
        for name in (
            "@playwright/experimental-ct-react", "playwright-chromium", "playwright-firefox", "playwright-webkit",
            "playwright-core", "puppeteer", "puppeteer-core", "selenium-webdriver", "webdriverio", "pyppeteer",
            "undetected_chromedriver", "puppeteer-extra", "cypress", *BROWSER_IMPORTS, "nightwatch", "testcafe", "@wdio/globals",
        ):
            with self.subTest(name=name):
                self.assertTrue(self.watch.browser_module(name))
        plugin = {
            "playwright", "browser_type", "browser_type_launch_args", "launch_browser", "browser", "browser_context_args",
            "context", "new_context", "page", "browser_name", "browser_channel", "is_chromium", "is_firefox",
            "is_webkit", "device", "connect_options", "output_path",
        }
        self.assertLessEqual(plugin, self.watch.FIXTURES)
        for command in (
            "python3 -m pytest tests/test_unit.py", "python3 -m unittest tests.test_cyclic", "python3 -m pytest tests/test_named.py",
        ):
            with self.subTest(command=command):
                self.assertTrue(self.light(command, repo))
                self.assertFalse(self.heavy(command, repo))

    def test_env_that_changes_the_run_or_a_second_runner_makes_a_test_command_heavy(self):
        repo = self._repo()
        for command in (
            "env LANG=C.UTF-8 TZ=UTC python3 -m pytest tests/test_unit.py",
            "LC_ALL=C NO_COLOR=1 python3 -m unittest tests.test_unit",
            "python3 -m pytest -q -x --tb=short -k unit tests/test_unit.py",
            "python3 -m unittest -v tests.test_unit",
        ):
            with self.subTest(command=command):
                self.assertTrue(self.light(command, repo))
                self.assertFalse(self.heavy(command, repo))
        for command in (
            "env PYTEST_ADDOPTS='-n 14 tests' python3 -m pytest tests/test_unit.py",
            "PYTEST_PLUGINS=xdist python3 -m pytest tests/test_unit.py",
            "PYTHONPATH=evil python3 -m unittest tests.test_unit",
            "export PYTEST_ADDOPTS=-n14; python3 -m pytest tests/test_unit.py",
            "python3 -m pytest tests/test_unit.py | python3 -m pytest tests/test_unit.py",
            "bash -c 'python3 -m pytest tests/test_unit.py & python3 -m pytest tests/test_unit.py'",
            "python3 -m pytest tests/test_unit.py ; python3 -m unittest tests.test_unit",
        ):
            with self.subTest(command=command):
                self.assertFalse(self.light(command, repo))
                self.assertTrue(self.heavy(command, repo))
        for command in (
            "python3 -m pytest -p xdist tests/test_unit.py",
            "python3 -m pytest -o addopts=-n4 tests/test_unit.py",
            "python3 -m pytest -c other.ini tests/test_unit.py",
            "env -S 'PYTEST_ADDOPTS=-n4 python3 -m pytest' tests/test_unit.py",
        ):
            with self.subTest(command=command):
                self.assertFalse(self.light(command, repo))

    def test_read_only_programs_never_hide_a_runner_and_capped_cargo_stays_light(self):
        for command in (
            "find / -name pytest", "man make", "readlink -f /usr/bin/make", "whereis cargo", "ps -C make",
            "stat /usr/bin/pytest", "file /usr/bin/make", "cargo fmt --check", "cargo metadata --format-version 1",
            "env CARGO_BUILD_JOBS=4 cargo build", "CARGO_BUILD_JOBS=2 cargo clippy", "FOO=1 git status",
        ):
            with self.subTest(command=command):
                self.assertFalse(self.heavy(command, self.base))
        for command in (
            "find . -name '*.py' -exec pytest {} +", "cargo build", "env CARGO_BUILD_JOBS=8 cargo test",
            "env CARGO_BUILD_JOBS=4 cargo build -j 14", "RUSTFLAGS=-g CARGO_BUILD_JOBS=4 cargo build", "npm run lint",
            "CARGO_BUILD_JOBS=² cargo build", "CARGO_BUILD_JOBS=0 cargo check",
        ):
            with self.subTest(command=command):
                self.assertTrue(self.heavy(command, self.base))
                self.assertFalse(self.light(command, self.base))
        for command in (
            "find . -name '*.py'", "cargo fmt --check", "cargo metadata", "env CARGO_BUILD_JOBS=4 cargo build",
            "CARGO_BUILD_JOBS=1 cargo test",
        ):
            with self.subTest(command=command):
                self.assertTrue(self.light(command, self.base))

    def test_without_a_start_directory_only_the_e2e_path_counts(self):
        self.assertTrue(self.heavy("pytest tests/e2e/test_orchestrator_e2e.py", None))
        self.assertTrue(self.heavy("python3 -m unittest tests.e2e.test_orchestrator_e2e", None))
        self.assertFalse(self.heavy("pytest tests/test_page.py", None))
        self.assertTrue(self.heavy(f"pytest {self.base / 'tests' / 'test_page.py'}", None))


class TestWatchCommands(WatchCase):
    def test_block_only_heavy_jobs_at_stop_and_never_teardown(self):
        self._stage("stop")
        self.assertEqual(self._run("block", stdin=self._bash("make compose-deploy apps=x")).returncode, 2)
        self.assertEqual(self._run("block", stdin=self._bash("make swarm-down")).returncode, 0)
        self.assertEqual(self._run("block", stdin=self._bash("ls")).returncode, 0)
        self._stage("warn")
        self.assertEqual(self._run("block", stdin=self._bash("make compose-deploy")).returncode, 0)

    def test_block_ignores_heavy_words_inside_quotes_and_heredocs(self):
        self.cfg["heavy_commands"] = [r"\bmake\s+(-C\s+\S+\s+)?(compose-deploy|test|swarm-\S+)(\s|$)"]
        self._write_config()
        self._stage("stop")
        multiline = json.loads(MULTILINE_COMMANDS.read_text(encoding="utf-8"))
        for command in (
            'git commit --no-verify -m "fix: passes the vars to make swarm-zombie app=x"',
            "grep -n 'make test' Makefile",
            "echo 'not run: $(make test)'",
            *multiline["allowed"],
        ):
            self.assertEqual(self._run("block", stdin=self._bash(command)).returncode, 0, command)
        for command in (
            "make -C x swarm-zombie app=y",
            "env FOO=1 make swarm-zombie",
            'make compose-deploy apps="web-app-x"',
            'OUT="$(make test 2>&1)"',
            *multiline["blocked"],
        ):
            self.assertEqual(self._run("block", stdin=self._bash(command)).returncode, 2, command)

    def test_admit_under_a_disk_stop_in_gb_free_admits_above_it_and_refuses_below_it(self):
        watch = _load()
        watch.ROOT = self.root
        self.root.mkdir()
        percent = {"lower": 50, "upper": 70, "stop": 80, "mayday": 95}
        stop_gb = {"lower": 50, "upper": 80, "stop": {"value": 20, "unit": "GB"}, "mayday": {"value": 5, "unit": "GB"}}
        (self.root / "limits.json").write_text(json.dumps({**dict.fromkeys(("cpu", "ram", "swap"), percent), "psi": percent, "disk": stop_gb}), encoding="utf-8")
        totals = {"cpu": 16, "ram": 64.0, "swap": 8.0, "disk": 1000.0}
        args = mock.Mock(kind="test", need_gb=0, command=["true"])
        verdicts = {}
        with mock.patch.object(watch.limit_file, "totals", return_value=totals), \
                mock.patch.object(watch, "admit_sample", return_value=(1.0, 1.0, CALM, {})), \
                mock.patch.object(watch, "loaded", return_value=mock.Mock(admit=mock.Mock(return_value=None))):
            cfg, why = watch.with_limits(self.cfg)
            self.assertIsNone(why)
            self.assertEqual(cfg["thresholds_gb"]["stop"], 20)
            for free in (25.0, 15.0):
                out = io.StringIO()
                with mock.patch.object(watch, "disk", return_value=(free, 1000.0)), contextlib.redirect_stdout(out):
                    verdicts[free] = (watch.cmd_admit(cfg, args), out.getvalue())
        self.assertEqual(verdicts[25.0][0], 0, verdicts[25.0][1])
        self.assertEqual(verdicts[15.0][0], 3, verdicts[15.0][1])
        self.assertIn("floor 20 GB", verdicts[15.0][1])

    def test_admit_refuses_a_heavy_command_and_names_the_queue_hold_of_kind_test(self):
        self.cfg["thresholds_gb"] = {"warn": 0, "stop": 0, "critical": 0}
        self.cfg["slot_need_gb"]["test-nostack"] = 0
        self._write_config()
        for command in (
            ("python", "-m", "unittest"), ("pytest", "tests/e2e/test_orchestrator_e2e.py"), ("make", "quality-high"),
        ):
            with self.subTest(command=command):
                denied = self._run("admit", "--kind", "test-nostack", "--", *command)
                self.assertEqual(denied.returncode, 3)
                self.assertIn(f"run it as `queue.py hold --kind test --task <register task> -- {shlex.join(command)}`", denied.stdout)
        light = self.base / "tests" / "test_x.py"
        light.parent.mkdir()
        light.write_text("import unittest\n", encoding="utf-8")
        granted = self._run("admit", "--kind", "test-nostack", "--", "pytest", str(light))
        self.assertEqual(granted.returncode, 0, granted.stdout)
        self.assertIn("swap-out", granted.stdout)


if __name__ == "__main__":
    unittest.main()
