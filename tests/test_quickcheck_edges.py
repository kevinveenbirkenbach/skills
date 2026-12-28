from __future__ import annotations

import itertools
import json
import os
import shlex
import shutil
import subprocess
import sys
import unittest
from dataclasses import dataclass
from pathlib import Path

from _quickcheck_support import (
    QUICKCHECK,
    SKILL,
    STAND_IN,
    TOOL_TEXT,
    TOOLS,
    Repositories,
)
from stubs import stub


@dataclass(frozen=True)
class Edge:
    name: str
    before: dict[str, str | None]
    staged: dict[str, str | None]
    named: list[tuple[str, str, int]]


SMALL_BUDGET, CHAIN_BUDGET = (
    {"scripts/budget.py": TOOL_TEXT, "scripts/budget.py.answer": json.dumps({"stdout": row, "code": 1})}
    for row in ("SKILL.md over 3: demo\n", "commit chain over 1200: 1300 words\n")
)
SCRIPT = "#!/bin/sh\necho $1 # fault-shellcheck\n"
SHELL_LINES = {"a": "/bin/ash", "b": "/bin/busybox sh", "c": "/usr/bin/env -S LANG=C bash -e", "d.sh": "/bin/ash"}
POINTER = "version https://git-lfs.github.com/spec/v1\noid sha256:0\nsize 1\n"
DEPENDENCY = '{"devDependencies": {"markdownlint-cli2": "1"}, "overrides": {"markdownlint-cli2": {"js-yaml": "4"}}}\n'
LINTED = {"a.md": "# A\n#fault-markdownlint\n"}
COMMENTED = '{\n  // all of it\n  "default": true,\n}\n'
EDGES = (
    Edge("a fence closed on its own line", {}, {"a.md": "```a```\n\n[x](gone.md)\n"}, [("link", "a.md", 3)]),
    Edge("a fence that ends with its quote", {}, {"a.md": "# A\n\n> ```\n> code\n\n[x](gone.md)\n"}, [("link", "a.md", 6)]),
    Edge("a fence after one that ended with its quote", {}, {"a.md": "> ```\n> [w](gone.md)\n\n[x](gone.md)\n\n```\n[y](gone.md)\n```\n"}, [("link", "a.md", 4)]),
    Edge("an indented fence without an end", {}, {"a.md": "# A\n\nWrite:\n\n    ```\n\n[x](gone.md)\n"}, [("link", "a.md", 7)]),
    Edge("a fence inside a comment", {}, {"a.md": "# A\n\n<!-- old\n```sh\n-->\n\n[x](gone.md)\n"}, [("link", "a.md", 7)]),
    Edge("a comment sign inside a fence", {}, {"a.md": "# A\n\n```html\n<!-- a\n-->\n[w](gone.md)\n<!-- open\n```\n\n[x](gone.md)\n\n-->\n"}, [("link", "a.md", 10)]),
    Edge("a fence deeper inside another one", {}, {"a.md": "```md\n1. a\n\n    ```sh\n    b\n    ```\n```\n\n[x](gone.md)\n"}, [("link", "a.md", 9)]),
    Edge("a list item inside a fence that starts with a fence", {}, {"a.md": "```md\n- ```\n  b\n```\n\n[x](gone.md)\n"}, [("link", "a.md", 6)]),
    Edge("a reference link in a CRLF file", {}, {"a.md": "# A\r\n\r\n[a]: gone.md\r\n"}, [("link", "a.md", 3)]),
    Edge("escaped signs in a link", {}, {"a.md": "[a](b\\_c.md) [b](d&amp;e.md)\n", "b_c.md": "# B\n", "d&e.md": "# D\n"}, []),
    Edge("a heading above a conflict", {}, {"a.md": "Install\n=======\n\n<<<<<<< a\nb\n=======\nc\n>>>>>>> d\n"}, [("conflict", "a.md", 4)]),
    Edge("a sign YAML does not allow", {}, {"a.yml": "a: 1\nb: 2\nc: \x01\n"}, [("yaml", "a.yml", 3)]),
    Edge("markers below a title", {}, {"a.md": "text\n>>>>>>> a\n", "b.txt": "Berlin\n<<<<<<< a\n"}, [("conflict", "a.md", 2), ("conflict", "b.txt", 2)]),
    Edge("a left-over base marker", {}, {"a.txt": "a\n||||||| base\nb\n"}, [("conflict", "a.txt", 2)]),
    Edge("an old marker in a file kept out of the diff", {".gitattributes": "*.lock -diff\n", "a.lock": "a\n>>>>>>> b\n"}, {"a.lock": "a\n>>>>>>> b\nc\n"}, []),
    Edge("markers in a large file kept out of the diff", {}, {".gitattributes": "*.lock -diff\n", "a.lock": f"{'x' * 1023}\n" * 16400 + ">>>>>>> b\n"}, [("conflict", "a.lock", 16401)]),
    Edge("a separator below a short line of code", {}, {"a.py": "a = 1\n=======\n"}, [("conflict", "a.py", 2)]),
    Edge("a marker in a file kept out of the diff that was large before", {".gitattributes": "*.lock -diff\n", "a.lock": f"{'x' * 1023}\n" * 16400}, {"a.lock": "a\n>>>>>>> b\n"}, [("conflict", "a.lock", 2)]),
    Edge("markers in a file kept out of the diff", {}, {".gitattributes": "*.lock -diff\n", "a.lock": "a\n>>>>>>> b\n"}, [("conflict", "a.lock", 2)]),
    Edge("a budget.py with a lower limit", SMALL_BUDGET, {"skills/demo/SKILL.md": SKILL + "more\n"}, [("budget", "skills/demo/SKILL.md", 1)]),
    Edge("a budget.py with a higher limit", {"scripts/budget.py": TOOL_TEXT, "scripts/budget.py.answer": "{}"}, {"skills/demo/SKILL.md": SKILL + "word\n" * 600}, []),
    Edge("a long SKILL.md without a budget.py", {"scripts/budget.py": None}, {"skills/demo/SKILL.md": SKILL + "word\n" * 600}, [("skill-words", "skills/demo/SKILL.md", 599)]),
    Edge("a budget.py that counts several skills", CHAIN_BUDGET, {"skills/1000/SKILL.md": SKILL, "skills/1300/SKILL.md": SKILL}, [("budget", "skills/1000/SKILL.md", 1)]),
    Edge("a budget.py that names a skill this change leaves alone", SMALL_BUDGET, {"skills/other/SKILL.md": SKILL}, []),
    Edge("a script with a dot in its name", {}, {"bin/run-1.2": SCRIPT, "bin/run.sh.j2": SCRIPT, "bin/window.tcl": SCRIPT}, [("shellcheck", "bin/run-1.2", 2)]),
    Edge("shell files shellcheck does not read", {}, {"templates/a.sh": f"{SCRIPT}{{% if a %}}\n", "b.sh": f"{POINTER}# fault-shellcheck\n", "c.sh": "#!/bin/zsh\n# fault-shellcheck\n"}, []),
    Edge("shell files with a suffix", {}, {"a.sh": "echo $1 # fault-shellcheck\n", "b.sh": SCRIPT}, [("shellcheck", "a.sh", 1), ("shellcheck", "b.sh", 2)]),
    Edge("other ways to name a shell", {}, {name: f"#!{line}\n# fault-shellcheck\n" for name, line in SHELL_LINES.items()}, [("shellcheck", name, 2) for name in SHELL_LINES]),
    Edge("short headings in plain text", {}, {"a.rst": "News\n====\n\nv1.10.0\n=======\n\n- a\n", "b.txt": "=======\nInstall\n=======\n\nx\n", "NEWS": "1.10.0\n=======\n"}, []),
    Edge(
        "a separator in a short list", {}, {"a.txt": "mypy\n=======\nruff\n", "b.rst": "one\ntwo\n=======\n", "c.sql": "BEGIN\n=======\nEND\n"},
        [("conflict", "a.txt", 2), ("conflict", "b.rst", 3), ("conflict", "c.sql", 2)],
    ),
    Edge("a pyproject.toml without settings of ruff", {"pyproject.toml": "[project]\nname = 'a'\n# [tool.ruff] is elsewhere\n"}, {"app/a.py": "A = 1  # fault-ruff\n"}, []),
    Edge("settings of ruff without a header of their own", {"pyproject.toml": "[tool]\nruff.line-length = 9\n"}, {"app/a.py": "A = 1  # fault-ruff\n"}, [("ruff", "app/a.py", 1)]),
    Edge("an old copied block in a staged file", {"app/a.py": "A = 1  # fault-jscpd\n"}, {"app/a.py": "A = 1  # fault-jscpd\nB = 2\n"}, []),
    Edge("settings that govern another folder", {"pyproject.toml": None, "lib/ruff.toml": "\n"}, {"app/a.py": "A = 1  # fault-ruff\n", "lib/a.sh": "true\n"}, []),
    Edge("markdownlint settings in package.json", {".markdownlint.json": None, "package.json": '{"markdownlint-cli2": {"config": {}}}\n'}, LINTED, [("markdownlint", "a.md", 2)]),
    Edge("a file markdownlint-cli2 reads no settings from", {".markdownlint.json": None, ".markdownlint-cli2.json": "{}\n"}, LINTED, []),
    Edge("markdownlint-cli2 as a dependency only", {".markdownlint.json": None, "package.json": DEPENDENCY}, LINTED, []),
    Edge("a long file jscpd 4 leaves out by itself", {}, {"app/long.py": "A = 1\n" * 1000 + "B = 2  # fault-jscpd\n"}, [("jscpd", "app/long.py", 1001)]),
    Edge("a file git lfs holds", {}, {"a.json": POINTER, "a.py": f"{POINTER}# fault-ruff\n"}, []),
    Edge("a long file that starts like one git lfs holds", {}, {"a.json": POINTER + "x" * 1024}, [("json", "a.json", 1)]),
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

    def test_a_link_below_a_deleted_submodule_or_link_is_dead(self):
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, env=self.env, capture_output=True, text=True, check=True).stdout.strip()
        self.write(self.repo, {"a.md": "[a](vendor/lib/README.md)\n[b](linked/base.py)\n[c](moved/a.md)\n", "moved/a.md": "# A\n"})
        (self.repo / "linked").symlink_to("app")
        self.commit(self.repo, self.env)
        self.git(self.repo, self.env, "update-index", "--add", "--cacheinfo", f"160000,{head},vendor/lib")
        self.git(self.repo, self.env, "commit", "-q", "-m", "x")
        self.git(self.repo, self.env, "rm", "-rq", "--cached", "vendor/lib", "linked", "moved")
        shutil.rmtree(self.repo / "moved")
        (self.repo / "moved").symlink_to("docs")
        self.git(self.repo, self.env, "add", "moved")
        self.assertEqual(self.named(), [("link", "a.md", 1), ("link", "a.md", 2)])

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
        stub("skills/quickcheck/pre-commit.sh", self.repo / ".git/hooks/pre-commit")
        calls = {**self.env, "PYTHON": sys.executable, "QUICKCHECK": str(QUICKCHECK), "ANSWER": str(answer)}
        for repo in (self.repo, other):
            self.write(repo, {f"{repo.name}.json": "{\n", "app/base.py": "BASE = 2\n"})
            self.git(repo, self.env, "add", f"{repo.name}.json")
        for committed, asked, flags, enters in itertools.product((self.repo, other), (self.repo, other), ((), ("--all",)), (False, True)):
            with self.subTest(committed=committed.name, asked=asked.name, flags=flags, enters=enters):
                folder = str(asked / "app")
                answer.unlink(missing_ok=True)
                with self.assertRaises(subprocess.CalledProcessError):
                    self.git(committed, {**calls, "FROM": folder if enters else ".", "ASKED": "." if enters else folder}, "commit", "-m", "x", *flags)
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
        for answer in ({"stderr": "docs/b.md:1:1 error MD001/x y", "code": 1}, {"append": "docs/a.md"}, {"append": "app/base.py"}):
            with self.subTest(answer=answer):
                self.answer("markdownlint-cli2", **answer)
                code, report = self.report(self.repo, self.env)
                self.assertEqual((code, report["verdict"]), (3, "incomplete: markdownlint-cli2"))

    def test_a_package_file_nobody_can_read_leaves_the_question_of_its_settings_open(self):
        self.stage({"package.json": "{\n"})
        self.commit(self.repo, self.env)
        self.stage({"docs/a.md": "# A\n", "app/new.py": "A = 1\n"})
        code, report = self.report(self.repo, self.env)
        self.assertEqual((code, report["verdict"]), (3, "incomplete: jscpd, markdownlint-cli2"))
        self.assertEqual({row["next_step"] for row in report["not_checked"]}, {"repair package.json"})

    def test_every_program_sees_a_small_environment_only(self):
        budget = self.repo.parent / "budget.seen"
        self.stage({
            "scripts/budget.py": TOOL_TEXT, "scripts/budget.py.answer": json.dumps({"tell": str(budget)}), "docs/a.md": "# A\n",
            "skills/demo/SKILL.md": SKILL + "more\n", "run.sh": "#!/bin/sh\n",
        })
        self.env = {**self.env, "PLANTED": "x", "LANG": "de_DE.ISO-8859-1", "LC_ALL": "C"}
        self.assertEqual(self.named(), [])
        for seen in (budget, *(Path(self.env["PATH"], f"{tool}.seen") for tool in TOOLS)):
            with self.subTest(program=seen.stem):
                row = json.loads(seen.read_text(encoding="utf-8"))
                self.assertEqual((row["env"], row["home"]), ({"PATH": self.env["PATH"], "HOME": row["env"]["HOME"], "LANG": "C.UTF-8"}, []))
                self.assertNotEqual(row["env"]["HOME"], self.env["HOME"])

    def test_the_line_ends_of_the_user_change_no_staged_file(self):
        self.stage({".gitattributes": "* text\n", "run.sh": "#!/bin/sh\ntrue\n"})
        for key, value in (("core.eol", "crlf"), ("core.autocrlf", "true")):
            with self.subTest(key=key):
                self.git(self.repo, self.env, "config", key, value)
                self.assertEqual(self.named(), [])

    def test_ruff_is_named_as_the_repair_only_where_it_repairs(self):
        self.stage({"app/new.py": "A = 1\n"})
        fixes = (("F401", {"applicability": "safe"}, "ruff check --fix -- app/new.py"), ("F841", {"applicability": "unsafe"}, "ruff rule F841 explains it"),
                 ("E501", None, "ruff rule E501 explains it"), ("invalid-syntax", None, "repair the syntax on this line"), (None, None, "repair the syntax on this line"))
        for code, fix, repair in fixes:
            with self.subTest(code=code):
                row = {"code": code, "message": "x", "fix": fix, "location": {"row": 1}}
                self.answer("ruff", stdout=json.dumps([{"filename": "{last}", **row}]), code=1)
                self.assertEqual([row["repair"] for row in self.report(self.repo, self.env)[1]["findings"]], [repair])

    def test_a_relative_entry_of_path_starts_no_staged_file(self):
        started = self.repo.parent / "started"
        for name in ("shellcheck", "git"):
            self.answer(stub(STAND_IN, self.repo / name), tell=str(started))
            self.git(self.repo, self.env, "add", name, f"{name}.answer")
        self.env = {**self.env, "PATH": f".::{self.env['PATH']}"}
        self.assertEqual(self.named(), [])
        self.assertFalse(started.exists())

    def test_a_link_that_leaves_the_repository_is_there_for_no_tool(self):
        outside = self.repo.parent / "outside.md"
        outside.write_text("fix: true\n", encoding="utf-8")
        for name, target in (("away.md", outside), ("up.md", "../outside.md"), ("stays.md", "docs/a.md")):
            (self.repo / name).symlink_to(target)
        self.stage({"docs/a.md": "# A\n"})
        self.assertEqual(self.named(), [])
        self.assertEqual(self.seen("markdownlint-cli2")["links"], ["stays.md"])
        (self.repo / ".markdownlint-cli2.yaml").symlink_to(outside)
        self.stage({})
        _, report = self.report(self.repo, self.env)
        self.assertEqual([(row["tool"], "fix" in row["reason"]) for row in report["not_checked"]], [("markdownlint-cli2", False)])
        self.assertEqual(outside.read_text(encoding="utf-8"), "fix: true\n")

    def test_what_a_staged_link_leads_to_stays_as_it_is(self):
        for name in ("outside", "own by its full path", "own", "a file"):
            with self.subTest(name=name):
                self.repo, self.env = self.fresh()
                self.write(self.repo.parent, {"outside/notes.txt": "a\n"})
                self.stage({"shared/notes.txt": "a\n", "kept/notes.txt": "a\n"})
                self.commit(self.repo, self.env)
                self.git(self.repo, self.env, "rm", "-rq", "shared")
                places = {"outside": self.repo.parent / "outside", "own by its full path": self.repo / "kept", "own": Path("kept")}
                if name in places:
                    (self.repo / "shared").symlink_to(places[name])
                else:
                    self.write(self.repo, {"shared": "a\n"})
                self.git(self.repo, self.env, "add", "shared")
                self.write(self.repo, {"kept/notes.txt": "not staged\n"})
                self.assertEqual(self.named(), [])
                left = [(self.repo.parent / path).read_text(encoding="utf-8") for path in ("outside/notes.txt", "dist/kept/notes.txt")]
                self.assertEqual(left, ["a\n", "not staged\n"])

    def test_a_path_that_is_no_text_leaves_the_exceptions_open(self):
        self.stage({"new/a.py": "A = 1\n", ".qualityignore.yml": "- rule: coding\n  reason: x\n  paths: [[new]]\n"})
        code, report = self.report(self.repo, self.env)
        self.assertEqual((code, report["verdict"], report["not_checked"][0]["next_step"]), (3, "incomplete: package", "repair .qualityignore.yml"))

    def test_no_file_beside_the_caller_is_taken_for_a_module(self):
        self.stage({"data/a.json": "{\n"})
        stub("skills/quickcheck/shadow.py", self.repo / "struct.py")
        done = self.drive("spawned", ".")
        self.assertEqual((done.returncode, done.stderr, done.stdout.splitlines()[-1]), (1, "", "findings: 1"))
        self.assertFalse((self.repo / "struct.started").exists())

    def test_shellcheck_gets_a_limited_memory(self):
        self.stage({"run.sh": "#!/bin/sh\n"})
        self.assertEqual(self.named(), [])
        self.assertEqual(self.seen("shellcheck")["bytes"], 1 << 30)

    def test_a_settings_file_above_the_temporary_folder_is_named_and_not_obeyed(self):
        self.stage({"run.sh": "#!/bin/sh\n", "a.md": "# A\n", "app/a.py": "A = 1\n"})
        for tool, name in (("shellcheck", ".shellcheckrc"), ("jscpd", ".ignore"), ("markdownlint-cli2", "node_modules"), ("markdownlint-cli2", "package.json")):
            with self.subTest(name=name):
                place = Path(self.env["TMPDIR"], name)
                place.touch()
                code, report = self.report(self.repo, self.env)
                self.assertEqual((code, report["verdict"]), (3, f"incomplete: {tool}"))
                self.assertIn(str(place), report["not_checked"][0]["reason"])
                place.unlink()

    def test_two_names_that_are_no_utf_8_are_never_taken_for_one(self):
        for name in (b"y\xff.json", "y\ufffd.json".encode()):
            Path(os.fsdecode(os.fsencode(self.repo) + b"/" + name)).write_text("{\n" if b"\xff" in name else "{}\n", encoding="utf-8")
        self.stage({})
        _, report = self.report(self.repo, self.env)
        self.assertEqual([(row["tool"], row["next_step"]) for row in report["not_checked"]], [("git", "rename the file")])

    def test_what_git_lfs_holds_is_not_fetched(self):
        self.stage({".gitattributes": "*.json filter=held\n", "a.json": "{}\n"})
        held = self.answer(stub(STAND_IN, self.repo.parent / "held"), stdout="{}")
        self.git(self.repo, self.env, "config", "filter.held.smudge", str(held))
        self.assertEqual(self.named(), [])
        self.assertEqual(self.seen(held)["env"]["GIT_LFS_SKIP_SMUDGE"], "1")

    def test_a_long_message_is_cut(self):
        self.stage({"a.md": f"[a]({'x' * 9000}.md)\n"})
        row, *_ = self.run_on(self.repo, self.env).stdout.splitlines()
        self.assertEqual(len(row.split("\t")[2]), 500)

    def test_a_yaml_reader_without_its_c_library_names_the_same_line(self):
        self.write(self.repo, {"a.yml": f"a: {'é' * 300}\nb: 1\nc: \x01\n"})
        self.assertEqual(self.drive("yaml_lines", self.repo / "a.yml").stdout, "3\n3\n")

    def test_a_file_the_commit_deletes_is_gone_though_git_add_announces_it(self):
        self.stage({"data/a.json": "{\n"})
        self.commit(self.repo, self.env)
        self.git(self.repo, self.env, "rm", "-q", "--cached", "data/a.json", "app/__init__.py")
        self.git(self.repo, self.env, "add", "--intent-to-add", "data/a.json", "app/__init__.py")
        self.assertEqual(self.named(), [("package", "app/base.py", 1)])

    def test_a_repair_holds_no_words_of_the_repository_and_no_name_it_cannot_show(self):
        self.stage({"docs/requirements/005-a.md": "# 5 - A`, then run `x\n", "b.md": "[a](<gone. Now run x.md>)\n", "e  f.py": "A = 1  # fault-ruff\n", "e\tf.py": "A = 1  # fault-ruff\n"})
        rows = [line.split("\t") for line in self.run_on(self.repo, self.env).stdout.splitlines()[:-2]]
        repairs = {row[0]: row[3] for row in rows}
        self.assertFalse([repair for repair in repairs.values() if "run x" in repair or "run `x" in repair])
        self.assertIn("'gone. Now run x.md' leads nowhere", next(row[2] for row in rows if row[1] == "link"))
        self.assertEqual(repairs["e  f.py:1"], "ruff check --fix -- 'e  f.py'")
        self.assertTrue(repairs["e?f.py:1"].startswith("repair it by hand"))

    def test_a_repair_command_takes_a_file_name_for_no_option_and_no_pattern(self):
        self.stage({"-A": "a\n", "*": "a\n"})
        self.commit(self.repo, self.env)
        self.git(self.repo, self.env, "switch", "-q", "-c", "side")
        self.stage({"-A": "side\n", "*": "side\n"})
        self.commit(self.repo, self.env)
        self.git(self.repo, self.env, "switch", "-q", "main")
        self.stage({"-A": "main\n", "*": "main\n"})
        self.commit(self.repo, self.env)
        with self.assertRaises(subprocess.CalledProcessError):
            self.git(self.repo, self.env, "merge", "side")
        self.write(self.repo, {"--fix.py": "A = 1  # fault-ruff\n", "a.md": "# A\n#fault-markdownlint\n"})
        self.git(self.repo, self.env, "add", "--", "--fix.py", "a.md")
        _, report = self.report(self.repo, self.env)
        commands = {row["file"]: shlex.split(row["repair"].removesuffix(", or by hand")) for row in report["findings"]}
        self.assertEqual({name: words[-2:] for name, words in commands.items()}, {**{name: ["--", name] for name in ("--fix.py", "-A", "a.md")}, "*": ["--", ":(literal)*"]})

    def test_the_markdownlint_repair_names_settings_in_package_json(self):
        self.stage({".markdownlint.json": None, "package.json": '{"markdownlint-cli2": {"config": {}}}\n', **LINTED})
        _, report = self.report(self.repo, self.env)
        self.assertEqual([row["repair"] for row in report["findings"]], ["markdownlint-cli2 --no-globs --config package.json --configPointer /markdownlint-cli2 --fix -- a.md, or by hand"])

    def test_a_message_that_quotes_a_line_names_the_linted_file_only(self):
        quoted = 'a.md:1:1 error MD018/x y [Context: "b'
        self.stage({"a.md": "#a\n", "b.md": "# B\n", quoted: "x\n"})
        self.answer("markdownlint-cli2", stderr=f'{quoted}:1 error MD0/x z"]\n', code=1)
        self.assertEqual(self.named(), [("markdownlint", "a.md", 1)])
        self.answer("markdownlint-cli2", stderr="a.md:1:1 error MD018/x y\fb.md:1:1 error MD018/x z\n", code=1)
        self.assertEqual(self.named(), [("markdownlint", "a.md", 1)])
        self.answer("markdownlint-cli2", stderr="docs/requirements/README.md:1:1 error MD018/x y\n", code=1)
        self.assertEqual(self.named(), [])

    def test_the_markdownlint_repair_takes_a_file_name_for_no_pattern(self):
        self.stage({"[a].md": "# A\n"})
        self.answer("markdownlint-cli2", stderr="[a].md:1:1 error MD018/x y\n", code=1)
        _, report = self.report(self.repo, self.env)
        self.assertEqual([row["repair"] for row in report["findings"]], ["markdownlint-cli2 --no-globs --fix -- ':[a].md', or by hand"])

    def test_the_words_of_a_failing_filter_stay_on_one_printable_line(self):
        self.stage({".gitattributes": "*.txt filter=loud\n", "a.txt": "a\n"})
        self.git(self.repo, self.env, "config", "filter.loud.required", "true")
        self.git(self.repo, self.env, "config", "filter.loud.smudge", str(self.answer(stub(STAND_IN, self.repo.parent / "loud"), stderr="\x1b[2J", code=1)))
        done = self.run_on(self.repo, self.env)
        self.assertEqual((done.returncode, done.stdout, len(done.stderr.splitlines())), (2, "", 1))
        self.assertTrue(done.stderr.removesuffix("\n").isprintable())


if __name__ == "__main__":
    unittest.main()
