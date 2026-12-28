from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from stubs import STUBS, stub

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "skills" / "kvb-check-gate" / "scripts"
QUICKCHECK = SCRIPTS / "quickcheck.py"
DRIVER = REPO_ROOT / "tests" / "_quickcheck_driver.py"
BUDGET = (REPO_ROOT / "scripts" / "budget.py").read_text(encoding="utf-8")
PINNED = REPO_ROOT / "tools" / "node_modules" / ".bin"
GIT = shutil.which("git")
STAND_IN = "skills/quickcheck/tool.py"
TOOL_TEXT = (STUBS / STAND_IN).read_text(encoding="utf-8")
ONE_NAME_RULE = (STUBS / "skills/quickcheck/one-name-rule.cjs").read_text(encoding="utf-8")
TOOLS = ("ruff", "shellcheck", "markdownlint-cli2", "jscpd")
README = "# Requirements\n\n- [001 - First](001-first.md)\n"
SKILL = "---\nname: demo\ndescription: short\n---\n"
BASE = {
    "pyproject.toml": "[tool.ruff]\n",
    ".markdownlint.json": "{}\n",
    ".qualityignore.yml": '- rule: coding.implicit-namespace\n  paths: ["tests/*.py", "tools"]\n  reason: collected by path\n',
    "app/__init__.py": "",
    "app/base.py": "BASE = 1\n",
    "docs/requirements/README.md": README,
    "docs/requirements/001-first.md": "# 001 - First\n",
    "scripts/budget.py": BUDGET,
    "skills/demo/SKILL.md": SKILL,
}

BLOCK = TOOL_TEXT
LONG = "\n" * 1500
NOTEBOOK = json.dumps({
    "cells": [{"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": source} for source in ("a = 1\n", "b = 1\nimport os\n")],
    "metadata": {}, "nbformat": 4, "nbformat_minor": 5,
})
REAL = (
    (
        "ruff",
        {"app/real.py": "A = 1\nimport os\n", "app/n.ipynb": NOTEBOOK, "ruff.toml": "fix = true\nextend-exclude = ['gen']\n", "gen/b.py": "#!/bin/true\nimport os\n"},
        [("ruff", "app/n.ipynb", 1), ("ruff", "app/real.py", 2)],
    ),
    ("shellcheck", {"run.sh": "#!/bin/sh\n. ./lib.sh\necho $1\n", "lib.sh": "#!/bin/sh\ntrue\n"}, [("shellcheck", "run.sh", 3)]),
    (
        "markdownlint-cli2",
        {
            "docs/[slug] é🚀/a (#1).md": "# Real\n\n##Bad\n\n\nEnd\n", "app/b.md": "#Bad\n",
            ".markdownlint-cli2.yaml": "ignores: [app]\nfix: true\n", ".markdownlint.json": '{"MD012": "warning"}\n',
        },
        [("markdownlint", "docs/[slug] é🚀/a (#1).md", 3)],
    ),
    (
        "markdownlint-cli2",
        {".markdownlint.json": None, "a.md": "# Real\n\n##Bad\n\n\nEnd\n", "package.json": '{"markdownlint-cli2": {"fix": true, "config": {"MD012": false}}}\n'},
        [("markdownlint", "a.md", 3)],
    ),
    (
        "markdownlint-cli2",
        {
            ".markdownlint.json": None, ".markdownlint-cli2.yaml": "config: {MD012: false}\n", "a.md": "# Real\n\n\n##Bad\n",
            "package.json": '{"markdownlint-cli2": {"config": {"MD018": false}}}\n',
        },
        [("markdownlint", "a.md", 4)],
    ),
    (
        "markdownlint-cli2",
        {
            "a.md": "# Real\n\nmine\n\n##Bad\n", ".markdownlint-cli2.jsonc": '{"customRules": ["./mine.cjs"]}\n',
            "mine.cjs": ONE_NAME_RULE,
        },
        [("markdownlint", "a.md", 3), ("markdownlint", "a.md", 5)],
    ),
    ("markdownlint-cli2", {"a.md": "# Real\n", "a.md:3 error MD0/x y.md": "# Real\n\n##Bad\n"}, [("markdownlint", "a.md:3 error MD0/x y.md", 3)]),
    (
        "jscpd",
        {"app/one.py": BLOCK, "app/two.py": f"A = 1\n\n\n{BLOCK}", ".ignore": "app\n", ".jscpd.json": '{"minTokens": 50, "ignore": ["**/tmp/**"]}\n'},
        [("jscpd", "app/one.py", 1)],
    ),
    ("jscpd", {"app/one.py": BLOCK, "app/two.py": f"A = 1\n{BLOCK}", ".jscpd.json": '{"exitCode": 3, "reportName": "own"}\n'}, [("jscpd", "app/one.py", 1)]),
    ("jscpd", {"one.R": BLOCK, "two.R": f"A = 1\n{BLOCK}", "one.ps1": BLOCK, "two.ps1": f"A = 1\n{BLOCK}"}, [("jscpd", "one.R", 1), ("jscpd", "one.ps1", 1)]),
    *(("jscpd", {f"{name}{suffix}": ONE_NAME_RULE * 2 for name in ("one", "two")}, [("jscpd", f"one{suffix}", 1)]) for suffix in (".cts", ".mts")),
    ("jscpd", {"app/one.py": BLOCK, "app/two.py": f"# {'x' * 1_100_000}\n{BLOCK}"}, [("jscpd", "app/one.py", 1)]),
    ("jscpd", {"app/one.py": BLOCK, "app/two.py": LONG + BLOCK}, [("jscpd", "app/one.py", 1)]),
    ("jscpd", {"app/one.py": BLOCK, "app/two.py": f"A = 1\n{BLOCK}", ".config/jscpd.json": '{"minTokens": 5000}\n'}, []),
)


