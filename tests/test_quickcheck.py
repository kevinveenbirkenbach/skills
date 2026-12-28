from __future__ import annotations

import fcntl
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import unittest
from dataclasses import dataclass
from pathlib import Path

from _quickcheck_support import (
    BASE,
    PINNED,
    QUICKCHECK,
    README,
    REAL,
    SKILL,
    STAND_IN,
    TOOLS,
    Repositories,
)
from stubs import stub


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
    one("budget", "skills/long/SKILL.md", 1, SKILL, SKILL + "word\n" * 600),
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
        *rows, end, verdict = done.stdout.splitlines()
        self.assertTrue(end.endswith("; repair them, git add the files and run it again"))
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
        self.assertTrue(all("install" in row["next_step"] for row in report["not_checked"]))

    def test_findings_win_over_a_missing_tool_that_stays_named(self):
        self.stage({"data/a.json": "{", "app/new.py": "A = 1\n"})
        Path(self.env["PATH"], "ruff").unlink()
        code, report = self.report(self.repo, self.env)
        self.assertEqual((code, report["verdict"], [row["tool"] for row in report["not_checked"]]), (1, "findings: 1", ["ruff"]))

    def test_a_tool_that_fails_or_answers_nonsense_is_not_clean(self):
        self.stage({"app/new.py": "A = 1\n", "run.sh": "#!/bin/sh\n", "new.md": "# New\n"})
        nothing = {"findings": [], "unchecked": [], "parse_incomplete": [], "notes": []}
        quality = self.repo.parent / "home" / ".nix-profile" / "bin" / "quality"
        for place, answer in (
            ("ruff", {"code": 2}), ("ruff", {"stdout": "no json"}), ("ruff", {"stdout": "[]", "code": 1}),
            ("shellcheck", {"stdout": '{"comments": []}', "code": 1}), ("markdownlint-cli2", {"code": 1}), ("jscpd", {"code": 0}),
            (quality, {"stdout": json.dumps(nothing), "code": 1}),
        ):
            tool = Path(place).name
            with self.subTest(tool=tool, answer=answer):
                beside = self.answer(place, **answer)
                code, report = self.report(self.repo, self.env)
                self.assertEqual((code, report["verdict"]), (3, f"incomplete: {tool}"))
                self.assertEqual(report["not_checked"][0]["next_step"], f"run {tool} on the staged files by hand to see why")
                Path(f"{beside}.answer").unlink()

    def test_a_file_quality_left_unread_is_not_clean(self):
        self.stage({"app/new.py": "A = 1\n"})
        quality = self.repo.parent / "home" / ".nix-profile" / "bin" / "quality"
        (self.repo / "a.png").write_bytes(b"\x89PNG" * 3000 + b"\0")
        (self.repo / "linked").symlink_to("app")
        self.git(self.repo, self.env, "add", "a.png", "linked")
        fault = {"rule": "a.b", "severity": "low", "summary": "x", "path": "app/new.py", "line": 1}
        for left, found, verdict in (
            ({"unchecked": ["a.txt:1: no licence"], "parse_incomplete": [], "notes": ["vulnerability database: today"]}, [], (3, "incomplete: quality", ["left out a.txt:1: no licence"])),
            ({"unchecked": ["a.png"], "parse_incomplete": ["app/new.py"], "notes": []}, [fault], (1, "findings: 1", ["left out app/new.py"])),
            ({"unchecked": ["a.png", "linked"], "parse_incomplete": [], "notes": ["not_covered: x.y: passledger not on PATH"]}, [], (0, "clean", [])),
            ({"unchecked": ["b.py"], "parse_incomplete": [], "notes": ["not_covered: x.y: no z"]}, [], (3, "incomplete: quality", ["left out b.py, not_covered: x.y: no z"])),
        ):
            with self.subTest(left=left):
                self.answer(quality, stdout=json.dumps({"findings": found, **left}), code=len(found))
                code, report = self.report(self.repo, self.env)
                self.assertEqual(list(Path(self.env["TMPDIR"]).iterdir()), [])
                self.assertEqual((code, report["verdict"], [row["reason"] for row in report["not_checked"]]), verdict)

    def test_a_tool_the_repository_has_no_files_or_settings_for_is_left_out_silently(self):
        for tool in TOOLS:
            Path(self.env["PATH"], tool).unlink()
        self.git(self.repo, self.env, "rm", "-q", "--cached", ".markdownlint.json")
        self.write(self.repo, {".markdownlint.json": None})
        self.commit(self.repo, self.env)
        self.stage({"notes.md": "# Notes\n", "data/a.json": "{}\n"})
        self.assertEqual(self.named(), [])


