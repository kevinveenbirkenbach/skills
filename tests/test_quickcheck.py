"""Exercise quickcheck.py: planted faults in the staged content of temporary git repositories."""

from __future__ import annotations

import fcntl
import os
import shlex
import shutil
import signal
import subprocess
import sys
import time
import unittest
from dataclasses import dataclass
from pathlib import Path

from quickcheck_support import (
    BASE,
    QUICKCHECK,
    README,
    REAL,
    SCRIPTS,
    SKILL,
    TOOLS,
    Repositories,
)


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

    def test_a_slow_filter_ends_with_the_time_and_is_not_clean(self):
        self.stage({".gitattributes": "*.txt filter=slow\n", "a.txt": "a\n"})
        self.git(self.repo, self.env, "config", "filter.slow.smudge", f"'{sys.executable}' -c 'import time; time.sleep(60)'")
        code = (
            "import sys, time; from pathlib import Path; sys.path.append(sys.argv[1]); from quickcheck import staged\n"
            "try: staged.read(Path(sys.argv[2]), Path(sys.argv[3]), time.monotonic() + 1)\n"
            "except staged.NotChecked as error: print(error.tool)\n"
        )
        done = subprocess.run([sys.executable, "-c", code, str(SCRIPTS), str(self.repo), self.env["TMPDIR"]], env=self.env, capture_output=True, text=True, check=True, timeout=30)
        self.assertEqual(done.stdout, "git\n")

    def test_a_closed_terminal_leaves_no_process_and_no_folder(self):
        self.stage({"app/new.py": "A = 1\n"})
        folder = self.repo.parent
        hold = f"import fcntl, time; lock = open({str(folder / 'lock')!r}, 'w'); fcntl.flock(lock, fcntl.LOCK_EX); open({str(folder / 'held')!r}, 'w').close(); time.sleep(60)"
        Path(self.env["PATH"], "ruff").write_text(f"#!{sys.executable}\n{hold}\n", encoding="utf-8")
        process = subprocess.Popen([sys.executable, str(QUICKCHECK), "--repo", str(self.repo)], env=self.env, stdout=subprocess.DEVNULL)
        end = time.monotonic() + 30
        while not (folder / "held").exists() and time.monotonic() < end:
            time.sleep(0.05)
        process.send_signal(signal.SIGHUP)
        self.assertEqual(process.wait(timeout=10), 128 + signal.SIGHUP)
        self.assertEqual(list(Path(self.env["TMPDIR"]).iterdir()), [])
        with (folder / "lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)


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


@dataclass(frozen=True)
class Edge:
    name: str
    before: dict[str, str | None]
    staged: dict[str, str | None]
    named: list[tuple[str, str, int]]


SMALL_BUDGET = "import sys\nprint('SKILL.md over 3: demo')\nsys.exit(1)\n"
EDGES = (
    Edge("a fence closed on its own line", {}, {"a.md": "```a```\n\n[x](gone.md)\n"}, [("link", "a.md", 3)]),
    Edge("a reference link in a CRLF file", {}, {"a.md": "# A\r\n\r\n[a]: gone.md\r\n"}, [("link", "a.md", 3)]),
    Edge("escaped signs in a link", {}, {"a.md": "[a](b\\_c.md) [b](d&amp;e.md)\n", "b_c.md": "# B\n", "d&e.md": "# D\n"}, []),
    Edge("a left-over base marker", {}, {"a.txt": "a\n||||||| base\nb\n"}, [("conflict", "a.txt", 2)]),
    Edge("a separator below a short line of code", {}, {"a.py": "a = 1\n=======\n"}, [("conflict", "a.py", 2)]),
    Edge("markers in a file kept out of the diff", {}, {".gitattributes": "*.lock -diff\n", "a.lock": "a\n>>>>>>> b\n"}, [("conflict", "a.lock", 2)]),
    Edge("a budget.py with a lower limit", {"scripts/budget.py": SMALL_BUDGET}, {"skills/demo/SKILL.md": SKILL + "more\n"}, [("budget", "skills/demo/SKILL.md", 1)]),
    Edge("settings that govern another folder", {"pyproject.toml": None, "lib/ruff.toml": "\n"}, {"app/a.py": "A = 1  # fault-ruff\n", "lib/a.sh": "true\n"}, []),
    Edge("a file git lfs holds", {}, {"a.json": "version https://git-lfs.github.com/spec/v1\noid sha256:0\nsize 1\n"}, []),
    Edge("a template of a data file", {}, {"templates/a.json": '{"a": {{ b }}}\n', "templates/b.toml": "a = {{ b }}\n"}, []),
    Edge("a commented settings file", {}, {".markdownlint.json": '{\n  // all rules\n  "default": true,\n}\n'}, []),
    Edge("a number longer than Python converts", {}, {"a.json": f'{{"a": 1{"0" * 5000}}}\n'}, []),
)


class TestEdges(Repositories):
    def test_each_edge_is_judged_as_the_later_checks_do(self):
        for edge in EDGES:
            with self.subTest(edge=edge.name):
                self.repo, self.env = self.fresh()
                self.write(self.repo, edge.before)
                self.git(self.repo, self.env, "add", "--all")
                self.git(self.repo, self.env, "commit", "-q", "--allow-empty", "-m", "x")
                self.stage(edge.staged)
                self.assertEqual(self.named(), edge.named)

    def test_a_package_file_only_announced_is_missing_and_a_linked_settings_file_counts(self):
        self.stage({"pyproject.toml": None, "config/ruff.toml": "\n", "new dir/a.py": "A = 1  # fault-ruff\n"})
        (self.repo / "ruff.toml").symlink_to("config/ruff.toml")
        self.write(self.repo, {"new dir/__init__.py": ""})
        self.git(self.repo, self.env, "add", "ruff.toml")
        self.git(self.repo, self.env, "add", "--intent-to-add", "new dir/__init__.py")
        self.assertEqual(self.named(), [("package", "new dir/a.py", 1), ("ruff", "new dir/a.py", 1)])
        _, report = self.report(self.repo, self.env)
        repairs = {row["check"]: shlex.split(row["repair"]) for row in report["findings"]}
        self.assertIn("new dir/__init__.py", repairs["package"])

    def test_a_staged_file_outside_a_sparse_checkout_is_read(self):
        self.stage({"data/a.json": "{\n"})
        self.git(self.repo, self.env, "update-index", "--skip-worktree", "data/a.json")
        (self.repo / "data/a.json").unlink()
        self.assertEqual(self.named(), [("json", "data/a.json", 1)])

    def test_a_link_into_a_submodule_is_taken_as_alive(self):
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, env=self.env, capture_output=True, text=True, check=True).stdout.strip()
        self.stage({"a.md": "[a](vendor/lib/README.md) [b](vendor/lib)\n"})
        self.git(self.repo, self.env, "update-index", "--add", "--cacheinfo", f"160000,{head},vendor/lib")
        self.assertEqual(self.named(), [])

    def test_unstaged_attributes_and_the_diff_settings_of_the_user_change_nothing(self):
        lines = [f"line {number}" for number in range(1, 10)]
        lines[4] = "[old](never.md)"
        self.stage({"a.md": "\n".join(lines)})
        self.commit(self.repo, self.env)
        lines[2], lines[7] = "changed", "[new](gone.md)"
        self.stage({"a.md": "\n".join(lines), "a.toml": "a = 1\n", "a.txt": "<<<<<<< a\n"})
        self.git(self.repo, self.env, "config", "diff.interHunkContext", "9")
        self.write(self.repo, {".gitattributes": "*.txt -diff\n*.toml working-tree-encoding=UTF-16\n"})
        self.assertEqual(self.named(), [("conflict", "a.txt", 1), ("link", "a.md", 8)])

    def test_a_hook_judges_its_own_index_and_never_leaks_into_another_repository(self):
        other, _ = self.fresh()
        self.write(other, {"other.json": "{\n"})
        self.git(other, self.env, "add", "other.json")
        self.stage({"own.json": "{\n"})
        own, foreign = ({**self.env, "GIT_DIR": str(repo / ".git"), "GIT_INDEX_FILE": str(repo / ".git" / "index")} for repo in (self.repo, other))
        for env in (own, foreign):
            code, report = self.report(self.repo, env)
            self.assertEqual((code, [row["file"] for row in report["findings"]]), (1, ["own.json"]))

    def test_odd_names_stay_on_one_printable_line_in_any_encoding(self):
        self.stage({"data/é\x1b[2J\nclean.json": "{\n"})
        done = self.run_on(self.repo, {**self.env, "PYTHONIOENCODING": "ascii"})
        self.assertEqual((done.returncode, done.stderr, len(done.stdout.splitlines())), (1, "", 3))
        self.assertTrue(done.stdout.replace("\t", "").replace("\n", "").isprintable())

    def test_markdownlint_rows_about_an_unknown_file_are_not_clean(self):
        self.stage({"docs/a.md": "# A\n"})
        body = "import sys; print('docs/b.md:1:1 error MD001/x y', file=sys.stderr); sys.exit(1)"
        Path(self.env["PATH"], "markdownlint-cli2").write_text(f"#!{sys.executable}\n{body}\n", encoding="utf-8")
        code, report = self.report(self.repo, self.env)
        self.assertEqual((code, report["verdict"]), (3, "incomplete: markdownlint-cli2"))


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
