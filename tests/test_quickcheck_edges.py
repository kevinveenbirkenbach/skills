"""Exercise quickcheck.py where git, the settings of a repository or an odd file could mislead it."""

from __future__ import annotations

import itertools
import json
import shlex
import subprocess
import sys
import unittest
from dataclasses import dataclass
from pathlib import Path

from quickcheck_support import QUICKCHECK, SKILL, Repositories


@dataclass(frozen=True)
class Edge:
    name: str
    before: dict[str, str | None]
    staged: dict[str, str | None]
    named: list[tuple[str, str, int]]


SMALL_BUDGET = "import sys\nprint('SKILL.md over 3: demo')\nsys.exit(1)\n"
SCRIPT = "#!/bin/sh\necho $1 # fault-shellcheck\n"
POINTER = "version https://git-lfs.github.com/spec/v1\noid sha256:0\nsize 1\n"
COMMENTED = '{\n  // all of it\n  "default": true,\n}\n'
EDGES = (
    Edge("a fence closed on its own line", {}, {"a.md": "```a```\n\n[x](gone.md)\n"}, [("link", "a.md", 3)]),
    Edge("a reference link in a CRLF file", {}, {"a.md": "# A\r\n\r\n[a]: gone.md\r\n"}, [("link", "a.md", 3)]),
    Edge("escaped signs in a link", {}, {"a.md": "[a](b\\_c.md) [b](d&amp;e.md)\n", "b_c.md": "# B\n", "d&e.md": "# D\n"}, []),
    Edge("a left-over base marker", {}, {"a.txt": "a\n||||||| base\nb\n"}, [("conflict", "a.txt", 2)]),
    Edge("a separator below a short line of code", {}, {"a.py": "a = 1\n=======\n"}, [("conflict", "a.py", 2)]),
    Edge("markers in a file kept out of the diff", {}, {".gitattributes": "*.lock -diff\n", "a.lock": "a\n>>>>>>> b\n"}, [("conflict", "a.lock", 2)]),
    Edge("a budget.py with a lower limit", {"scripts/budget.py": SMALL_BUDGET}, {"skills/demo/SKILL.md": SKILL + "more\n"}, [("budget", "skills/demo/SKILL.md", 1)]),
    Edge("a budget.py that names a skill this change leaves alone", {"scripts/budget.py": SMALL_BUDGET}, {"skills/other/SKILL.md": SKILL}, []),
    Edge("a script with a dot in its name", {}, {"bin/run-1.2": SCRIPT, "bin/run.sh.j2": SCRIPT, "bin/window.tcl": SCRIPT}, [("shellcheck", "bin/run-1.2", 2)]),
    Edge("short headings in plain text", {}, {"a.rst": "News\n====\n\nv1.10.0\n=======\n\n- a\n", "b.txt": "=======\nInstall\n=======\n\nx\n"}, []),
    Edge("a separator in a short list", {}, {"a.txt": "mypy\n=======\nruff\n", "b.rst": "one\ntwo\n=======\n"}, [("conflict", "a.txt", 2), ("conflict", "b.rst", 3)]),
    Edge("settings that govern another folder", {"pyproject.toml": None, "lib/ruff.toml": "\n"}, {"app/a.py": "A = 1  # fault-ruff\n", "lib/a.sh": "true\n"}, []),
    Edge("a file git lfs holds", {}, {"a.json": POINTER, "a.py": f"{POINTER}# fault-ruff\n"}, []),
    Edge("a template of a data file", {}, {"templates/a.json": '{"a": {{ b }}}\n', "templates/b.toml": "a = {{ b }}\n"}, []),
    Edge("a commented settings file", {}, {".markdownlint.json": COMMENTED, ".devcontainer.json": COMMENTED}, []),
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
        self.stage({"skills/demo/SKILL.md": SKILL + "more\n"})
        self.write(self.repo, {"new dir/__init__.py": "", "skills/new/SKILL.md": SKILL})
        self.git(self.repo, self.env, "add", "--intent-to-add", "new dir/__init__.py", "skills/new/SKILL.md")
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
        self.stage({"a.md": "\n".join(lines), "a.toml": "a = 1\n", 'é".txt': "a\n<<<<<<< a\n"})
        for key, value in (("diff.interHunkContext", "9"), ("core.quotePath", "false")):
            self.git(self.repo, self.env, "config", key, value)
        self.write(self.repo, {".gitattributes": "*.txt -diff\n*.toml working-tree-encoding=UTF-16\n"})
        self.env = {**self.env, "GIT_DIFF_OPTS": "-u5"}
        self.assertEqual(self.named(), [("conflict", 'é".txt', 2), ("link", "a.md", 8)])

    def test_a_hook_judges_the_index_of_the_commit_and_of_no_other_work_tree(self):
        other = self.repo.parent / "other"
        self.git(self.repo, self.env, "worktree", "add", "-q", str(other), "-b", "other")
        answer = self.repo.parent / "answer"
        self.write(self.repo, {".git/hooks/pre-commit": f"#!/bin/sh\ncd \"$FROM\" && '{sys.executable}' '{QUICKCHECK}' --json --repo \"$ASKED\" > '{answer}'\nexit 1\n"})
        (self.repo / ".git/hooks/pre-commit").chmod(0o755)
        for repo in (self.repo, other):
            self.write(repo, {f"{repo.name}.json": "{\n", "app/base.py": "BASE = 2\n"})
            self.git(repo, self.env, "add", f"{repo.name}.json")
        for committed, asked, flags, enters in itertools.product((self.repo, other), (self.repo, other), ((), ("--all",)), (False, True)):
            with self.subTest(committed=committed.name, asked=asked.name, flags=flags, enters=enters):
                folder = str(asked / "app")
                answer.unlink(missing_ok=True)
                with self.assertRaises(subprocess.CalledProcessError):
                    self.git(committed, {**self.env, "FROM": folder if enters else ".", "ASKED": "." if enters else folder}, "commit", "-m", "x", *flags)
                report = json.loads(answer.read_text(encoding="utf-8"))
                self.assertEqual([row["file"] for row in report["findings"]], [f"{asked.name}.json"])
                self.assertEqual(report["files"], 2 if flags and committed == asked else 1)

    def test_the_repository_the_environment_names_is_judged_only_for_its_own_folder(self):
        private, outside = self.repo.parent / "private.git", self.repo.parent
        self.git(self.repo, self.env, "init", "-q", "--bare", str(private))
        named = {**self.env, "GIT_DIR": str(private), "GIT_WORK_TREE": str(self.repo)}
        self.write(self.repo, {"data/private.json": "{\n"})
        self.git(self.repo, named, "add", "data/private.json")
        for asked in (self.repo, self.repo / "data"):
            self.assertEqual([row["file"] for row in self.report(asked, named)[1]["findings"]], ["data/private.json"])
        nested = self.repo / "nested"
        self.git(self.repo, self.env, "init", "-q", str(nested))
        self.assertEqual(self.report(nested, named)[1]["files"], 0)
        self.assertEqual(self.run_on(outside, named).returncode, 2)
        self.assertEqual(self.report(self.repo, {**self.env, "GIT_DIR": str(private)})[1]["files"], 0)
        relative = subprocess.run([sys.executable, str(QUICKCHECK), "--repo", "."], cwd=self.repo, env={**named, "GIT_WORK_TREE": "."}, capture_output=True, text=True, check=False)
        self.assertEqual((relative.returncode, relative.stdout), (2, ""))

    def test_odd_names_stay_on_one_printable_line_in_any_encoding(self):
        self.stage({"data/é\x1b[2J\nclean.json": "{\n"})
        done = self.run_on(self.repo, {**self.env, "PYTHONIOENCODING": "ascii"})
        self.assertEqual((done.returncode, done.stderr, len(done.stdout.splitlines())), (1, "", 3))
        self.assertTrue(done.stdout.replace("\t", "").replace("\n", "").isprintable())

    def test_a_markdownlint_that_names_an_unknown_file_or_rewrites_one_is_not_clean(self):
        self.stage({"docs/a.md": "# A\n"})
        for body in ("print('docs/b.md:1:1 error MD001/x y', file=sys.stderr); sys.exit(1)", "open(sys.argv[-1], 'a').write('more')"):
            with self.subTest(body=body):
                Path(self.env["PATH"], "markdownlint-cli2").write_text(f"#!{sys.executable}\nimport sys\n{body}\n", encoding="utf-8")
                code, report = self.report(self.repo, self.env)
                self.assertEqual((code, report["verdict"]), (3, "incomplete: markdownlint-cli2"))


if __name__ == "__main__":
    unittest.main()
