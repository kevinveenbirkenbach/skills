"""Exercise quickcheck.py: planted faults in the staged content of temporary git repositories."""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import dataclass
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


@dataclass(frozen=True)
class Fault:
    check: str
    file: str
    line: int
    clean: dict[str, str]
    faulty: dict[str, str | None]


def one(check: str, file: str, line: int, clean: str, faulty: str) -> Fault:
    return Fault(check, file, line, {file: clean}, {file: faulty})


FAULTS = (
    one("quality", "app/quality.py", 2, "A = 1\n", "A = 1\nB = 2  # fault-quality\n"),
    one("jscpd", "app/clone.py", 2, "A = 1\n", "A = 1\nB = 2  # fault-jscpd\n"),
    one("ruff", "app/ruff.py", 3, "A = 1\n", "A = 1\n\nB = 2  # fault-ruff\n"),
    one("shellcheck", "bin/run", 2, "#!/usr/bin/env bash\n", "#!/usr/bin/env bash\necho $1 # fault-shellcheck\n"),
    one("markdownlint", "docs/lint.md", 3, "# Lint\n", "# Lint\n\n#fault-markdownlint\n"),
    Fault("package", "fresh/mod.py", 1, {"fresh/mod.py": "A = 1\n", "fresh/__init__.py": ""}, {"fresh/mod.py": "A = 1\n", "fresh/__init__.py": None}),
    one("json", "data/a.json", 3, '{"a": 1}\n', '{\n "a": 1\n "b": 2\n}\n'),
    one("yaml", "data/a.yml", 2, "a: 1\n", "a: 1\nb: [1\n"),
    one("toml", "data/a.toml", 2, "a = 1\n", "a = 1\nb = \n"),
    one("link", "docs/links.md", 3, "# Links\n\n[base](../app/base.py)\n", "# Links\n\n[base](../app/gone.py)\n"),
    Fault("requirement", "docs/requirements/002-second.md", 1,
          {"docs/requirements/002-second.md": "# 002 - Second\n", "docs/requirements/README.md": f"{README}- [002 - Second](002-second.md)\n"},
          {"docs/requirements/002-second.md": "# 002 - Second\n", "docs/requirements/README.md": README}),
    one("skill-words", "skills/long/SKILL.md", 599, SKILL, SKILL + "word\n" * 600),
    one("budget", "skills/wide/SKILL.md", 1, SKILL, f"---\nname: wide\ndescription: {'word ' * 30}\n---\n"),
    one("conflict", "data/notes.txt", 2, "a\n", "a\n<<<<<<< HEAD\nb\n=======\nc\n>>>>>>> other\n"),
)


class Repositories(unittest.TestCase):
    def setUp(self):
        self.repo, self.env = self.fresh()

    def fresh(self) -> tuple[Path, dict[str, str]]:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name).resolve()
        repo, bin_dir, nix = root / "repo", root / "bin", root / "home" / ".nix-profile" / "bin"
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


class TestPlantedFaults(Repositories):
    def test_each_fault_alone_is_the_only_finding_and_its_repaired_twin_is_clean(self):
        for fault in FAULTS:
            with self.subTest(check=fault.check):
                self.repo, self.env = self.fresh()
                self.stage(fault.clean)
                self.assertEqual(self.named(), [])
                self.stage(fault.faulty)
                self.assertEqual(self.named(), [(fault.check, fault.file, fault.line)])

    def test_all_faults_together_are_named_in_one_run_that_ends_with_their_number(self):
        for fault in FAULTS:
            self.stage(fault.faulty)
        self.assertEqual(self.named(), sorted((fault.check, fault.file, fault.line) for fault in FAULTS))
        done = self.run_on(self.repo, self.env)
        *rows, _, verdict = done.stdout.splitlines()
        self.assertEqual((done.returncode, verdict, len(rows)), (1, f"findings: {len(FAULTS)}", len(FAULTS)))
        self.assertEqual({len(row.split("\t")) for row in rows}, {4})

    def test_a_fault_only_in_the_working_tree_is_not_named(self):
        for fault in FAULTS:
            self.stage(fault.clean)
        for fault in FAULTS:
            self.write(self.repo, fault.faulty)
        done = self.run_on(self.repo, self.env)
        self.assertEqual((done.returncode, done.stdout.splitlines()[-1]), (0, "clean"))

    def test_a_staged_fault_is_named_though_the_working_tree_is_repaired(self):
        for fault in FAULTS:
            self.stage(fault.faulty)
        for fault in FAULTS:
            self.write(self.repo, fault.clean)
        self.assertEqual(self.named(), sorted((fault.check, fault.file, fault.line) for fault in FAULTS))


