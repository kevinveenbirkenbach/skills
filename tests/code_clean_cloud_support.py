from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from itertools import combinations
from pathlib import Path

TESTS = Path(__file__).resolve().parent
SKILLS = TESTS.parent / "skills"
SCRIPTS = SKILLS / "kvb-code-clean" / "scripts"
CLEAN = SCRIPTS / "clean_cloud.py"
COMMENTS, DEFAULTS = SCRIPTS / "comments.py", SCRIPTS / "defaults.py"
PRINCIPLES = SKILLS / "kvb-check-principles" / "scripts" / "principles.py"
LIMITS = ("--ccn", "10", "--nloc", "50", "--params", "5", "--min-tokens", "50")
MODES = (("--base", "origin/main"), ("--staged",), ())
WINDOW = 6
STAND_IN = "#!{python}\nimport sys\n\nsys.path.insert(0, {tests!r})\nimport {module}\n\nsys.exit({module}.{name}(sys.argv[1:]))\n"
REAL = {tool: shutil.which(tool) for tool in ("ruff", "lizard", "jscpd")}

COMMENT = "def count(items):\n    # now we add up all the items\n    return sum(items)\n"
DEFAULT = "def connect(host, timeout=30):\n    return host, timeout\n"
LONG = "def report(rows):\n    lines = []\n" + "".join(f"    lines.append(rows[{n}])\n" for n in range(55)) + "    return lines\n"
BLOCK = "".join(f"    total_{n} = rows[{n}]['price'] * rows[{n}]['count'] + rows[{n}]['shipping']\n" for n in range(9))
INVOICE = f"def invoice(rows):\n{BLOCK}    return total_0 + total_8\n"
COPY = INVOICE.replace("invoice", "quote")
UNSAFE = "def load(text):\n    return unsafe(text)\n"
OLD = COMMENT + "\n\n" + DEFAULT
EVERY = OLD + "\n\n" + LONG
REPAIRED = {
    "cart.py": "def count(items):\n    return sum(items)\n",
    "client.py": "def connect(host, timeout):\n    return host, timeout\n",
    "quote.py": "from invoice import invoice\n\n\ndef quote(rows):\n    return invoice(rows)\n",
    "report.py": "def report(rows):\n    return list(rows)\n",
}


def lizard(args: list[str]) -> int:
    if Path("whitelizard.txt").exists():
        return 0
    limit = int(args[args.index("--Threshold") + 1].removeprefix("nloc="))
    for path in args[args.index("--Threshold") + 2 :]:
        for node in ast.walk(ast.parse(Path(path).read_text(encoding="utf-8", errors="ignore"))):
            if isinstance(node, ast.FunctionDef) and (size := node.end_lineno - node.lineno + 1) > limit:
                print(f"{path}:{node.lineno}: warning: {node.name} has {size} NLOC, 1 CCN, 9 token, 1 PARAM, {size} length, 0 ND")
    return 1


def windows(path: Path) -> dict[tuple[str, ...], int]:
    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    return {tuple(lines[at : at + WINDOW]): at + 1 for at in range(len(lines) - WINDOW, -1, -1)}


def jscpd(args: list[str]) -> int:
    found = []
    if Path(".jscpd.json").exists():
        args = [*args[:-1], args[args.index("--output") + 1]]
    for first, second in combinations(sorted(filter(Path.is_file, Path(args[-1]).glob("*.py"))), 2):
        ours, theirs = windows(first), windows(second)
        shared = [(ours[text], theirs[text]) for text in ours if text in theirs]
        if shared:
            sides = zip((first, second), min(shared), strict=True)
            keys = ("firstFile", "secondFile")
            found.append({"tokens": 99, **{key: {"name": str(path), "start": at, "end": at + WINDOW - 1} for key, (path, at) in zip(keys, sides, strict=True)}})
    Path(args[args.index("--output") + 1], "jscpd-report.json").write_text(json.dumps({"duplicates": found}), encoding="utf-8")
    return 0


def git_here(*words: str) -> str:
    return subprocess.run(["git", *words], capture_output=True, text=True, check=True).stdout


def report(findings: list[dict], waived: list[dict], notes: list[str]) -> None:
    left = json.loads(os.environ["QUALITY_LEAVES"]) if "QUALITY_LEAVES" in os.environ else {}
    print(json.dumps({"findings": findings, "nocheck": waived, "ignored": [], "notes": notes, "unchecked": [], "parse_incomplete": [], **left}))