class TestLimits(Repositories):
    def assert_freed(self, path: Path) -> None:
        asked = time.monotonic()
        with path.open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
        self.assertLess(time.monotonic() - asked, 10)

    def wait_for(self, path: Path) -> None:
        end = time.monotonic() + 30
        while not path.exists() and time.monotonic() < end:
            time.sleep(0.05)

    def test_a_late_check_is_killed_with_its_children_a_crash_is_unchecked_and_four_run_at_most(self):
        folder = self.repo.parent
        own = self.answer(stub(STAND_IN, folder / "own"), hold=True)
        self.answer(stub(STAND_IN, folder / "hangs"), hold=True)
        self.answer(stub(STAND_IN, folder / "leads"), lead=str(own))
        done = self.drive("limits", folder)
        self.assertEqual(done.stdout.splitlines(), ["[] [('crashes', 'install crashes'), ('hangs', 'install hangs'), ('leads', 'install leads')]", "[] [('hangs', 'install hangs'), ('m0', 'install m0')]"])
        self.assertIn("RuntimeError: planted", done.stderr)
        for name in ("hangs", "own"):
            self.assertTrue((folder / f"{name}.held").exists())
            self.assert_freed(folder / f"{name}.lock")
        spans = [tuple(map(float, row.split())) for row in (folder / "spans").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(spans), 8)
        self.assertLessEqual(max(sum(begin <= at < end for begin, end in spans) for at, _ in spans), 4)

    def test_a_git_that_fails_inside_a_check_ends_with_its_own_code(self):
        done = self.drive("refused", self.repo)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (2, "", "quickcheck: git ls-files failed; fix that, then run it again\n"))

    def test_a_slow_filter_ends_with_the_time_and_is_not_clean(self):
        self.stage({".gitattributes": "*.txt filter=slow\n", "a.txt": "a\n"})
        self.git(self.repo, self.env, "config", "filter.slow.smudge", str(self.answer(stub(STAND_IN, self.repo.parent / "slow"), hold=False)))
        self.assertEqual(self.drive("index", self.repo, self.env["TMPDIR"]).stdout, "git\n")

    def test_the_verdict_stands_within_a_minute_and_before_the_folder_is_deleted(self):
        self.stage({"app/new.py": "A = 1\n"})
        self.answer("ruff", hold=False)
        done = self.drive("slow", self.repo)
        first, *_, verdict, last = done.stdout.splitlines()
        self.assertEqual((done.returncode, first, verdict, last), (3, "True True", "incomplete: ruff", "deleted"))

    def test_a_second_signal_does_not_save_a_tool_that_ignores_the_first(self):
        self.stage({"app/new.py": "A = 1\n"})
        ruff = self.answer("ruff", hold=True)
        process = subprocess.Popen([sys.executable, str(QUICKCHECK), "--repo", str(self.repo)], env=self.env, stdout=subprocess.DEVNULL)
        self.wait_for(Path(f"{ruff}.held"))
        process.terminate()
        time.sleep(0.4)
        process.terminate()
        self.assertEqual(process.wait(timeout=10), 128 + signal.SIGTERM)
        self.assert_freed(Path(f"{ruff}.lock"))

    def test_a_closed_terminal_leaves_no_process_and_no_folder(self):
        self.stage({"app/new.py": "A = 1\n"})
        ruff = self.answer("ruff", hold=False)
        process = subprocess.Popen([sys.executable, str(QUICKCHECK), "--repo", str(self.repo)], env=self.env, stdout=subprocess.DEVNULL)
        self.wait_for(Path(f"{ruff}.held"))
        process.send_signal(signal.SIGHUP)
        self.assertEqual(process.wait(timeout=10), 128 + signal.SIGHUP)
        self.assertEqual(list(Path(self.env["TMPDIR"]).iterdir()), [])
        self.assert_freed(Path(f"{ruff}.lock"))


