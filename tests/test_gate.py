"""Exercise gate.py: static `make test*` listing, runs judged per target, hotfix voids, and the per-HEAD gate."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import pwd
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from typing import ClassVar
from unittest import mock

from _gate_support import REPO_ROOT, SCRIPT, STATE, VOID, GateCase, load_gate

HOTFIX = REPO_ROOT / "skills" / "kvb-git-hotfix" / "scripts" / "hotfix.py"
GREEN = {
    "Makefile": (
        "include mk/*.mk\n"
        "-include absent.mk\n"
        "include $(EXTRA_MK)\n"
        ".PHONY: test build\n"
        "VERSION := 1:2\n"
        "test: test-green\n"
        "\t@echo all green\n"
        "build:\n"
        "\t@echo build\n"
        "test-%:\n"
        "\t@echo pattern $@\n"
        "define BLOCK\n"
        "test-in-define:\n"
        "\t@echo never\n"
        "endef\n"
    ),
    "mk/green.mk": (
        "test-green:\n"
        "\t@echo green\n"
        "test-green: FOO = bar\n"
        "test-only-var: FOO = bar\n"
    ),
    "tracked.txt": "one\n",
}
RED = {
    "Makefile": (
        ".PHONY: test test-red test-quiet test-swallow test-dirty\n"
        "test:\n"
        "\t@echo fine\n"
        "test-red:\n"
        "\t@echo boom\n"
        "\t@exit 1\n"
        "test-quiet:\n"
        '\t@echo "FAILED TARGETS: test-x"\n'
        "test-swallow:\n"
        "\t-@$(MAKE) --no-print-directory test-red\n"
        "test-dirty:\n"
        "\t@echo changed >> tracked.txt\n"
    ),
    "tracked.txt": "one\n",
}
USAGE = {"Makefile": "test:\n\t@true\nbuild:\n\t@true\n"}
MARKING = {"Makefile": ".PHONY: test\ntest:\n\t@touch \"$$MARKER\"\n"}
ORACLE = {"Makefile": ".PHONY: test test-oracle\ntest:\n\t@echo all\ntest-oracle:\n\t@echo oracle\n"}
FAILED = ("--fail-regex", r"FAILED TARGETS: \S")


class TestExcluded(GateCase):
    files = ORACLE

    def call(self, gate: object, command: str, **fields: object) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, self.env, clear=True), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = getattr(gate, command)(argparse.Namespace(repo=str(self.repo), **fields))
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue(), err.getvalue()

    def exclude(self, gate: object, listed: object) -> None:
        gate.CONFIG.write_text(json.dumps({"gate_excluded_targets": listed}), encoding="utf-8")

    def test_an_excluded_target_is_shown_excluded_never_required_and_refused_by_run(self):
        gate = load_gate()
        gate.CONFIG = self.root / "config.json"
        run = {"log_dir": str(self.logs), "fail_regex": None}
        self.assertEqual(self.call(gate, "cmd_run", target=["test"], **run)[0], 0)
        code, out, _ = self.call(gate, "cmd_status", json=True)
        self.assertEqual((code, json.loads(out)["open"]), (1, ["missing: test-oracle"]))
        self.exclude(gate, ["test-oracle"])
        code, out, _ = self.call(gate, "cmd_status", json=True)
        after = json.loads(out)
        self.assertEqual((code, after["gate"]), (0, "green"))
        self.assertEqual({r["target"]: r["status"] for r in after["targets"]}, {"test": "green", "test-oracle": "excluded"})
        self.assertEqual(self.call(gate, "cmd_status", json=False)[1].splitlines()[-1], f"gate: green (excluded: test-oracle by {gate.CONFIG})")
        code, _, err = self.call(gate, "cmd_run", target=["test-oracle"], **run)
        self.assertEqual(code, 2)
        self.assertIn("excluded from every gate by gate_excluded_targets", err)
        self.exclude(gate, ["test", "test-oracle"])
        code, out, _ = self.call(gate, "cmd_status", json=True)
        self.assertEqual((code, json.loads(out)["open"]), (1, ["every make test* target is excluded"]))
        self.exclude(gate, "test-oracle")
        self.assertEqual(self.call(gate, "cmd_status", json=False)[0], 2)

    def test_the_exclusion_list_ignores_home_and_environment_overrides(self):
        with mock.patch.dict(os.environ, {"HOME": str(self.root), "AGENTS_COUNCIL_CONFIG": str(self.root / "config.json")}):
            gate = load_gate()
        self.assertEqual(gate.CONFIG, Path(pwd.getpwuid(os.getuid()).pw_dir) / ".claude" / "agents-council" / "config.json")


class TestNoMakefile(GateCase):
    files: ClassVar[dict[str, str]] = {"README.md": "no make here\n"}

    def test_status_reports_an_open_gate_while_list_still_refuses(self):
        code, found = self.status(self.repo)
        self.assertEqual((code, found["gate"], found["open"], found["targets"]), (1, "open", ["no make test* target found"], []))
        self.assertEqual(self.last_status_line(), "gate: open (no make test* target found)")
        listed = self.gate("list", "--repo", str(self.repo))
        self.assertEqual(listed.returncode, 2)
        self.assertIn("has no GNUmakefile, makefile, Makefile", listed.stderr)


class TestGreenPath(GateCase):
    files = GREEN

    def test_list_reads_includes_and_skips_non_test_names(self):
        result = self.gate("list", "--repo", str(self.repo), "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads(result.stdout),
            [{"target": "test", "defined": "Makefile:6"}, {"target": "test-green", "defined": "mk/green.mk:1"}],
        )
        self.assertIn("include $(EXTRA_MK) not resolved", result.stderr)
        self.assertNotIn("absent.mk", result.stderr)

    def test_gate_turns_green_and_a_new_commit_reopens_it(self):
        code, before = self.status(self.repo)
        self.assertEqual((code, before["gate"], before["open"]), (1, "open", ["missing: test, test-green"]))
        self.assertEqual(self.last_status_line(), "gate: open (missing: test, test-green)")

        result = self.run_targets("test", "test-green", extra=())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        log = self.logs / f"gate-test-{self._git('rev-parse', 'HEAD')[:8]}.log"
        self.assertEqual(result.stdout.splitlines()[0], f"green\ttest\t{log}\t-")
        self.assertIn("all green", log.read_text(encoding="utf-8"))

        code, after = self.status(self.repo)
        self.assertEqual((code, after["gate"]), (0, "green"))
        self.assertEqual({r["target"]: r["status"] for r in after["targets"]}, {"test": "green", "test-green": "green"})
        self.assertEqual(self.last_status_line(), "gate: green")

        self._git("commit", "-q", "--allow-empty", "-m", "next")
        code, reopened = self.status(self.repo)
        self.assertEqual((code, reopened["open"]), (1, ["missing: test, test-green"]))

    def test_results_are_shared_by_linked_worktrees(self):
        self.assertEqual(self.run_targets("test", "test-green", extra=()).returncode, 0)
        worktree = self.root / "wt"
        self._git("worktree", "add", "-q", "--detach", str(worktree))
        self.assertEqual(self.status(worktree)[0], 0)

    def test_dirty_tracked_file_blocks_run_untracked_is_reported(self):
        (self.repo / "scratch.txt").write_text("x\n", encoding="utf-8")
        result = self.run_targets("test-green", extra=())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("untracked\t1 file(s), not part of the gate", result.stdout)

        (self.repo / "tracked.txt").write_text("two\n", encoding="utf-8")
        result = self.run_targets("test", extra=())
        self.assertEqual(result.returncode, 2)
        self.assertIn("tracked files are dirty", result.stderr)
        self.assertIn("tracked.txt", result.stderr)
        code, status = self.status(self.repo)
        self.assertEqual((code, status["open"]), (1, ["missing: test", "dirty: 1 tracked file(s)"]))


class TestRedPath(GateCase):
    files = RED

    def results(self) -> dict[str, dict]:
        return {r["target"]: r for r in self.status(self.repo)[1]["targets"]}

    def test_exit_code_fail_regex_and_swallowed_make_error_are_red(self):
        result = self.run_targets("test", "test-red", "test-quiet", "test-swallow", extra=FAILED)
        self.assertEqual(result.returncode, 1, result.stderr)
        rows = self.results()
        self.assertEqual(rows["test"]["status"], "green")
        self.assertEqual(rows["test-red"]["status"], "red")
        self.assertRegex(rows["test-red"]["reason"], r"^exit 2; make: \*\*\* \[Makefile:\d+: test-red\] Error 1$")
        self.assertEqual(rows["test-quiet"]["status"], "red")
        self.assertEqual(rows["test-quiet"]["reason"], "FAILED TARGETS: test-x")
        self.assertEqual(rows["test-quiet"]["fail_regex"], [FAILED[1]])
        self.assertEqual(rows["test-swallow"]["status"], "red")
        self.assertRegex(rows["test-swallow"]["reason"], r"^make\[1\]: \*\*\* ")
        self.assertEqual(rows["test-dirty"]["status"], "missing")
        self.assertEqual(
            self.last_status_line(), "gate: open (missing: test-dirty; red: test-quiet, test-red, test-swallow)"
        )

    def test_a_fail_pattern_without_its_regex_stays_green(self):
        self.assertEqual(self.run_targets("test-quiet", extra=()).returncode, 0)
        self.assertEqual(self.results()["test-quiet"]["status"], "green")

    def test_a_target_that_modifies_tracked_files_is_red_and_stops_the_run(self):
        result = self.run_targets("test-dirty", "test", extra=())
        self.assertEqual(result.returncode, 2)
        self.assertIn("test-dirty left tracked files dirty", result.stderr)
        rows = self.results()
        self.assertEqual(rows["test-dirty"]["reason"], "modified tracked files: tracked.txt")
        self.assertEqual(rows["test"]["status"], "missing")


class TestHotfixes(GateCase):
    files = VOID

    def setUp(self):
        super().setUp()
        origin = self.root / "origin.git"
        self._git("init", "-q", "--bare", "-b", "main", str(origin))
        self._git("remote", "add", "origin", str(origin))
        self._git("push", "-q", "-u", "origin", "main")
        self._git("remote", "set-head", "origin", "main")

    def hotfix(self, slug: str, status: str, *targets: str) -> str:
        parent = "refs/remotes/origin/main" if status == "merged" else "HEAD"
        sha = self._git("commit-tree", "HEAD^{tree}", "-p", parent, "-m", slug).strip()
        if status == "merged":
            self._git("push", "-q", "origin", f"{sha}:refs/heads/main")
        flags = [part for target in targets for part in ("--target", target)]
        result = subprocess.run(
            [sys.executable, str(HOTFIX), "add", slug, "--repo", str(self.repo), "--branch", f"fix/{slug}",
             "--sha", sha, "--signature", "boom", "--status", status, "--session", "t", *flags],
            env=self.env, capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return sha

    def results(self) -> dict[str, str]:
        return {r["target"]: r["status"] for r in self.status(self.repo)[1]["targets"]}

    def test_a_hotfix_for_any_remaining_target_voids_the_run_before_it_starts(self):
        self.hotfix("lint", "pr")
        self.hotfix("b", "merged", "test-b")
        void = "void: merge main for hotfix b, then rerun\n"
        result = self.run_targets("test-a", "test-b", extra=())
        self.assertEqual((result.returncode, result.stdout), (3, void), result.stderr)
        self.assertEqual(self.results(), {"test": "missing", "test-a": "missing", "test-b": "missing"})
        self.assertEqual(self.run_targets("test-a", extra=()).returncode, 0)
        self.assertEqual((self.run_targets("test", extra=()).returncode, self.results()["test"]), (3, "missing"))

        self._git("merge", "-q", "--ff-only", "origin/main")
        self.assertEqual(self.run_targets("test", "test-a", "test-b", extra=()).returncode, 0)
        self.hotfix("any", "merged")
        result = self.run_targets("test-a", extra=())
        self.assertEqual((result.returncode, result.stdout), (3, "void: merge main for hotfix any, then rerun\n"))

    def test_status_keeps_the_gate_open_while_a_merged_hotfix_is_missing(self):
        self.assertEqual(self.run_targets("test", "test-a", "test-b", extra=()).returncode, 0)
        self.hotfix("lint", "pr", "test-a")
        self.assertEqual(self.last_status_line(), "gate: green")
        self.hotfix("rollout", "merged", "deploy")
        self.assertEqual(self.last_status_line(), "gate: green")
        self.hotfix("db", "merged", "test-a")
        code, status = self.status(self.repo)
        self.assertEqual((code, status["gate"], status["open"]), (1, "open", ["missing hotfix: db"]))
        self.assertEqual(self.last_status_line(), "gate: open (missing hotfix: db)")

    def test_a_failing_or_missing_hotfix_check_warns_and_the_run_goes_on(self):
        register = self.root / "council" / "rasci.json"
        register.parent.mkdir()
        legacy = {"stage": "merged", "repo": str(self.root / "gone"), "branch": "fix/legacy", "sha": "0" * 40,
                  "signature": "boom", "targets": [], "status": "done", "roles": {}}
        register.write_text(json.dumps({"hotfix/legacy": legacy}), encoding="utf-8")
        result = self.run_targets("test-a", extra=())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("hotfix/legacy: repository unknown", result.stderr)
        self.assertNotIn("going on without its check", result.stderr)
        register.write_text("{", encoding="utf-8")
        result = self.run_targets("test-a", extra=())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("gate: hotfix.py void exited 2; going on without its check", result.stderr)
        status = self.gate("status", "--repo", str(self.repo))
        self.assertIn("gate: hotfix.py pending exited 2; going on without its check", status.stderr)

        skills = self.root / "lone" / "skills"
        shutil.copytree(SCRIPT.parents[1], skills / "kvb-check-gate", ignore=shutil.ignore_patterns("__pycache__"))
        lone = subprocess.run(
            [sys.executable, str(skills / "kvb-check-gate" / "scripts" / "gate.py"), "run", "--repo", str(self.repo),
             "--target", "test-b", "--log-dir", str(self.logs)],
            env=self.env, capture_output=True, text=True, check=False,
        )
        self.assertEqual(lone.returncode, 0, lone.stderr)
        self.assertIn("kvb-git-hotfix/scripts/hotfix.py is missing; merged hotfixes are not checked", lone.stderr)
        self.assertEqual(self.results()["test-b"], "green")

    def test_verdict_lines_count_even_when_hotfix_exits_non_zero(self):
        gate = load_gate()
        stub = self.root / "stub.py"
        gate.HOTFIX = stub
        for printed, slugs, warned in (("void\thotfix/x\tabc\tall targets\n", ["x"], False), ("", [], True)):
            with self.subTest(printed=printed):
                stub.write_text(f"import sys\nsys.stdout.write({printed!r})\nsys.exit(2)\n", encoding="utf-8")
                with contextlib.redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(gate.voiding_hotfixes(self.repo, ["test-a"]), slugs)
                self.assertEqual("hotfix.py void exited 2; going on without its check" in err.getvalue(), warned)


class TestReadOnlyCommonDir(GateCase):
    files = MARKING

    def test_a_read_only_common_dir_ends_run_with_2_before_any_target_runs(self):
        marker = self.root / "ran"
        self.env["MARKER"] = str(marker)
        git_dir = self.repo / ".git"
        self.addCleanup(git_dir.chmod, 0o755)
        for case in ("no state yet", "state of an earlier run"):
            with self.subTest(case):
                git_dir.chmod(0o755)
                if case == "state of an earlier run":
                    self.assertEqual(self.run_targets("test", extra=()).returncode, 0)
                    marker.unlink()
                before = {path.name: path.read_bytes() for path in git_dir.glob(f"{STATE}*")}
                git_dir.chmod(0o555)
                result = self.run_targets("test", extra=())
                self.assertEqual((result.returncode, marker.exists()), (2, False), result.stdout + result.stderr)
                self.assertIn("nothing ran", result.stderr)
                self.assertIn("as an operator row on the host", result.stderr)
                self.assertIn("`make <target>` alone runs but records nothing", result.stderr)
                self.assertNotIn("queue.py", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual({path.name: path.read_bytes() for path in git_dir.glob(f"{STATE}*")}, before)
                self.assertEqual(list(git_dir.glob(f".{STATE}.*")), [])

    def test_a_linked_or_invalid_state_file_ends_run_with_2_before_any_target_runs(self):
        marker, victim = self.root / "ran", self.root / "victim.json"
        self.env["MARKER"] = str(marker)
        victim.write_text('{"auths": {"registry": "secret"}}\n', encoding="utf-8")
        state = self.repo / ".git" / STATE
        for case, plant, refusal in (
            ("link", lambda: state.symlink_to(victim), f"gate: cannot read {state}:"),
            ("invalid JSON", lambda: state.write_text("{broken\n", encoding="utf-8"), f"gate: {state} is not valid JSON"),
        ):
            with self.subTest(case):
                plant()
                try:
                    result = self.run_targets("test", extra=())
                finally:
                    state.unlink()
                self.assertEqual((result.returncode, marker.exists()), (2, False), result.stdout + result.stderr)
                self.assertIn(refusal, result.stderr)
                self.assertNotIn("secret", result.stdout + result.stderr)
                self.assertEqual(victim.read_text(encoding="utf-8"), '{"auths": {"registry": "secret"}}\n')
                self.assertEqual(list((self.repo / ".git").glob(f".{STATE}.*")), [])


class TestUsage(GateCase):
    files = USAGE

    def test_usage_errors_exit_2(self):
        bare = self.root / "bare"
        bare.mkdir()
        cases = {
            "no command": self.gate(),
            "run without log dir": self.gate("run", "--repo", str(self.repo), "--target", "test"),
            "run without target": self.gate("run", "--repo", str(self.repo), "--log-dir", str(self.logs)),
            "non-test target": self.run_targets("build", extra=()),
            "unknown target": self.run_targets("test-nope", extra=()),
            "bad regex": self.run_targets("test", extra=("--fail-regex", "(")),
            "no Makefile": self.gate("list", "--repo", str(bare)),
            "missing repo": self.gate("status", "--repo", str(self.root / "absent")),
        }
        (bare / "Makefile").write_text("test:\n\t@true\n", encoding="utf-8")
        cases["not a git repository"] = self.gate("status", "--repo", str(bare))
        for name, result in cases.items():
            with self.subTest(case=name):
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertFalse(self.logs.exists())


if __name__ == "__main__":
    unittest.main()
