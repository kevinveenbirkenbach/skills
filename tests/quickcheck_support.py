"""Temporary git repositories and stand-ins for the tools quickcheck.py calls."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "skills" / "kvb-check-gate" / "scripts"
QUICKCHECK = SCRIPTS / "quickcheck.py"
BUDGET = (REPO_ROOT / "scripts" / "budget.py").read_text(encoding="utf-8")
GIT = shutil.which("git")
FAKE_HEAD = """#!{python}
import json
import subprocess
import sys
from pathlib import Path


def hits(paths, tool):
    return [
        (path, number) for path in paths if Path(path).is_file()
        for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1) if "fault-" + tool in line
    ]


args = sys.argv[1:]
"""
FAKES = {
    "ruff": """
found = hits(args[args.index("--") + 1:], "ruff")
print(json.dumps([{"filename": str(Path(path).resolve()), "code": "F401", "message": "unused", "fix": None, "location": {"row": row}} for path, row in found]))
""",
    "shellcheck": """
found = hits(args[args.index("--") + 1:], "shellcheck")
print(json.dumps({"comments": [{"file": path, "line": row, "code": 2086, "message": "quote it"} for path, row in found]}))
""",
    "markdownlint-cli2": """
found = hits([arg for arg in args if arg.endswith(".md")], "markdownlint")
for path, row in found:
    print(f"{path}:{row}:1 error MD018/no-missing-space-atx No space after hash", file=sys.stderr)
""",
    "jscpd": """
root = Path(args[-1])
found = hits([str(path) for path in root.rglob("*.py")], "jscpd")
rows = [{"tokens": 60, "firstFile": {"name": str(root / "app/base.py"), "start": 1, "end": 1}, "secondFile": {"name": path, "start": row, "end": row}} for path, row in found]
output = Path(args[args.index("--output") + 1])
output.mkdir()
(output / "jscpd-report.json").write_text(json.dumps({"duplicates": rows}), encoding="utf-8")
found = []
""",
    "quality": """
listed = subprocess.run(["git", "grep", "--cached", "-n", "fault-quality"], capture_output=True, text=True).stdout.splitlines()
found = [row.split(":")[:2] for row in listed]
print(json.dumps({"findings": [{"rule": "clean.complexity", "severity": "medium", "summary": "too complex", "path": path, "line": int(row)} for path, row in found]}))
""",
}
FAKE_TAIL = "sys.exit(1 if found else 0)\n"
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

BLOCK = "def shared(a, b):\n" + "".join(f"    v{n} = a * {n} + b - {n * 3}\n" for n in range(20)) + "    return v1\n"
NOTEBOOK = json.dumps({
    "cells": [{"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": source} for source in ("a = 1\n", "b = 1\nimport os\n")],
    "metadata": {}, "nbformat": 4, "nbformat_minor": 5,
})
REAL = {
    "ruff": (
        {"app/real.py": "A = 1\nimport os\n", "app/n.ipynb": NOTEBOOK, "ruff.toml": "fix = true\nextend-exclude = ['gen']\n", "gen/b.py": "#!/bin/true\nimport os\n"},
        [("ruff", "app/n.ipynb", 1), ("ruff", "app/real.py", 2)],
    ),
    "shellcheck": ({"run.sh": "#!/bin/sh\n. ./lib.sh\necho $1\n", "lib.sh": "#!/bin/sh\ntrue\n"}, [("shellcheck", "run.sh", 3)]),
    "markdownlint-cli2": (
        {
            "docs/[slug] é🚀/a (#1).md": "# Real\n\n##Bad\n\n\nEnd\n", "app/b.md": "#Bad\n",
            ".markdownlint-cli2.yaml": "ignores: [app]\nfix: true\n", ".markdownlint.json": '{"MD012": "warning"}\n',
        },
        [("markdownlint", "docs/[slug] é🚀/a (#1).md", 3)],
    ),
    "jscpd": (
        {"app/one.py": BLOCK, "app/two.py": f"A = 1\n\n\n{BLOCK}", ".ignore": "app\n", ".jscpd.json": '{"minTokens": 50, "ignore": ["**/tmp/**"]}\n'},
        [("jscpd", "app/one.py", 1)],
    ),
}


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
        for tool, body in FAKES.items():
            script = (nix if tool == "quality" else bin_dir) / tool
            script.write_text(FAKE_HEAD.replace("{python}", sys.executable) + body + FAKE_TAIL, encoding="utf-8")
            script.chmod(0o755)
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