class TestIncomplete(Repositories):
    def test_an_empty_path_folder_ends_incomplete(self):
        self.stage({"app/new.py": "A = 1\n"})
        empty = self.repo.parent / "empty"
        empty.mkdir()
        done = self.run_on(self.repo, {**self.env, "PATH": str(empty)})
        self.assertEqual((done.returncode, done.stdout.splitlines()[-1]), (3, "incomplete: git"))

    def test_with_git_alone_every_missing_tool_is_named_with_its_install_command(self):
        self.stage({"app/new.py": "A = 1\n", "run.sh": "#!/bin/sh\n", "new.md": "# New\n"})
        for tool in TOOLS:
            Path(self.env["PATH"], tool).unlink()
        code, report = self.report(self.repo, {**self.env, "HOME": str(self.repo.parent)})
        self.assertEqual((code, report["verdict"]), (3, "incomplete: jscpd, markdownlint-cli2, quality, ruff, shellcheck"))
        self.assertTrue(all("install" in row["install"] for row in report["not_checked"]))

    def test_findings_win_over_a_missing_tool_that_stays_named(self):
        self.stage({"data/a.json": "{", "app/new.py": "A = 1\n"})
        Path(self.env["PATH"], "ruff").unlink()
        code, report = self.report(self.repo, self.env)
        self.assertEqual((code, report["verdict"], [row["tool"] for row in report["not_checked"]]), (1, "findings: 1", ["ruff"]))

    def test_a_tool_that_fails_or_answers_nonsense_is_not_clean(self):
        self.stage({"app/new.py": "A = 1\n"})
        for body in ("import sys; sys.exit(2)", "print('no json')", "import sys; print('[]'); sys.exit(1)"):
            with self.subTest(body=body):
                Path(self.env["PATH"], "ruff").write_text(f"#!{sys.executable}\n{body}\n", encoding="utf-8")
                code, report = self.report(self.repo, self.env)
                self.assertEqual((code, report["verdict"]), (3, "incomplete: ruff"))

    def test_a_tool_the_repository_has_no_files_or_settings_for_is_left_out_silently(self):
        for tool in TOOLS:
            Path(self.env["PATH"], tool).unlink()
        self.git(self.repo, self.env, "rm", "-q", "--cached", ".markdownlint.json")
        self.write(self.repo, {".markdownlint.json": None})
        self.commit(self.repo, self.env)
        self.stage({"notes.md": "# Notes\n", "data/a.json": "{}\n"})
        self.assertEqual(self.named(), [])


LIMITS = """
import subprocess, sys, time
from pathlib import Path
sys.path.append({scripts!r})
from quickcheck import runner

FOLDER = Path({folder!r})
HOLD = "import fcntl, sys, time; lock = open(sys.argv[1], 'w'); fcntl.flock(lock, fcntl.LOCK_EX); open(sys.argv[2], 'w').close(); time.sleep(60)"

def hangs(staged):
    subprocess.run([sys.executable, "-c", HOLD, str(FOLDER / "lock"), str(FOLDER / "held")])

def crashes(staged):
    raise RuntimeError("planted")

def marks(staged):
    begin = time.monotonic()
    time.sleep(0.2)
    with (FOLDER / "spans").open("a") as spans:
        spans.write(f"{{begin}} {{time.monotonic()}}\\n")
    return []

if __name__ == "__main__":
    checks = tuple(runner.Check(name, run, "install " + name) for name, run in (("hangs", hangs), ("crashes", crashes), *((f"m{{n}}", marks) for n in range(8))))
    for rows, at_once, seconds in ((checks, 4, 6), ((checks[0], checks[2]), 1, 1)):
        found, unchecked = runner.run_all(rows, None, at_once, time.monotonic() + seconds)
        print(found, [(row.tool, row.install) for row in unchecked])
"""


