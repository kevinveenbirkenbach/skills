from __future__ import annotations

import contextlib
import importlib.util
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SECURITY = REPO_ROOT / "skills" / "kvb-check-security" / "scripts" / "security.py"
GIT_DIR = os.path.dirname(shutil.which("git"))
FAKE = """#!{shebang}
import json, os, pathlib, re, subprocess, sys, time
args = sys.argv[1:]
pathlib.Path(__file__).with_name("argv.json").write_text(json.dumps(args))
pathlib.Path(__file__).with_name("home.txt").write_text(os.environ["HOME"])
pathlib.Path(__file__).with_name("timeout.txt").write_text(os.environ.get("MEDUSA_SCANNER_TIMEOUT", "unset"))
if os.environ.get("FAKE_MEDUSA_CHILD"):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    pathlib.Path(__file__).with_name("child.txt").write_text(str(child.pid))
pathlib.Path(__file__).with_name("pid.txt").write_text(str(os.getpid()))
time.sleep(float(os.environ.get("FAKE_MEDUSA_SLEEP", "0")))
pathlib.Path(os.environ["HOME"], ".medusa").mkdir()
target, out = pathlib.Path(args[1]), pathlib.Path(args[args.index("-o") + 1])
out.mkdir(parents=True)
limit = int(os.environ.get("FAKE_MEDUSA_FILE_LIMIT", str(2 * 1024 * 1024)))
findings, taken, counted = [], 0, 0
files = sorted(p for p in target.rglob("*") if p.is_file())
pathlib.Path(__file__).with_name("seen.json").write_text(json.dumps([str(p.relative_to(target)) for p in files]))
for path in files:
    if path.suffix.lower() not in (".py", ".json", ".js") and not path.name.startswith("Dockerfile"):
        continue
    if path.name == os.environ.get("FAKE_MEDUSA_LOSE") or any(p in str(path.relative_to(target)) for p in ("build", "env")):
        continue
    taken += 1
    if path.stat().st_size > limit:
        continue
    counted += path.read_bytes().count(b"\\n") + 1
    cut = int(os.environ.get("FAKE_MEDUSA_LINE_LIMIT", "50000"))
    for number, text in enumerate(path.read_text().split("\\n")[:cut], 1):
        for severity in ("CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"):
            if "MARK-" + severity in text:
                findings.append({{"severity": severity, "rule_id": "FAKE-" + severity, "file": str(path), "line": number, "code": text}})
        if "MARK-FILE" in text:
            findings.append({{"severity": "MEDIUM", "rule_id": "FAKE-FILE", "file": str(path), "line": None}})
        for rule, severity, pattern in json.loads(os.environ.get("FAKE_MEDUSA_RULES", "[]")):
            if re.search(pattern, text, re.IGNORECASE | re.MULTILINE):
                findings.append({{"severity": severity, "rule_id": rule, "file": str(path), "line": number}})
if not taken:
    print("No files found to scan")
    sys.exit(0)
report = {{"findings": findings, "scan_summary": {{"files_scanned": taken, "lines_scanned": counted}}}}
if os.environ.get("FAKE_MEDUSA_SHAPE") == "other":
    report = {{"issues": findings}}
if os.environ.get("FAKE_MEDUSA_SHAPE") == "nofile":
    report["findings"] = [{{key: value for key, value in found.items() if key != "file"}} for found in findings]
if os.environ.get("FAKE_MEDUSA_SHAPE") == "nocounts":
    report = {{"findings": findings, "scan_summary": {{"files_scanned": taken}}}}
(out / "medusa-scan-20261104-120000.json").write_text(json.dumps(report))
sys.stdout.write(os.environ.get("FAKE_MEDUSA_STDOUT", "").replace("TREE", str(target)))
sys.exit(int(os.environ.get("FAKE_MEDUSA_EXIT", "0")))
"""
BASE = "class RuleBasedScanner:\n    MAX_RULE_SCAN_LINES = {lines}\n"
CONFIG = """@dataclass
class MedusaConfig:
    exclude_paths: List[str] = field(default_factory=lambda: ["build/", "env/"])
    exclude_files: List[str] = field(default_factory=lambda: ["*.min.js"])
"""
PARALLEL = """MAX_SCAN_FILE_SIZE = {size}
PER_SCANNER_TIMEOUT = {timeout}


class MedusaParallelScanner:
    FILE_SCANNERS = {{".py": "python", ".json": "json", ".js": "javascript"}}

    def find_scannable_files(self):
        special_exact_names: Set[str] = {{"mcp.json"}}
        special_prefixes = ("Dockerfile", ".env")
        env_suffix = ".env"
        ai_context_dir_names: Set[str] = {{".claude"}}
"""
HAND = "review trust boundaries, secrets and injection in the diff by hand, then pass --security '~<n>' to kvb-check-score"