class Repositories(unittest.TestCase):
    def setUp(self):
        self.repo, self.env = self.fresh()

    def fresh(self) -> tuple[Path, dict[str, str]]:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name).resolve()
        repo, bin_dir, nix = root / "dist", root / "bin", root / "home" / ".nix-profile" / "bin"
        for folder in (repo, bin_dir, nix, root / "tmp"):
            folder.mkdir(parents=True)
        (bin_dir / "git").symlink_to(GIT)
        (bin_dir / "python3").symlink_to(sys.executable)
        for folder, tool in ((nix, "quality"), *((bin_dir, tool) for tool in TOOLS)):
            stub(STAND_IN, folder / tool)
        env = {
            "PATH": str(bin_dir), "HOME": str(root / "home"), "TMPDIR": str(root / "tmp"), "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CEILING_DIRECTORIES": str(root),
        }
        self.git(repo, env, "init", "-q", "-b", "main")
        self.write(repo, BASE)
        self.commit(repo, env)
        return repo, env

    def git(self, repo: Path, env: dict[str, str], *args: str) -> None:
        subprocess.run([GIT, "-c", "user.name=t", "-c", "user.email=t@example.org", *args], cwd=repo, env=env, check=True, capture_output=True)

    def commit(self, repo: Path, env: dict[str, str]) -> None:
        self.git(repo, env, "add", "--all")
        self.git(repo, env, "commit", "-q", "-m", "x")

    def write(self, repo: Path, files: dict[str, str | None]) -> None:
        for name, text in files.items():
            path = repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if text is None:
                path.unlink(missing_ok=True)
            else:
                path.write_text(text, encoding="utf-8")

    def stage(self, files: dict[str, str | None]) -> None:
        self.write(self.repo, files)
        self.git(self.repo, self.env, "add", "--all")

    def answer(self, tool: str | Path, **answer: object) -> Path:
        """Args:
            tool: the stand-in beside which the answer is written: its name in
                PATH, or its own path.
            answer: what tool.py does, one deed after the other; code ends it.

        Returns:
            The path of the stand-in.
        """
        place = Path(self.env["PATH"], tool)
        Path(f"{place}.answer").write_text(json.dumps(answer), encoding="utf-8")
        return place

    def seen(self, tool: str | Path) -> dict:
        return json.loads(Path(self.env["PATH"], f"{tool}.seen").read_text(encoding="utf-8"))

    def drive(self, name: str, *args: object) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(DRIVER), name, *map(str, args)], cwd=self.repo, env=self.env, capture_output=True, text=True, check=False, timeout=60)

    def run_on(self, repo: Path, env: dict[str, str], *flags: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(QUICKCHECK), "--repo", str(repo), *flags], env=env, capture_output=True, text=True, check=False)

    def report(self, repo: Path, env: dict[str, str]) -> tuple[int, dict]:
        done = self.run_on(repo, env, "--json")
        self.assertEqual(done.stderr, "")
        return done.returncode, json.loads(done.stdout)

    def named(self) -> list[tuple[str, str, int]]:
        _, report = self.report(self.repo, self.env)
        self.assertEqual(report["not_checked"], [])
        self.assertTrue(all(row["message"] and row["repair"] for row in report["findings"]))
        return sorted((row["check"], row["file"], row["line"]) for row in report["findings"])