class TestLimits(Repositories):
    def test_a_late_check_is_killed_with_its_children_a_crash_is_unchecked_and_four_run_at_most(self):
        folder = self.repo.parent
        script = folder / "limits.py"
        script.write_text(LIMITS.format(scripts=str(SCRIPTS), folder=str(folder)), encoding="utf-8")
        done = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, check=True, timeout=30)
        self.assertEqual(done.stdout.splitlines(), ["[] [('crashes', 'install crashes'), ('hangs', 'install hangs')]", "[] [('hangs', 'install hangs'), ('m0', 'install m0')]"])
        self.assertIn("RuntimeError: planted", done.stderr)
        self.assertTrue((folder / "held").exists())
        asked = time.monotonic()
        with (folder / "lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
        self.assertLess(time.monotonic() - asked, 10)
        spans = [tuple(map(float, row.split())) for row in (folder / "spans").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(spans), 8)
        self.assertLessEqual(max(sum(begin <= at < end for begin, end in spans) for at, _ in spans), 4)


class TestRules(Repositories):
    def test_a_folder_needs_a_package_file_only_for_new_modules_outside_the_exceptions(self):
        self.stage({"old/mod.py": "A = 1\n"})
        self.commit(self.repo, self.env)
        self.stage({
            "old/mod.py": "A = 2\n", "script/run.py": "#!/usr/bin/env python3\n", "top.py": "A = 1\n", "tests/test_a.py": "A = 1\n",
            "tools/a.py": "A = 1\n", "tests/deep/test_b.py": "A = 1\n", "app/__init__.py": None,
        })
        self.assertEqual(self.named(), [("package", "app/base.py", 1), ("package", "tests/deep/test_b.py", 1)])

    def test_only_a_relative_link_that_leads_nowhere_is_named(self):
        alive = (
            "[a](app/base.py#L1) [b](<app/base.py> 'title') ![c](./docs/) [d](#here) [e](https://x.example/y) [f](/root.md)\n"
            "[g](../../issues) [h]({{ url }}) `[i](gone.md)` [`j`](app/base.py) [k](docs/a%20b_(1).md)\n"
            "```\n[l](gone.md)\n```\n<!-- [m](gone.md) -->\n[^1]: gone.md\n[n]: app/base.py\n[Note]: words about it\n"
            "1. a\n\n     ```md\n     [o](gone.md)\n     ```\n"
        )
        self.stage({"docs/a b_(1).md": "# A\n", "alive.md": alive, "dead.md": '# Dead\n[a](gone.md "x")\n\n[b]: gone/\n<img src="gone.png">\n~~~\n~~~\n[c](app/gone.md#x)\n'})
        self.assertEqual(self.named(), [("link", "dead.md", line) for line in (2, 4, 5, 8)])

    def test_a_link_that_was_dead_before_is_named_only_once_its_file_moves(self):
        self.stage({"old.md": "# Old\n\n[a](never.md)\n"})
        self.commit(self.repo, self.env)
        self.stage({"old.md": "# Old\n\n[a](never.md)\n[b](app/base.py)\n"})
        self.assertEqual(self.named(), [])
        self.stage({"old.md": None, "docs/old.md": "# Old\n\n[a](never.md)\n[b](app/base.py)\n"})
        self.assertEqual(self.named(), [("link", "docs/old.md", 3), ("link", "docs/old.md", 4)])

    def test_a_staged_deletion_names_the_link_it_breaks_elsewhere(self):
        self.stage({"guide/one.md": "# One\n", "index.md": "# Index\n\n[one](guide/one.md)\n[guide](guide)\n[old](never.md)\n"})
        self.commit(self.repo, self.env)
        self.stage({"guide/one.md": None})
        self.assertEqual(self.named(), [("link", "index.md", 3), ("link", "index.md", 4)])

    def test_a_requirement_number_taken_twice_is_named_once_at_the_new_file(self):
        lines = "".join(f"- [{name}]({name}.md)\n" for name in ("001-again", "002-a", "002-b", "003-only"))
        self.stage({"docs/requirements/README.md": README + lines, **{f"docs/requirements/{name}.md": f"# {name}\n" for name in ("001-again", "002-a", "002-b", "003-only")}})
        self.assertEqual(self.named(), [("requirement", "docs/requirements/001-again.md", 1), ("requirement", "docs/requirements/002-b.md", 1)])

    def test_readable_dialects_and_headings_are_no_findings(self):
        self.stage({
            "tsconfig.json": '// base\n{"a": "//x", /* y */ "b": [1, 2,],}\n', "data/tags.yml": "a: !vault |\n  x\n---\nb: !Ref c\n",
            "templates/a.yml": "{% if a %}\na: {{ b }}\n{% endif %}\n", "docs/head.md": "Installation\n=======\n", "app/doc.py": '"""Example\n=======\n"""\n',
        })
        self.assertEqual(self.named(), [])

    def test_a_lone_separator_and_an_unmerged_path_are_conflicts(self):
        self.stage({"data/lone.txt": "a\n", "data/both.txt": "a\n"})
        self.commit(self.repo, self.env)
        self.git(self.repo, self.env, "switch", "-q", "-c", "side")
        self.stage({"data/both.txt": "side\n"})
        self.commit(self.repo, self.env)
        self.git(self.repo, self.env, "switch", "-q", "main")
        self.stage({"data/both.txt": "main\n"})
        self.commit(self.repo, self.env)
        with self.assertRaises(subprocess.CalledProcessError):
            self.git(self.repo, self.env, "merge", "side")
        self.write(self.repo, {"data/lone.js": "const value = 1;\n=======\n"})
        self.git(self.repo, self.env, "add", "data/lone.js")
        self.assertEqual(self.named(), [("conflict", "data/both.txt", 1), ("conflict", "data/lone.js", 2)])

    def test_a_first_commit_and_a_subfolder_are_checked_and_wrong_use_exits_2(self):
        self.git(self.repo, self.env, "update-ref", "-d", "HEAD")
        self.stage({"data/a.json": "{"})
        code, report = self.report(self.repo / "app", self.env)
        self.assertEqual((code, report["findings"][0]["file"], report["files"]), (1, "data/a.json", len(BASE) + 1))
        for wrong in (self.repo.parent, self.repo / "missing"):
            self.assertEqual(self.run_on(wrong, self.env).returncode, 2)
        self.assertEqual(self.run_on(self.repo, self.env, "--unknown").returncode, 2)


BLOCK = "def shared(a, b):\n" + "".join(f"    v{n} = a * {n} + b - {n * 3}\n" for n in range(20)) + "    return v1\n"
REAL = {
    "ruff": ({"app/real.py": "A = 1\nimport os\n", "ruff.toml": "extend-exclude = ['gen']\n", "gen/b.py": "#!/bin/true\nimport os\n"}, ("ruff", "app/real.py", 2)),
    "shellcheck": ({"run.sh": "#!/bin/sh\necho $1\n"}, ("shellcheck", "run.sh", 2)),
    "markdownlint-cli2": ({"docs/a [(#1é)].md": "# Real\n\n#Bad\n", ".markdownlint-cli2.yaml": "ignores: [app]\n", "app/b.md": "#Bad\n"}, ("markdownlint", "docs/a [(#1é)].md", 3)),
    "jscpd": ({"app/one.py": BLOCK, "app/two.py": f"A = 1\n\n\n{BLOCK}"}, ("jscpd", "app/one.py", 1)),
}


class TestRealTools(Repositories):
    def test_each_installed_tool_names_its_fault_in_the_format_the_script_reads(self):
        for tool, (files, expected) in REAL.items():
            with self.subTest(tool=tool):
                real = shutil.which(tool)
                if real is None:
                    self.skipTest(f"{tool} is not installed")
                self.repo, self.env = self.fresh()
                link = Path(self.env["PATH"], tool)
                link.unlink()
                link.symlink_to(Path(real).resolve() if tool in ("ruff", "shellcheck") else real)
                self.env = {**self.env, "PATH": os.pathsep.join([self.env["PATH"], os.environ["PATH"]])}
                self.stage(files)
                self.assertEqual(self.named(), [expected])


if __name__ == "__main__":
    unittest.main()
