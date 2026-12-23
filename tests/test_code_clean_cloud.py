"""Exercise kvb-code-clean in a cloud session; lizard(), jscpd() and quality() stand in for the tools."""

from __future__ import annotations

import ast
import json
import os
import re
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
CLEAN = SCRIPTS / "clean_cloud.py"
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
UNSAFE = "def load(text):\n    return eval(text)\n"
OLD = COMMENT + "\n\n" + DEFAULT
EVERY = OLD + "\n\n" + LONG
REPAIRED = {
    "cart.py": "def count(items):\n    return sum(items)\n",
    "client.py": "def connect(host, timeout):\n    return host, timeout\n",
    "quote.py": "from invoice import invoice\n\n\ndef quote(rows):\n    return invoice(rows)\n",
    "report.py": "def report(rows):\n    return list(rows)\n",
}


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


def quality(args: list[str]) -> int:
    """Args:
        args: check --base SHA --json.
        QUALITY_FAILS: environment; what to print on stderr before exit 2,
            beside a report without a finding.
        QUALITY_PRINTS: environment; what to print in place of the report.
    """
    if "QUALITY_FAILS" in os.environ:
        print(json.dumps({"findings": [], "notes": [], "unchecked": []}))
        print(os.environ["QUALITY_FAILS"], file=sys.stderr)
        return 2
    if "QUALITY_PRINTS" in os.environ:
        print(os.environ["QUALITY_PRINTS"])
        return 0

    def git(*words: str) -> list[str]:
        return subprocess.run(["git", *words], capture_output=True, text=True, check=True).stdout.splitlines()

    base = args[args.index("--base") + 1]
    fixed = {"rule": "security.eval", "severity": "high", "summary": "eval", "value": None, "commit": None}
    hits = [
        {**fixed, "path": path, "line": line}
        for path in git("diff", "--name-only", "--diff-filter=d", base, "HEAD")
        for line, text in enumerate(git("show", f"HEAD:{path}"), 1)
        if "eval(" in text
    ]
    print(json.dumps({"findings": hits, "notes": git("remote", "get-url", "origin"), "unchecked": []}))
    return 1 if hits else 0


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

    def _state(self) -> list[str]:
        return [self._git(*args) for args in (("status", "--porcelain"), ("diff", "--cached"), ("rev-parse", "HEAD"), ("worktree", "list"), ("stash", "list"), ("count-objects",))]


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
        for script in (COMMENTS, DEFAULTS, PRINCIPLES, CLEAN):
            with self.subTest(script=script.name):
                self.assertEqual(self._run(script, "--base", "origin/main").returncode, 1)
                self.assertEqual(self._state(), before)

    def test_a_shallow_clone_names_the_command_that_fetches_the_merge_base(self):
        self._commit({"cart.py": COMMENT})
        self._commit({"client.py": DEFAULT})
        for scripts, flags in (((COMMENTS, DEFAULTS, PRINCIPLES, CLEAN), ()), ((COMMENTS,), ("--no-single-branch",))):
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