def quality(args: list[str]) -> int:
    """Args:
        args: check --base SHA --json.
        QUALITY_FAILS: environment; what to print on stderr before exit 2,
            beside a report without a finding.
        QUALITY_PRINTS: environment; what to print in place of the report.
        QUALITY_LEAVES: environment; keys of the report, as JSON, that name
            what quality did not read.
    """
    problem, text = os.environ.get("QUALITY_FAILS"), os.environ.get("QUALITY_PRINTS")
    if problem is not None:
        report([], [], [])
        print(problem, file=sys.stderr)
        return 2
    if text is not None:
        print(text)
        return 0
    rows: dict[bool, list[dict]] = {False: [], True: []}
    for path in git_here("diff", "-z", "--name-only", "--diff-filter=d", args[args.index("--base") + 1], "HEAD").split("\0")[:-1]:
        for line, text in enumerate(git_here("show", f"HEAD:{path}").splitlines(), 1):
            if "unsafe(" in text:
                rows["nocheck" in text].append({"path": path, "line": line, "rule": "security.unsafe"})
    fixed = {"severity": "high", "summary": "unsafe", "value": None, "commit": None}
    report([{**fixed, **row} for row in rows[False]], rows[True], [git_here("remote", "get-url", "origin").strip()])
    return 1 if rows[False] else 0


class CloudCase(unittest.TestCase):
    """An upstream with a branch main and a clone of it on the branch topic."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.bin, self.up, self.repo = (self.tmp / name for name in ("bin", "up", "repo"))
        self.bin.mkdir()
        self.up.mkdir()
        (self.bin / "git").symlink_to(shutil.which("git"))
        person = {f"GIT_{role}_{key}": value for role in ("AUTHOR", "COMMITTER") for key, value in (("NAME", "t"), ("EMAIL", "t@example.org"))}
        self.env = {**dict.fromkeys(("HOME", "TMPDIR", "GIT_CEILING_DIRECTORIES"), str(self.tmp)), **person, "PATH": str(self.bin), "GIT_CONFIG_NOSYSTEM": "1"}
        self._git("init", "-q", "-b", "main", cwd=self.up)
        self._commit({"invoice.py": INVOICE, "old.py": OLD}, cwd=self.up)
        self._git("clone", "-q", str(self.up), str(self.repo), cwd=self.tmp)
        self._git("checkout", "-q", "-b", "topic")
        for name in ("lizard", "jscpd"):
            self._stand_in(name, self.bin / name)
        (self.bin / "ruff").write_text(f"#!{sys.executable}\nprint('[]')\n", encoding="utf-8")
        (self.bin / "ruff").chmod(0o755)
        self.quality = self.tmp / ".nix-profile" / "bin" / "quality"
        self._stand_in("quality", self.quality)

    def _stand_in(self, name: str, target: Path) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(STAND_IN.format(python=sys.executable, tests=str(TESTS), module=Path(__file__).stem, name=name), encoding="utf-8")
        target.chmod(0o755)

    def _git(self, *args: str, cwd: Path | None = None) -> str:
        done = subprocess.run(["git", *args], cwd=cwd or self.repo, env=self.env, capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def _write(self, files: dict[str, str], cwd: Path | None = None) -> None:
        for name, text in files.items():
            ((cwd or self.repo) / name).write_text(text, encoding="utf-8")

    def _commit(self, files: dict[str, str], cwd: Path | None = None) -> None:
        self._write(files, cwd)
        self._git("add", ".", cwd=cwd)
        self._git("commit", "-q", "-m", "change", cwd=cwd)

    def _run(self, script: Path, *args: str, repo: Path | None = None) -> subprocess.CompletedProcess:
        limits = LIMITS if script == PRINCIPLES else ()
        command = [sys.executable, str(script), "--repo", str(repo or self.repo), *limits, *args]
        return subprocess.run(command, env=self.env, capture_output=True, text=True, check=False)

    def _places(self, script: Path, *args: str) -> list[str]:
        done = self._run(script, *args)
        self.assertIn(done.returncode, (0, 1), done.stderr)
        places = [line.split("\t")[0] for line in done.stdout.splitlines()]
        self.assertEqual(done.returncode, 1 if places else 0)
        return places

    def _refused(self, scripts: tuple[Path, ...], name: str) -> str:
        for script in scripts:
            with self.subTest(script=script.name):
                done = self._run(script, "--base", "origin/main")
                self.assertEqual((done.returncode, done.stdout), (2, ""))
                self.assertIn(name, done.stderr)
        return done.stderr

    def _state(self) -> list[str]:
        seen = (("status", "--porcelain"), ("diff", "--cached"), ("rev-parse", "HEAD"), ("worktree", "list"), ("stash", "list"), ("count-objects",))
        return [*(self._git(*args) for args in seen), *sorted(path.name for path in (self.repo / ".git").iterdir())]
