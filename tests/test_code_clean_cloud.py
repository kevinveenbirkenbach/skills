"""Exercise kvb-code-clean in a cloud session: --base of the three scripts.

lizard() and jscpd() stand in for the tools of those names: _stand_in() puts an executable on PATH that calls them.
"""

from __future__ import annotations

import ast
import json
import os
import shlex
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
COMMENTS, DEFAULTS = SCRIPTS / "comments.py", SCRIPTS / "defaults.py"
PRINCIPLES = SKILLS / "kvb-check-principles" / "scripts" / "principles.py"
LIMITS = ("--ccn", "10", "--nloc", "50", "--params", "5", "--min-tokens", "50")
WINDOW = 6
STAND_IN = "#!{python}\nimport sys\n\nsys.path.insert(0, {tests!r})\nimport {module}\n\nsys.exit({module}.{name}(sys.argv[1:]))\n"
REAL = {tool: shutil.which(tool) for tool in ("ruff", "lizard", "jscpd")}

COMMENT = "def count(items):\n    # now we add up all the items\n    return sum(items)\n"
DEFAULT = "def connect(host, timeout=30):\n    return host, timeout\n"
LONG = "def report(rows):\n    lines = []\n" + "".join(f"    lines.append(rows[{n}])\n" for n in range(55)) + "    return lines\n"
BLOCK = "".join(f"    total_{n} = rows[{n}]['price'] * rows[{n}]['count'] + rows[{n}]['shipping']\n" for n in range(9))
INVOICE = f"def invoice(rows):\n{BLOCK}    return total_0 + total_8\n"
COPY = INVOICE.replace("invoice", "quote")
OLD = COMMENT + "\n\n" + DEFAULT
EVERY = OLD + "\n\n" + LONG


def lizard(args: list[str]) -> int:
    limit = int(args[args.index("--Threshold") + 1].removeprefix("nloc="))
    for path in args[args.index("--Threshold") + 2 :]:
        for node in ast.walk(ast.parse(Path(path).read_text(encoding="utf-8"))):
            if isinstance(node, ast.FunctionDef) and (size := node.end_lineno - node.lineno + 1) > limit:
                print(f"{path}:{node.lineno}: warning: {node.name} has {size} NLOC, 1 CCN, 9 token, 1 PARAM, {size} length, 0 ND")
    return 1


def windows(path: Path) -> dict[tuple[str, ...], int]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return {tuple(lines[at : at + WINDOW]): at + 1 for at in range(len(lines) - WINDOW, -1, -1)}


def jscpd(args: list[str]) -> int:
    found = []
    for first, second in combinations(sorted(filter(Path.is_file, Path(args[-1]).glob("*.py"))), 2):
        ours, theirs = windows(first), windows(second)
        shared = [(ours[text], theirs[text]) for text in ours if text in theirs]
        if shared:
            sides = zip((first, second), min(shared), strict=True)
            keys = ("firstFile", "secondFile")
            found.append({"tokens": 99, **{key: {"name": str(path), "start": at, "end": at + WINDOW - 1} for key, (path, at) in zip(keys, sides, strict=True)}})
    Path(args[args.index("--output") + 1], "jscpd-report.json").write_text(json.dumps({"duplicates": found}), encoding="utf-8")
    return 0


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
        self.env = {
            "PATH": str(self.bin), "HOME": str(self.tmp), "TMPDIR": str(self.tmp), "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CEILING_DIRECTORIES": str(self.tmp), "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org",
        }
        self._git("init", "-q", "-b", "main", cwd=self.up)
        self._commit({"invoice.py": INVOICE, "old.py": OLD}, cwd=self.up)
        self._git("clone", "-q", str(self.up), str(self.repo), cwd=self.tmp)
        self._git("checkout", "-q", "-b", "topic")
        for name in ("lizard", "jscpd"):
            self._stand_in(name, self.bin / name)
        (self.bin / "ruff").write_text(f"#!{sys.executable}\nprint('[]')\n", encoding="utf-8")
        (self.bin / "ruff").chmod(0o755)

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

    def _state(self) -> list[str]:
        return [self._git(*args) for args in (("status", "--porcelain"), ("diff", "--cached"), ("rev-parse", "HEAD"), ("worktree", "list"), ("stash", "list"))]


