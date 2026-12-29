"""Exercise kvb-org-operator: operator rows in the rasci register, their done checks and the list."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from _operator_support import (
    OPERATOR,
    REPO_ROOT,
    RUN_SECONDS,
    OperatorCase,
    operator_script,
)
from stubs import stub

RASCI = REPO_ROOT / "skills" / "kvb-org-rasci" / "scripts" / "rasci.py"
HEADER = "| # | Directory | Command | Why | Check |"
RUNNER = ["", "Every step with preview and yes/skip:", "```bash", f"python3 {OPERATOR} run", "```"]


class TestOperator(OperatorCase):
    @staticmethod
    def _block(number: int, slug: str, workdir: Path, command: str) -> list[str]:
        return ["", f"{number}. operator/{slug}", "```bash", f"cd {workdir}", command, "```"]

    def test_a_decision_row_keeps_its_options_and_pick_and_a_re_add_without_them_is_refused(self):
        question = ["add", "pick", "--dir", str(self.base), "--command", "decide: keep or remove it", "--reason", "only the operator may", "--check", "decision"]
        self._out(*question, "--option", "Keep=ships with the PR", "--option", "Remove = drop it first", "--recommended", "Remove")
        kept = ([{"label": "Keep", "description": "ships with the PR"}, {"label": "Remove", "description": "drop it first"}], "Remove")
        row = self._register()["operator/pick"]
        self.assertEqual((row["options"], row["recommended"]), kept)
        refused = self._run(*question)
        self.assertEqual(refused.returncode, 2)
        self.assertIn("--check decision needs 2 to 4 --option values", refused.stderr)
        row = self._register()["operator/pick"]
        self.assertEqual((row["options"], row["recommended"]), kept)

    def test_options_need_a_decision_row_two_to_four_distinct_labels_and_a_known_pick(self):
        add = ["add", "bad", "--dir", str(self.base), "--command", "decide: x", "--reason", "r"]
        two = ("--option", "A=x", "--option", "C=z")
        refused = {
            "manual": self._run(*add[:-2], "--command", "echo hi", "--reason", "r", "--check", "manual", "--option", "A"),
            "manual pick": self._run(*add[:-2], "--command", "echo hi", "--reason", "r", "--check", "manual", "--recommended", "A"),
            "none": self._run(*add, "--check", "decision"),
            "one": self._run(*add, "--check", "decision", "--option", "A=x"),
            "five": self._run(*add, "--check", "decision", *[part for label in "ABCDE" for part in ("--option", label)]),
            "twice": self._run(*add, "--check", "decision", "--option", "A=x", "--option", "A=y"),
            "unknown pick": self._run(*add, "--check", "decision", *two, "--recommended", "B"),
            "pick alone": self._run(*add, "--check", "decision", "--recommended", "A"),
            "empty label": self._run(*add, "--check", "decision", *two, "--option", "=only text"),
        }
        self.assertEqual({name: result.returncode for name, result in refused.items()}, dict.fromkeys(refused, 2))
        self.assertTrue(all("needs 2 to 4" in refused[name].stderr for name in ("none", "one", "five", "pick alone")), {name: result.stderr for name, result in refused.items()})
        self.assertNotIn("operator/bad", self._register() if (self.root / "rasci.json").exists() else {})
        self.assertEqual(self._run(*add, "--check", "decision", *two, "--option", "B=y", "--option", "D=w", "--recommended", "B").returncode, 0)
        self.assertEqual([option["label"] for option in self._register()["operator/bad"]["options"]], ["A", "C", "B", "D"])

    def test_checks_close_rows_once_their_condition_holds(self):
        for name in ("pipx", "git-sign-push"):
            stub("exit/0.sh", self.bin / name)
        repo = self._repo("repo", upstream=True)
        src, dst = self.base / "src", self.base / "dst"
        (src / "sub").mkdir(parents=True)
        (src / "__pycache__").mkdir()
        (src / "a.txt").write_text("alpha", encoding="utf-8")
        (src / "sub" / "b.txt").write_text("beta", encoding="utf-8")
        (src / "__pycache__" / "a.pyc").write_bytes(b"\0")
        stale = self.base / "stale"
        stale.write_text("x", encoding="utf-8")
        base = self.base
        self._add("zeta", base, "sudo reboot", "new kernel", "manual")
        self._add("absent-row", base, f"sudo rm {stale}", "root owned", f"absent:{stale}")
        self._add("binary-row", base, "pipx install kvb-fake-tool", "tool missing", "binary:kvb-fake-tool")
        self._add("installed-row", src, "make install", "copy | stale", f"installed:{src}={dst}")
        self._add("push-row", repo, "git-sign-push", "branch ahead", f"pushed:{repo}")
        self._add("commit-row", repo, "git commit -m wip", "work uncommitted", "manual")
        self._add("alpha", base, "sudo systemctl restart docker", "daemon config", "manual")
        self.assertEqual(
            self._out("list"),
            [
                HEADER,
                "|---|---|---|---|---|",
                f"| 1 | {repo} | step 1 | work uncommitted | manual |",
                f"| 2 | {repo} | step 2 | branch ahead | pushed:{repo} |",
                f"| 3 | {src} | step 3 | copy \\| stale | installed:{src}={dst} |",
                f"| 4 | {base} | step 4 | tool missing | binary:kvb-fake-tool |",
                f"| 5 | {base} | step 5 | root owned | absent:{stale} |",
                f"| 6 | {base} | step 6 | new kernel | manual |",
                f"| 7 | {base} | step 7 | daemon config | manual |",
                *self._block(1, "commit-row", repo, "git commit -m wip"),
                *self._block(2, "push-row", repo, "git-sign-push"),
                *self._block(3, "installed-row", src, "make install"),
                *self._block(4, "binary-row", base, "pipx install kvb-fake-tool"),
                *self._block(5, "absent-row", base, f"sudo rm {stale}"),
                *self._block(6, "zeta", base, "sudo reboot"),
                *self._block(7, "alpha", base, "sudo systemctl restart docker"),
                *RUNNER,
            ],
        )
        row = self._register()["operator/installed-row"]
        self.assertEqual(row["title"], "make install")
        self.assertEqual(row["workdir"], str(src))
        self.assertEqual(row["description"], "copy | stale")
        self.assertEqual(row["status"], "queued")
        self.assertEqual(row["roles"], {"Operator": "R", "One": "A"})
        self.assertEqual(row["check"], f"installed:{src}={dst}")

        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))
        (dst / "a.txt").write_text("alphA", encoding="utf-8")
        self._git(repo, "push", "-q")
        self.assertEqual(
            self._open(),
            ["operator/commit-row", "operator/installed-row", "operator/binary-row", "operator/absent-row",
             "operator/zeta", "operator/alpha"],
        )
        (dst / "a.txt").write_text("alpha", encoding="utf-8")
        stub("exit/0.sh", self.bin / "kvb-fake-tool")
        self.assertEqual(
            self._open(), ["operator/commit-row", "operator/absent-row", "operator/zeta", "operator/alpha"]
        )
        stale.unlink()
        for slug in ("commit-row", "zeta"):
            self.assertEqual(self._out("done", slug), [f"done operator/{slug}"])
        self.assertEqual(self._open(), ["operator/alpha"])
        self._out("done", "alpha")
        self.assertEqual(self._out("list"), ["operator: nothing open"])
        rows = {task: row for task, row in self._register().items() if task.startswith("operator/")}
        self.assertEqual(len(rows), 7)
        for task, row in rows.items():
            with self.subTest(task=task):
                self.assertEqual(row["status"], "done")
                self.assertRegex(row["end"], r"^20\d\d-")

    def test_pushed_stays_open_without_upstream_or_repository(self):
        repo = self._repo("lonely", upstream=False)
        self._add("no-upstream", repo, "git push -u origin main", "no upstream", f"pushed:{repo}")
        gone = self.base / "gone"
        self._add("no-repo", self.base, "git clone x gone", "not cloned", f"pushed:{gone}")
        self.assertEqual(self._open(), ["operator/no-upstream", "operator/no-repo"])

    def test_readd_updates_the_row_and_keeps_its_place(self):
        self._add("first", self.base, "sudo reboot", "kernel", "manual")
        self._add("second", self.base, "sudo poweroff", "hardware", "manual")
        self._add("first", self.base, "sudo reboot now", "kernel 7.2.9", "manual")
        self._out("done", "second")
        self._add("second", self.base, "sudo poweroff", "hardware", "manual")
        self.assertEqual(self._open(), ["operator/first", "operator/second"])
        row = self._register()["operator/first"]
        self.assertEqual((row["title"], row["description"]), ("sudo reboot now", "kernel 7.2.9"))
        self.assertNotIn("end", self._register()["operator/second"])

    def test_a_second_add_of_the_same_command_in_the_same_directory_joins_the_open_row(self):
        self._add("first", self.base, "sudo reboot", "kernel", "manual")
        joined = self._as("s2", "add", "again", "--dir", str(self.base), "--command", "sudo reboot", "--reason", "too",
                          "--check", "manual")
        self.assertEqual((joined.returncode, joined.stdout), (0, "joined operator/first: it holds the same command in the same directory\n"))
        self.assertEqual(self._open(), ["operator/first"])
        row = self._register()["operator/first"]
        self.assertEqual((row["roles"]["One"], row["roles"]["s2"], row["sessions"]["s2"]), ("A", "A", "s2"))
        (self.base / "sub").mkdir()
        self._add("elsewhere", self.base / "sub", "sudo reboot", "other host", "manual")
        self.assertEqual(self._open(), ["operator/first", "operator/elsewhere"])
        self._add("mine", self.base, "sudo reboot", "a second step of its own", "manual")
        self.assertEqual(self._open(), ["operator/first", "operator/elsewhere", "operator/mine"])

    def test_list_prints_each_command_once(self):
        self._add("first", self.base, "sudo reboot", "kernel", "manual")
        twin = self._run("set", "operator/twin", "--title", "sudo reboot", "--workdir", str(self.base), "--status", "queued",
                         script=RASCI)
        self.assertEqual(twin.returncode, 0, twin.stderr)
        listed = self._out("list")
        self.assertEqual(listed[:2], [HEADER, "|---|---|---|---|---|"])
        self.assertEqual([line.split(" | ")[2] for line in listed[2:] if line.startswith("| ")], ["step 1"])
        self.assertEqual(sum(line == "sudo reboot" for line in listed), 1)

    def test_legacy_row_without_check_counts_as_manual(self):
        result = self._run("set", "operator/legacy", "--title", "sudo reboot", "--status", "queued", script=RASCI)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self._out("list"),
            [HEADER, "|---|---|---|---|---|", "| 1 | - | sudo reboot | - | manual |"],
        )

    def test_a_prompting_command_or_cli_marks_the_row_terminal_and_a_plain_one_or_a_decision_does_not(self):
        (self.bin / "ansible-playbook").symlink_to(shutil.which("true"))
        for slug, command in (("sudo", "sudo systemctl daemon-reload"), ("gpg", "gpg --sign x"), ("become", "ansible-playbook -K site.yml"), ("plain", "make install")):
            self._add(slug, self.base, command, "r", "manual")
        self.assertEqual(self._out("add", "script", "--dir", str(self.base), "--command", "bash /opt/x/run.sh", "--reason", "r", "--check", "manual", "--cli"), ["added operator/script"])
        self._add("ask", self.base, "Edit pcs.yml: sudo first", "r", "decision")
        marked = {task: row.get("terminal", False) for task, row in self._register().items()}
        self.assertEqual(marked, {"operator/sudo": True, "operator/gpg": True, "operator/become": True, "operator/plain": False, "operator/script": True, "operator/ask": False})
        self._add("script", self.base, "bash /opt/x/run.sh", "r", "manual")
        self.assertNotIn("terminal", self._register()["operator/script"])

    def test_a_reason_never_marks_the_row_terminal_only_cli_or_a_prompting_command_does(self):
        self._add("hidden", self.base, "bash /opt/x/tune_disks.sh 8192", "CLI ONLY, sudo password inside the script", "manual")
        self.assertEqual(self._out("add", "flagged", "--dir", str(self.base), "--command", "bash /opt/x/tune_disks.sh 8192", "--reason", "sudo password inside the script", "--check", "manual", "--cli"), ["added operator/flagged"])
        marked = {task: row.get("terminal", False) for task, row in self._register().items()}
        self.assertEqual(marked, {"operator/hidden": False, "operator/flagged": True})

    def test_add_refuses_a_command_no_shell_can_run_unless_it_is_a_decision(self):
        for command in ("Edit pcs.yml: add the group", "/kvb-skill-cleanup", "deploy -p <your pass file>", "gipsn"):
            result = self._run("add", "x", "--dir", str(self.base), "--command", command, "--reason", "r",
                               "--check", "manual")
            self.assertEqual(result.returncode, 2, command)
            self.assertIn("ask the step as --check decision with 2 to 4 --option answers", result.stderr)
        self._add("subshell", self.base, "(umask 077; touch secret)", "r", "manual")
        self._add("env", self.base, "GIT_CONFIG_COUNT=1 git status", "r", "manual")
        self._add("ask", self.base, "Edit pcs.yml: add the group", "r", "decision")
        self.assertEqual(self._open(), ["operator/subshell", "operator/env", "operator/ask"])

    def test_a_dry_run_add_checks_the_row_and_writes_nothing(self):
        taken = self._run("add", "dry", "--dir", str(self.base), "--command", "git status", "--reason", "r", "--check", "manual", "--kind", "operator", "--dry-run")
        refused = self._run("add", "dry", "--dir", "relative", "--command", "git status", "--reason", "r", "--check", "manual", "--dry-run")
        self.assertEqual((taken.returncode, taken.stdout.strip()), (0, "valid operator/dry"), taken.stderr)
        self.assertEqual(refused.returncode, 2, refused.stderr)
        self.assertEqual(self._open(), [])

    def test_add_refuses_a_queue_hold_and_a_tee_pipeline_without_pipefail_that_would_mislead_the_hub_runner(self):
        refused = {
            "bash -c 'make test 2>&1 | tee /tmp/t.log'": "pipes into tee without pipefail",
            "make test |& tee /tmp/t.log": "pipes into tee without pipefail",
            "make test | /usr/bin/tee -a /tmp/t.log": "pipes into tee without pipefail",
            "queue.py hold --kind gate --task t -- make test": "queue it yourself with queue.py hold",
        }
        for command, words in refused.items():
            with self.subTest(command=command):
                result = self._run("add", "x", "--dir", str(self.base), "--command", command, "--reason", "r", "--check", "manual")
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(words, result.stderr)
        self._add("piped", self.base, "bash -o pipefail -c 'make test 2>&1 | tee /tmp/t.log'", "r", "manual")
        self._add("plain", self.base, "make test", "r", "manual")
        self._add("asked", self.base, "make test | tee /tmp/t.log", "r", "decision")
        self.assertEqual(self._open(), ["operator/piped", "operator/plain", "operator/asked"])

    def test_an_older_prose_row_stays_out_of_blocks_and_run(self):
        result = self._run("set", "operator/prose", "--title", "Rotate the credential", "--workdir", str(self.base),
                           "--status", "queued", script=RASCI)
        self.assertEqual(result.returncode, 0, result.stderr)
        self._add("go", self.base, "true", "runnable", "manual")
        self.assertEqual(self._out("list")[4:], [*self._block(2, "go", self.base, "true"), *RUNNER])
        self.assertNotIn("Rotate", self._feed("y\n").stdout)

    def test_bash_block_skips_legacy_rows_without_directory(self):
        result = self._run("set", "operator/legacy", "--title", "Rotate leaked credentials", "--status", "queued",
                           script=RASCI)
        self.assertEqual(result.returncode, 0, result.stderr)
        self._add("reboot", self.base, "sudo reboot", "kernel", "manual")
        self.assertEqual(
            self._out("list")[4:],
            [*self._block(2, "reboot", self.base, "sudo reboot"), *RUNNER],
        )

    def _remind(self, payload: dict) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(OPERATOR), "remind"], input=json.dumps(payload), capture_output=True, text=True, env=self.env, cwd=self.tmp.name, check=False, timeout=RUN_SECONDS)

    def test_the_stop_hook_names_only_the_session_own_failed_rows(self):
        work = self.base / "work"
        work.mkdir()
        self._add("break", work, "false", "r", "manual")
        self._feed("y\n")
        register = self._register()
        register["operator/theirs"] = {**register["operator/break"], "sessions": {"Two": "s2"}}
        (self.root / "rasci.json").write_text(json.dumps(register), encoding="utf-8")
        mine = self._remind({"session_id": "s1"})
        self.assertEqual(mine.returncode, 2)
        self.assertIn("operator/break: FAILED with exit 1", mine.stderr)
        self.assertIn("operator.py add break, or operator.py dismiss break", mine.stderr)
        self.assertNotIn("theirs", mine.stderr)
        for quiet in ({"session_id": "s3"}, {"session_id": "s1", "stop_hook_active": True}, {"session_id": "s1", "agent_id": "a1"}):
            with self.subTest(quiet=quiet):
                result = self._remind(quiet)
                self.assertEqual((result.returncode, result.stderr), (0, ""))

    def test_a_dismissed_failed_row_leaves_the_list(self):
        work = self.base / "work"
        work.mkdir()
        self._add("break", work, "false", "r", "manual")
        self._feed("y\n")
        self.assertEqual(self._open(), ["operator/break"])
        self.assertEqual(self._out("dismiss", "break"), ["dismissed operator/break"])
        self.assertEqual(self._open(), [])
        self.assertEqual(self._run("dismiss", "break").returncode, 2)

    def test_a_slot_to_fill_in_refuses_a_row_and_a_mail_address_or_link_in_angle_brackets_does_not(self):
        for command in ("git push origin <branch>", "make -C <register task> test"):
            self.assertEqual(operator_script.unrunnable(command, "/"), "holds a <...> slot to fill in", command)
        for command in (
            "git commit --no-verify -m 'fix: x' --trailer 'Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>'",
            "git commit --no-verify -m 'docs: see <https://s.veen.world/skills>'",
        ):
            self.assertIsNone(operator_script.unrunnable(command, "/"), command)

    def test_decision_rows_stay_out_of_blocks_and_run(self):
        self._add("ask", self.base, "decide: keep fix B", "operator only", "decision")
        self._add("go", self.base, "true", "runnable", "manual")
        listed = self._out("list")
        self.assertIn(f"| 2 | {self.base} | decide: keep fix B | operator only | decision |", listed)
        self.assertEqual(listed[4:], [*self._block(1, "go", self.base, "true"), *RUNNER])
        result = self._feed("y\n")
        self.assertNotIn("decide", result.stdout)
        self.assertEqual(self._open(), ["operator/ask"])

    def test_show_prints_the_closed_row_and_wait_exits_with_its_code_or_75_while_open(self):
        self._add("break", self.base, "false", "r", "manual")
        self._add("open", self.base, "true", "r", "manual")
        self._as(None, "failed", "break", "--why", "exit 3", "--where", "hub job 7", "--command", "false", "--dir", str(self.base))
        shown = self._run("show", "break")
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertIn("exit: 3", shown.stdout)
        self.assertIn("output: hub job 7", shown.stdout)
        self.assertEqual(self._run("wait", "break").returncode, 3)
        self.assertEqual(self._run("show", "open").stdout.count("exit: -"), 1)
        self.assertEqual(self._run("wait", "open", "--timeout", "0").returncode, 75)
        self.assertEqual(self._run("wait", "missing", "--timeout", "0").returncode, 2)

    def test_invalid_input_exits_2(self):
        good = ("--dir", "/srv", "--command", "sudo reboot", "--reason", "kernel")
        for args in (
            ("add", "x", *good, "--check", "shell:/usr/bin/true"),
            ("add", "x", *good, "--check", "run:reboot"),
            ("add", "x", *good, "--check", "manual:yes"),
            ("add", "x", *good, "--check", "pushed:relative/repo"),
            ("add", "x", *good, "--check", "absent:tmp/x"),
            ("add", "x", *good, "--check", "installed:/a"),
            ("add", "x", *good, "--check", "installed:/a=relative"),
            ("add", "x", *good, "--check", "absent:/tmp/x;rm -rf /"),
            ("add", "x", *good, "--check", "pushed:/tmp/$(id)"),
            ("add", "x", *good, "--check", "absent:/tmp/`id`"),
            ("add", "x", *good, "--check", "installed:/a=/b|c"),
            ("add", "x", *good, "--check", "binary:a b"),
            ("add", "x", *good, "--check", "binary:/usr/bin/git"),
            ("add", "x", *good, "--check", "pushed:"),
            ("add", "x", *good, "--check", "absent:/x/\x1bM\x08FAKE"),
            ("add", "x", "--dir", "/srv/\x1bM", "--command", "c", "--reason", "r", "--check", "manual"),
            ("add", "x", "--dir", "relative", "--command", "c", "--reason", "r", "--check", "manual"),
            ("add", "x", "--dir", "/srv", "--command", " ", "--reason", "r", "--check", "manual"),
            ("add", "x", "--dir", "/srv", "--command", "c", "--check", "manual"),
            ("add", "Bad Slug", *good, "--check", "manual"),
            ("done", "missing"),
            ("list", "--wide"),
        ):
            with self.subTest(args=args):
                self.assertEqual(self._run(*args).returncode, 2)
        self.assertFalse((self.root / "rasci.json").exists())


if __name__ == "__main__":
    unittest.main()