class TestCleanCloud(CloudCase):
    def _clean(self) -> tuple[int, dict[str, str], dict[str, list[str]], str]:
        """Returns:
            The exit code, the table as step to hits, the detail lines per
            step, and the last line.
        """
        done = self._run(CLEAN, "--base", "origin/main")
        self.assertEqual(done.stderr, "")
        lines = done.stdout.splitlines()
        rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in lines if line.startswith("|")]
        self.assertEqual(rows[0], ["step", "hits", "tool", "seconds"])
        for row in rows[2:]:
            self.assertGreaterEqual(float(row[3]), 0)
        details: dict[str, list[str]] = {}
        for step, _, rest in (line.partition("\t") for line in lines if "\t" in line):
            details.setdefault(step, []).append(rest)
        return done.returncode, {row[0]: row[1] for row in rows[2:]}, details, lines[-1]

    def _three_commits(self) -> None:
        self._commit({"cart.py": COMMENT})
        self._commit({"client.py": DEFAULT, "quote.py": COPY})
        self._commit({"report.py": LONG})

    def test_every_violation_of_a_branch_is_named_and_its_repair_is_clean(self):
        self._three_commits()
        code, steps, details, last = self._clean()
        self.assertEqual((code, steps), (1, {"comments": "1", "defaults": "1", "principles": "2", "quality": "0"}))
        places = {step: [line.split("\t")[0] for line in lines] for step, lines in details.items()}
        note = f"note: {self.up}"
        self.assertEqual(places, {"comments": ["cart.py:2"], "defaults": ["client.py:1"], "principles": ["quote.py:2", "report.py:1"], "quality": [note]})
        self.assertEqual(shlex.split(last), ["cloud-agent", "skill", "kvb-code-clean", "open", "comments 1, defaults 1, principles 2, quality 0"])
        self._write(REPAIRED)
        code, steps, details, last = self._clean()
        self.assertEqual((code, set(steps.values()), details), (0, {"0"}, {"quality": [note]}))
        self.assertEqual(shlex.split(last), ["cloud-agent", "skill", "kvb-code-clean", "clean", "comments 0, defaults 0, principles 0, quality 0"])

    def test_quality_judges_uncommitted_and_untracked_work_too(self):
        self._write({".gitignore": "kept.py\n", "kept.py": "x = 1\n"})
        self._git("add", "--force", ".gitignore", "kept.py")
        self._git("commit", "-q", "-m", "a tracked file the ignore rules name")
        self._commit({"edited.py": "x = 1\n", "deleted.py": UNSAFE})
        (self.repo / "deleted.py").unlink()
        (self.repo / ".git" / "info" / "exclude").write_text("excluded.py\n", encoding="utf-8")
        self._write({"edited.py": UNSAFE, "untracked.py": UNSAFE, "kept.py": UNSAFE, "excluded.py": UNSAFE})
        code, steps, details, _ = self._clean()
        self.assertEqual((code, steps["quality"]), (1, "3"))
        places = [line.split("\t")[0] for line in details["quality"]]
        self.assertEqual(places, ["edited.py:2", "kept.py:2", "untracked.py:2", f"note: {self.up}"])

    def test_uncommitted_work_in_a_repository_that_signs_and_hooks_every_commit(self):
        hook = self.repo / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        hook.chmod(0o755)
        for key, value in (("commit.gpgSign", "true"), ("gpg.program", "/bin/false"), ("core.hooksPath", str(hook.parent))):
            self._git("config", "--global", key, value)
        self._write({"edited.py": UNSAFE})
        self.assertEqual(self._clean()[1]["quality"], "1")

    def test_a_missing_tool_opens_its_step_and_the_others_run(self):
        self._three_commits()
        for tool in ("jscpd", "lizard"):
            with self.subTest(tool=tool):
                (self.bin / tool).unlink()
                code, steps, details, last = self._clean()
                self.assertEqual((code, steps), (2, {"comments": "1", "defaults": "1", "principles": "open", "quality": "0"}))
                command = shlex.split(details["principles"][-1].removeprefix("run: "))
                self.assertEqual((re.split("==|@", command[-1])[0], "&&" in command), (tool, False))
                self.assertEqual(shlex.split(last)[3:], ["open", "comments 1, defaults 1, principles open, quality 0"])
                self._stand_in(tool, self.bin / tool)

    def test_a_quality_that_cannot_judge_opens_its_step_with_the_command_that_helps(self):
        self._commit(REPAIRED)
        database = "quality: error: no vulnerability database at /x: run `quality db update` (automatic update failed)"
        no_trivy = "quality: error: no vulnerability database at /x: (automatic update failed: missing tool: trivy)"
        cases = (
            ({"QUALITY_FAILS": database}, ["bash", str(SCRIPTS / "load_quality_db.sh")]),
            ({"QUALITY_FAILS": "quality: error: missing tool: gitleaks"}, ["nix", "profile", "install"]),
            ({"QUALITY_FAILS": no_trivy}, ["nix", "profile", "install"]),
            ({"QUALITY_FAILS": "quality: error: no merge base: shallow clone, fetch full history"}, ["git", "fetch", "--unshallow"]),
            ({"QUALITY_FAILS": "quality: error: unreadable rules"}, [str(self.quality), "doctor"]),
            ({"QUALITY_PRINTS": "no report"}, [str(self.quality), "doctor"]),
        )
        kept = dict(self.env)
        for extra, command in cases:
            with self.subTest(extra=extra):
                self.env = {**kept, **extra}
                code, steps, details, last = self._clean()
                self.assertEqual((code, steps), (2, {"comments": "0", "defaults": "0", "principles": "0", "quality": "open"}))
                self.assertEqual(shlex.split(details["quality"][-1].removeprefix("run: "))[: len(command)], command)
                self.assertEqual(shlex.split(last)[3], "open")
        self.assertIn(f"open: {database}", self._failing(kept, database))

    def _failing(self, env: dict[str, str], said: str) -> list[str]:
        self.env = {**env, "QUALITY_FAILS": said}
        return self._clean()[2]["quality"]

    def test_a_missing_quality_opens_its_step_with_an_install(self):
        self._commit(REPAIRED)
        self.quality.unlink()
        code, steps, details, _ = self._clean()
        self.assertEqual((code, steps["quality"], steps["principles"]), (2, "open", "0"))
        self.assertEqual(shlex.split(details["quality"][-1].removeprefix("run: "))[:3], ["nix", "profile", "install"])

    def test_a_file_a_step_cannot_parse_opens_that_step_alone(self):
        self._commit({"broken.py": "def (:\n", "cart.sh": "x=1\n"})
        code, steps, details, _ = self._clean()
        self.assertEqual((code, steps["comments"], steps["defaults"], steps["quality"]), (2, "open", "open", "0"))
        self.assertTrue(any("broken.py" in line for line in details["comments"]))
        rerun = shlex.split(details["comments"][-1].removeprefix("run: "))
        self.assertEqual(subprocess.run(rerun, env=self.env, capture_output=True, check=False).returncode, 2)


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


