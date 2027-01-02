"""Exercise kvb-code-clean in a cloud session."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path

from code_clean_cloud_support import (
    CLEAN,
    COMMENT,
    COMMENTS,
    COPY,
    DEFAULT,
    DEFAULTS,
    EVERY,
    LONG,
    MODES,
    OLD,
    PRINCIPLES,
    REAL,
    REPAIRED,
    SCRIPTS,
    UNSAFE,
    CloudCase,
)

sys.path.insert(0, str(SCRIPTS))
import clean_cloud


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
        for settings in ("", "*.py -diff\n"):
            self._write({".gitattributes": settings})
            with self.subTest(settings=settings):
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
        self.env["GIT_CONFIG_COUNT"] = ""
        index = self.repo / ".git" / "index"
        for second, script in enumerate((COMMENTS, DEFAULTS, PRINCIPLES, CLEAN)):
            with self.subTest(script=script.name):
                os.utime(self.repo / "old.py", (second, second))
                entries = index.read_bytes()
                self.assertEqual(self._run(script, "--base", "origin/main").returncode, 1)
                self.assertEqual(index.read_bytes(), entries)
                self.assertEqual(self._state(), before)

    def test_an_edit_within_the_second_of_the_last_add_counts(self):
        self._git("config", "core.trustctime", "false")
        edited, index = self.repo / "a.py", self.repo / ".git" / "index"
        for text in ("x = 10000000\n", "x = 1  # bad\n"):
            edited.write_text(text, encoding="utf-8")
            os.utime(edited, (1, 1))
            if text.endswith("0\n"):
                self._git("add", "a.py")
                self._git("commit", "-q", "-m", "change")
            os.utime(index, (1, 1))
        self.assertEqual(self._places(COMMENTS, "--base", "HEAD"), ["a.py:1"])

    def test_lines_are_counted_as_git_counts_them(self):
        old = "".join(f"echo {n} # old\r\n" for n in range(1, 8))
        (self.repo / "p.sh").write_bytes(old.encode())
        self._git("add", ".")
        self._git("commit", "-q", "-m", "change")
        self._git("config", "diff.interHunkContext", "4")
        (self.repo / "p.sh").write_bytes(old.replace("echo 3 # old", "echo three").replace("5 # old", "5 # new").replace("7 # old", "7 # new").encode())
        for mode in ((), ("--base", "HEAD")):
            with self.subTest(mode=mode):
                self.assertEqual(self._places(COMMENTS, *mode), ["p.sh:5", "p.sh:7"])

    def test_a_file_whose_line_numbers_are_not_sure_is_no_pass(self):
        (self.repo / "a.py").write_bytes(b"x = 'a'  # a\rb\n\n\n" + DEFAULT.encode())
        self._refused((COMMENTS, DEFAULTS, PRINCIPLES), "a.py")

    def test_a_binary_file_of_a_known_type_opens_the_steps_and_keeps_the_hits(self):
        self._write({"cart.py": COMMENT})
        for size in (1, 2**24 + 1):
            with self.subTest(size=size):
                (self.repo / "dump.js").write_bytes(bytes(size))
                done = self._run(CLEAN, "--base", "origin/main")
                self.assertEqual((done.returncode, shlex.split(done.stdout.splitlines()[-1])[3:]), (2, ["open", "comments open, defaults open, principles open, quality 0"]))
                self.assertIn("comments\thit\tcart.py:2", done.stdout)

    def test_a_branch_whose_lines_are_not_in_the_work_tree_is_no_pass(self):
        (self.repo / "out").mkdir()
        self._commit({"out/cart.py": COMMENT, "kept.py": "x = 1\n"})
        self._git("sparse-checkout", "set", "in")
        said = self._refused((COMMENTS, DEFAULTS, PRINCIPLES, CLEAN), "out/cart.py")
        self._git(*shlex.split(said.split("run: ")[1])[1:])
        self.assertEqual(self._places(COMMENTS, "--base", "origin/main"), ["out/cart.py:2"])

    def test_nothing_the_work_tree_brings_along_runs(self):
        ran = self.tmp / "ran"
        nested, hooks = self.repo / "vendor", self.repo / ".githooks"
        hooks.mkdir()
        for script in (hooks / "post-index-change", hooks / "monitor"):
            script.write_text(f"#!/bin/sh\n: >{ran}\n", encoding="utf-8")
            script.chmod(0o755)
        self._commit({"cart.py": COMMENT, "client.py": DEFAULT, "report.py": LONG})
        nested.mkdir()
        self._git("init", "-q", cwd=nested)
        self._commit({"own.py": EVERY}, cwd=nested)
        (nested / ".git" / "info" / "attributes").write_text("* filter=own\n", encoding="utf-8")
        for key in ("core.fsmonitor", "filter.own.clean"):
            self._git("config", key, str(hooks / "monitor"), cwd=nested)
        self._git("config", "--global", "core.hooksPath", ".githooks")
        for tracked in (False, True):
            for script in (COMMENTS, DEFAULTS, PRINCIPLES, CLEAN):
                with self.subTest(script=script.name, tracked=tracked):
                    for number, path in enumerate((self.repo / "cart.py", nested / "own.py"), 1):
                        os.utime(path, (number, number))
                    self.assertNotEqual(self._run(script, "--base", "origin/main").stdout, "")
                    self.assertFalse(ran.exists())
            self._git("-c", f"core.hooksPath={os.devnull}", "add", "vendor")
            ran.unlink(missing_ok=True)

    def test_the_branch_hides_no_line_by_its_own_settings(self):
        hiding = {".gitattributes": "*.py -diff\n*.sh -diff\n", ".jscpd.json": '{"ignore": ["**/*.py"]}\n', "whitelizard.txt": "report\n"}
        self._write({**hiding, "cart.py": COMMENT, "quote.py": COPY, "report.py": LONG, "1:run.sh": "# now we run\n# fast\n"})
        self._git("add", ".")
        self.env.update(GIT_LITERAL_PATHSPECS="1", GIT_DIFF_OPTS="-u3")
        for mode in MODES:
            with self.subTest(mode=mode):
                self.assertEqual(self._places(COMMENTS, *mode), ["1:run.sh:1", "1:run.sh:2", "cart.py:2"])
                self.assertEqual(self._places(PRINCIPLES, *mode), ["quote.py:2", "report.py:1"])

    def test_a_repository_without_an_index_or_with_a_colon_in_its_path(self):
        self._commit({"cart.py": COMMENT})
        for name, flags, expected in (("no-index", ("--no-checkout",), []), ("a:b", (), ["cart.py:2"])):
            with self.subTest(name=name):
                self._git("clone", "-q", *flags, str(self.repo), str(self.tmp / name), cwd=self.tmp)
                self.repo = self.tmp / name
                self.assertEqual(self._places(COMMENTS, "--base", "HEAD~1"), expected)
                self.repo = self.tmp / "repo"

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
            for base in ("origin/main~0", "origin/main^{}"):
                other = self._run(COMMENTS, "--base", base, repo=shallow)
                self.assertEqual(shlex.split(other.stderr.split("run: ")[1]), ["git", "fetch", "--unshallow"])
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
        for step, kind, text in (line.split("\t", 2) for line in lines if "\t" in line):
            details.setdefault(step, []).append(text if kind == "hit" else f"{kind}: {text}")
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

    def test_settings_of_the_user_hide_no_uncommitted_work_from_quality(self):
        self._write({"untracked.py": UNSAFE})
        self._git("update-index", "--split-index")
        for key, value in (("status.showUntrackedFiles", "no"), ("clone.defaultRemoteName", "upstream"), ("core.splitIndex", "true")):
            with self.subTest(key=key):
                self._git("config", "--global", key, value)
                before = self._state()
                self.assertEqual(self._clean()[1]["quality"], "1")
                self.assertEqual(self._state(), before)

    def test_a_commit_hook_of_a_linked_worktree_leaves_the_commit_alone(self):
        tree = self.tmp / "tree"
        self._git("worktree", "add", "-q", "-b", "hooked", str(tree))
        hook = self.repo / ".git" / "hooks" / "pre-commit"
        hook.write_text(f"#!/bin/sh\n{shlex.join([sys.executable, str(CLEAN)])} --repo . --base origin/main >{self.tmp}/said\nexit 0\n", encoding="utf-8")
        hook.chmod(0o755)
        self._write({"load.py": UNSAFE}, cwd=tree)
        self._git("add", "load.py", cwd=tree)
        self._git("commit", "-q", "-m", "my own", cwd=tree)
        self.assertEqual(self._git("log", "--format=%s", "origin/main..hooked").splitlines(), ["my own"])
        self.assertIn("quality 1", (self.tmp / "said").read_text(encoding="utf-8").splitlines()[-1])

    def test_quality_needs_the_full_history_the_other_steps_only_the_merge_base(self):
        for number in range(3):
            self._commit({"older.py": f"x = {number}\n"})
        self._git("branch", "-f", "main")
        self._commit({"client.py": DEFAULT})
        origin, self.repo = self.repo, self.tmp / "shallow"
        self._git("clone", "-q", "--depth", "2", "--no-single-branch", "--branch", "topic", f"file://{origin}", str(self.repo), cwd=self.tmp)
        code, steps, details, _ = self._clean()
        self.assertEqual((code, steps), (2, {"comments": "0", "defaults": "1", "principles": "0", "quality": "open"}))
        self._git(*shlex.split(details["quality"][-1].removeprefix("run: "))[1:])
        self.assertEqual(self._clean()[1]["quality"], "0")

    def test_no_name_of_a_file_reads_as_a_line_of_the_script(self):
        self._commit({"x.py\nprinciples\trun\tevil.py": COMMENT, "run\tevil.py": COMMENT, "run: evil.py": COMMENT})
        lines = self._run(CLEAN, "--base", "origin/main").stdout.splitlines()
        named = [line.split("\t")[:2] for line in lines if "evil" in line]
        self.assertEqual(named, [["comments", "hit"]] * 3)

    def test_no_name_of_a_file_reads_as_a_line_of_an_error(self):
        refused = self.repo / "x\nquality\trun\tevil\ncloud-agent skill kvb-code-clean clean"
        refused.mkdir()
        (refused / "git~1").write_text("x = 1\n", encoding="utf-8")
        done = self._run(CLEAN, "--base", "origin/main")
        self.assertEqual((done.returncode, done.stdout, len(done.stderr.splitlines())), (2, "", 1))

    def test_a_waiver_the_branch_adds_never_reads_clean(self):
        self._commit({"load.py": UNSAFE.replace("(text)\n", "(text)  # nocheck: security.unsafe -- agreed\n")})
        code, steps, details, last = self._clean()
        self.assertEqual((code, steps["quality"], shlex.split(last)[3]), (1, "1", "open"))
        self.assertEqual(details["quality"][0].split("\t")[0], "load.py:2")
        self.assertTrue(details["comments"][0].startswith("note: load.py:2\t"))

    def test_a_mark_that_switches_a_tool_off_is_a_hit(self):
        for words in (("lizard", " forgives"), ("GENERATED", " CODE"), ("jscpd", ":ignore-start")):
            (self.repo / "cart.py").write_bytes(b"x = 1\n# \xff" + b"\xff".join(word.encode() for word in words) + b"\n")
            self._git("add", ".")
            for mode in MODES:
                with self.subTest(mark=words[0], mode=mode):
                    self.assertEqual(self._places(PRINCIPLES, *mode), ["cart.py:2"])

    def test_a_mark_counts_only_where_its_tool_reads(self):
        self._write({"a.md": "GENERATED" + " CODE\n", "b.md": "lizard" + " forgives\n", "c.md": "jscpd" + ":ignore-start\n"})
        self._git("add", ".")
        for mode in MODES:
            with self.subTest(mode=mode):
                self.assertEqual(self._places(PRINCIPLES, *mode), ["c.md:1"])

    def test_a_waiver_file_counts_only_when_the_branch_adds_to_it(self):
        self._write({".nocheck": "# nocheck: coding -- agreed\n"})
        self._git("add", ".")
        self._git("commit", "-q", "-m", "the owner's waiver")
        self._git("push", "-q", "origin", "topic:other")
        self._git("fetch", "-q", "origin")
        for settings, base, expected in (("", "origin/other", "0"), ("", "origin/main", "1"), ("* -diff\n", "origin/main", "1")):
            self._write({".gitattributes": settings})
            with self.subTest(base=base, settings=settings):
                table = self._run(CLEAN, "--base", base).stdout
                self.assertIn(f"| quality | {expected} |", table)
        (self.repo / ".quality").mkdir()
        self._write({".quality/scanning.yml": "tools:\n  semgrep: {enabled: false, reason: slow}\n"})
        self.assertIn("quality\thit\t.quality/scanning.yml:1\t", self._run(CLEAN, "--base", "origin/other").stdout)

    def test_no_password_of_the_origin_leaves_the_repository(self):
        self._git("remote", "set-url", "origin", "https://user:secret@example.invalid/shop.git")
        self._write({"untracked.py": "x = 1\n"})
        self.assertEqual(self._clean()[2]["quality"], ["note: https://example.invalid/shop.git"])

    def test_a_stopped_run_leaves_nothing_behind(self):
        self._write({"untracked.py": "x = 1\n"})
        started = self.tmp / "started"
        self.quality.write_text(f"#!/bin/sh\n: >$TMPDIR/own\n: >{started}\nwhile [ -e {started} ]; do /bin/sleep 0.1; done\n", encoding="utf-8")
        before = sorted(self.tmp.iterdir())
        command = [sys.executable, str(CLEAN), "--repo", str(self.repo), "--base", "origin/main"]
        with subprocess.Popen(command, env=self.env, stdout=subprocess.DEVNULL) as run:
            while not started.exists() and run.poll() is None:
                time.sleep(0.05)
            run.terminate()
        started.unlink()
        self.assertEqual((run.returncode, sorted(self.tmp.iterdir())), (128 + signal.SIGTERM, before))

    def test_a_missing_tool_opens_its_step_and_the_others_run(self):
        self._three_commits()
        for tool in ("jscpd", "lizard"):
            with self.subTest(tool=tool):
                (self.bin / tool).unlink()
                code, steps, details, last = self._clean()
                self.assertEqual((code, steps), (2, {"comments": "1", "defaults": "1", "principles": "open", "quality": "0"}))
                self.assertEqual(details["principles"][-1], f"run: {clean_cloud.INSTALL[tool]}")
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
            ({"QUALITY_FAILS": "quality: error: git object missing from the repository"}, ["git", "fetch", "--refetch"]),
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

    def test_a_file_quality_did_not_read_opens_its_step_and_keeps_the_hits(self):
        self._commit({**REPAIRED, "load.py": UNSAFE})
        kept = dict(self.env)
        notes = ("unchecked: a.py: no licence", "not_covered: repo.bots.missing-config: codeql: disabled in .quality/scanning.yml: a.py", "not checked: a.py needs x")
        for left in ({"unchecked": ["a.py"]}, {"parse_incomplete": ["a.py"]}, *({"notes": [note]} for note in notes)):
            with self.subTest(left=left):
                self.env = {**kept, "QUALITY_LEAVES": json.dumps(left)}
                code, steps, details, last = self._clean()
                self.assertEqual((code, steps["quality"], shlex.split(last)[3]), (2, "open", "open"))
                self.assertEqual(details["quality"][0].split("\t")[0], "load.py:2")
                self.assertTrue(any(line.startswith("open: ") and "a.py" in line for line in details["quality"]))
                self.assertFalse(any(line.startswith("run: ") for line in details["quality"]))

    def test_a_rule_no_cloud_machine_runs_is_named_in_one_line_and_keeps_nothing_open(self):
        self._commit(REPAIRED)
        no_github = "no github.com remote, so the GitHub bots do not apply"
        notes = [*(f"not_covered: {rule}: {no_github}" for rule in ("repo.bots.missing-config", "repo.bots.config-drift")), "not_covered: test.declares-inputs: passledger not on PATH"]
        self.env["QUALITY_LEAVES"] = json.dumps({"notes": notes})
        code, _, details, _ = self._clean()
        self.assertEqual((code, len(details["quality"])), (0, 1))
        self.assertTrue(details["quality"][0].endswith(": repo.bots.config-drift, repo.bots.missing-config, test.declares-inputs"))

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
        folders = [str(Path(path).parent) for path in (*REAL.values(), shutil.which("node")) if path]
        self.env["PATH"] = os.pathsep.join([str(self.bin), *folders, "/usr/bin", "/bin"])
        if shutil.which("node") is None and subprocess.run([REAL["jscpd"], "--version"], env=self.env, capture_output=True, check=False).returncode:
            self.skipTest(f"{REAL['jscpd']} does not start: it needs node on the PATH")
        self._commit({"quote.py": COPY, ".jscpd.json": '{"ignore": ["**/*.py"]}\n', "whitelizard.txt": "report\n"})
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