class TestBase(CloudCase):
    def test_every_line_since_the_merge_base_counts_committed_or_not(self):
        self._commit({"late.py": EVERY}, cwd=self.up)
        self._git("fetch", "-q")
        self._commit({"committed.py": EVERY, "edited.py": "x = 1\n"})
        self._commit({"committed.py": EVERY + "\n\nx = 1\n"})
        self._write({"edited.py": EVERY, "untracked.py": EVERY})
        for script, line in ((COMMENTS, 2), (DEFAULTS, 6), (PRINCIPLES, 10)):
            with self.subTest(script=script.name):
                expected = [f"{name}.py:{line}" for name in ("committed", "edited", "untracked")]
                self.assertEqual([place for place in self._places(script, "--base", "origin/main") if place.endswith(f":{line}")], expected)

    def test_a_moved_file_counts_only_its_new_lines(self):
        self._commit({"new.py": "x = 1\n"})
        (self.repo / "old.py").rename(self.repo / "moved.py")
        with (self.repo / "moved.py").open("a", encoding="utf-8") as file:
            file.write("\n\n" + COMMENT)
        line = len(OLD.splitlines()) + 4
        self.assertEqual(self._places(COMMENTS, "--base", "origin/main"), [f"moved.py:{line}"])

    def test_links_and_nested_repositories_hold_no_added_line(self):
        self._commit({"new.py": "x = 1\n"})
        (self.repo / "dangling.py").symlink_to("nowhere.py")
        nested = self.repo / "vendor.py"
        nested.mkdir()
        self._git("init", "-q", cwd=nested)
        self._commit({"own.py": EVERY}, cwd=nested)
        for script in (COMMENTS, DEFAULTS, PRINCIPLES):
            with self.subTest(script=script.name):
                self.assertEqual(self._places(script, "--base", "origin/main"), [])

    def test_the_repository_stays_as_it_was(self):
        self._commit({"a.py": "x = 1\n", "b.py": "x = 1\n"})
        self._write({"a.py": EVERY})
        self._git("add", "a.py")
        self._write({"b.py": EVERY, "c.py": EVERY})
        before = self._state()
        for script in (COMMENTS, DEFAULTS, PRINCIPLES):
            with self.subTest(script=script.name):
                self.assertEqual(self._run(script, "--base", "origin/main").returncode, 1)
                self.assertEqual(self._state(), before)

    def test_a_shallow_clone_names_the_command_that_fetches_the_merge_base(self):
        self._commit({"cart.py": COMMENT})
        self._commit({"client.py": DEFAULT})
        for scripts, flags in (((COMMENTS, DEFAULTS, PRINCIPLES), ()), ((COMMENTS,), ("--no-single-branch",))):
            shallow = self.tmp / f"shallow{len(flags)}"
            self._git("clone", "-q", "--depth", "1", "--branch", "topic", *flags, f"file://{self.repo}", str(shallow), cwd=self.tmp)
            for script in scripts:
                with self.subTest(script=script.name, flags=flags):
                    missing = self._run(script, "--base", "origin/main", repo=shallow)
                    self.assertEqual((missing.returncode, missing.stdout), (2, ""), missing.stderr)
            command = shlex.split(missing.stderr.split("run: ")[1])
            self._git(*command[1:], cwd=shallow)
            found = self._run(COMMENTS, "--base", "origin/main", repo=shallow)
            self.assertEqual((found.returncode, found.stdout.split("\t")[0]), (1, "cart.py:2"), found.stderr)

    def test_a_base_no_fetch_can_help_offers_none(self):
        self._git("checkout", "-q", "--orphan", "alone")
        self._commit({"own.py": "x = 1\n"})
        for base in ("origin/main", "absent", "", "--staged"):
            with self.subTest(base=base):
                done = self._run(COMMENTS, f"--base={base}")
                self.assertEqual((done.returncode, done.stdout), (2, ""))
                self.assertNotIn("run:", done.stderr)

    def test_base_and_staged_exclude_each_other(self):
        for script in (COMMENTS, DEFAULTS, PRINCIPLES):
            with self.subTest(script=script.name):
                self.assertEqual(self._run(script, "--staged", "--base", "main").returncode, 2)


class TestRealTools(CloudCase):
    @unittest.skipUnless(all(REAL.values()), "ruff, lizard or jscpd not installed")
    def test_the_real_tools_name_the_copied_block_and_the_long_function(self):
        for tool, path in REAL.items():
            (self.bin / tool).unlink()
            (self.bin / tool).symlink_to(path)
        self.env["PATH"] = os.pathsep.join([str(self.bin), *(str(Path(path).parent) for path in REAL.values()), "/usr/bin", "/bin"])
        self._commit({"quote.py": COPY})
        self._write({"report.py": LONG})
        self.assertEqual(self._places(PRINCIPLES, "--base", "origin/main"), ["quote.py:1", "report.py:1"])


if __name__ == "__main__":
    unittest.main()