class TestLoadQualityDatabase(CloudCase):
    def setUp(self):
        super().setUp()
        installed = self.tmp / "store"
        self.rules = installed / "lib" / "python3.99" / "site-packages" / "quality" / "rules"
        self.rules.mkdir(parents=True)
        sources = "db_repository: ghcr.io/aquasecurity/trivy-db:2\njava_db_repository: ghcr.io/aquasecurity/trivy-java-db:1\n"
        (self.rules / "tools.yml").write_text(sources, encoding="utf-8")
        (self.rules / "tools.yml").chmod(0o444)
        self.log = self.tmp / "tools.yml"
        (installed / "bin").mkdir()
        self.quality.rename(installed / "bin" / "quality")
        (installed / "bin" / "quality").write_text(f'#!/bin/sh\ncp "$4/tools.yml" {shlex.quote(str(self.log))}\n', encoding="utf-8")
        self.quality.symlink_to(installed / "bin" / "quality")
        self.env["PATH"] = "/usr/bin:/bin"

    def _load(self) -> int:
        command = ["bash", str(SCRIPTS / "load_quality_db.sh")]
        return subprocess.run(command, env=self.env, capture_output=True, check=False).returncode

    def test_quality_loads_from_the_mirror_with_the_rules_it_was_installed_with(self):
        self.assertEqual(self._load(), 0)
        registries = {line.split(": ")[1].split("/")[0] for line in self.log.read_text(encoding="utf-8").splitlines()}
        self.assertEqual(registries, {"mirror.gcr.io"})
        self.assertEqual(list(self.tmp.glob("tmp.*")), [])

    def test_a_quality_without_its_rules_fails_before_it_loads_anything(self):
        shutil.rmtree(self.rules)
        self.assertNotEqual(self._load(), 0)
        self.assertFalse(self.log.exists())
        self.assertEqual(list(self.tmp.glob("tmp.*")), [])


if __name__ == "__main__":
    unittest.main()