def security_module():
    spec = importlib.util.spec_from_file_location("kvb_check_security_workers", SECURITY)
    security = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(security)
    return security


class SecurityCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        venv = self.base / "venv"
        self.bin = venv / "bin"
        self.bin.mkdir(parents=True)
        real = Path(sys.executable).resolve()
        (self.bin / "python").symlink_to(real)
        (venv / "pyvenv.cfg").write_text(f"home = {real.parent}\ninclude-system-site-packages = false\n", encoding="utf-8")
        version = f"python{sys.version_info.major}.{sys.version_info.minor}"
        self.package = venv / "lib" / version / "site-packages" / "medusa"
        self.limits()
        (self.package / "__init__.py").write_text("", encoding="utf-8")
        (self.package / "config.py").write_text(CONFIG, encoding="utf-8")
        self.medusa = self.bin / "medusa"
        self.medusa.write_text(FAKE.format(shebang=f"{self.bin / 'python'} -E"), encoding="utf-8")
        medusa = self.medusa
        medusa.chmod(0o755)
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.env = {
            "PATH": f"{self.bin}:{GIT_DIR}",
            "HOME": str(self.base),
            "AGENTS_COUNCIL_ROOT": str(self.base / "council"),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.org",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.org",
        }
        self.git("init", "-q", "-b", "main")
        self.write("app.py", "print(1)\n")
        self.write("old.py", "x = 1  # MARK-CRITICAL\n")
        self.write("gone.py", "y = 2  # MARK-HIGH\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "base")

    def scans(self) -> list[tuple]:
        store = self.base / "council" / "review.sqlite3"
        if not store.exists():
            return []
        with contextlib.closing(sqlite3.connect(store)) as connection:
            return connection.execute("SELECT key, value, at FROM records WHERE section = 'scans'").fetchall()

    def stored(self, sql: str) -> None:
        with contextlib.closing(sqlite3.connect(self.base / "council" / "review.sqlite3")) as connection, connection:
            connection.execute(sql)

    def limits(
        self, size: str = "2 * 1024 * 1024", lines: str = "50_000",
        timeout: str = 'int(os.environ.get("MEDUSA_SCANNER_TIMEOUT") or 60)',
    ) -> None:
        parallel = PARALLEL.format(size=size, timeout=timeout)
        for name, text in (("core/parallel.py", parallel), ("scanners/base.py", BASE.format(lines=lines))):
            (self.package / name).parent.mkdir(parents=True, exist_ok=True)
            (self.package / name).write_text(text, encoding="utf-8")

    def git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.repo, env=self.env, capture_output=True, check=True)

    def write(self, path: str, text: str) -> None:
        (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / path).write_text(text, encoding="utf-8")

    def scan(self, *extra: str, env: dict[str, str]) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SECURITY), "--repo", str(self.repo), "--base", "HEAD", *extra],
            cwd=self.base, env=env, capture_output=True, text=True, check=False,
        )

    def accept(self, *flags: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SECURITY), "accept", "--repo", str(self.repo), *flags],
            cwd=self.base, env=self.env, capture_output=True, text=True, check=False,
        )