class TestRules(Repositories):
    def test_the_limits_are_those_of_their_owners(self):
        self.assertEqual(self.drive("owners").stdout, "True --min-tokens True\n")

    def test_a_folder_needs_a_package_file_only_for_new_modules_outside_the_exceptions(self):
        self.stage({"old/mod.py": "A = 1\n"})
        self.commit(self.repo, self.env)
        self.stage({
            "old/mod.py": "A = 2\n", "script/run.py": "#!/usr/bin/env python3\n", "top.py": "A = 1\n", "tests/test_a.py": "A = 1\n",
            "docs/conf.py": "# /// script\n# ///\nA = 1\n", "tools/a.py": "A = 1\n", "tools/deep/er/a.py": "A = 1\n", "tests/deep/test_b.py": "A = 1\n", "app/__init__.py": None,
        })
        self.assertEqual(self.named(), [("package", "app/base.py", 1), ("package", "tests/deep/test_b.py", 1)])

    def test_a_package_exception_holds_in_each_form_quality_knows(self):
        rule = "- rule: coding.implicit-namespace\n  reason: x\n"
        for name, waiver in (
            (".qualityignore.yml", f'{rule}  paths: ["fixtures"]\n{rule}  paths: ["other"]\n'),
            (".qualityignore.yml", f'{rule}  paths: ["new/", "!new/deep"]\n'),
            (".qualityignore.yml", '- rule: coding\n  reason: x\n  paths: ["/new/**"]\n'),
            (".qualityignore.yml", rule),
            (".qualityignore.yml", f"{rule}  paths:\n"),
            ("new/.nocheck", "# nocheck: coding.implicit-namespace -- x\n"),
        ):
            with self.subTest(waiver=waiver):
                self.stage({"new/fixtures/a.py": "A = 1\n", ".qualityignore.yml": None, name: waiver})
                self.assertEqual(self.named(), [])
        waived = "# nocheck: coding.implicit-namespace -- x\n"
        self.stage({"new/fixtures/a.py": "A = 1\n", ".qualityignore.yml": f'{rule}  paths: ["/fixtures"]\n', "new/.nocheck": "# nocheck: clean.comment -- x\n"})
        self.stage({".github/scripts/a.py": "A = 1\n", ".github/.nocheck": waived, "tools/.nocheck": waived, ".tools/a.py": "A = 1\n"})
        self.assertEqual(self.named(), [("package", ".tools/a.py", 1), ("package", "new/fixtures/a.py", 1)])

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


class TestRealTools(Repositories):
    def test_each_installed_tool_names_its_fault_in_the_format_the_script_reads(self):
        for tool, files, expected in REAL:
            with self.subTest(tool=tool, files=sorted(files)):
                real = shutil.which(tool, path=os.pathsep.join([str(PINNED), os.environ["PATH"]]))
                if real is None:
                    self.skipTest(f"{tool} is not installed")
                self.repo, self.env = self.fresh()
                link = Path(self.env["PATH"], tool)
                link.unlink()
                link.symlink_to(Path(real).resolve() if tool in ("ruff", "shellcheck") else real)
                self.env = {**self.env, "PATH": os.pathsep.join([self.env["PATH"], os.environ["PATH"]])}
                self.stage(files)
                self.assertEqual(self.named(), expected)


if __name__ == "__main__":
    unittest.main()
