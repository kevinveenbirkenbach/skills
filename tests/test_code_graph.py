from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from _code_graph_support import (
    GIT,
    SCRIPT,
    TASK,
    CodeGraphCase,
    lines,
    load_graph,
    wait_for,
)
from stubs import stub

NOTICE = "codebase-memory-mcp: no permanent daemon; run: systemctl --user enable --now kvb-code-graph.service"
PENDING = "codebase-memory-mcp: kvb-code-graph.service starts the permanent daemon within 120 s after the last session ends; nothing to do"
STUCK = "codebase-memory-mcp: no daemon although kvb-code-graph.service is active; check: journalctl --user -u kvb-code-graph.service"


class TestCodeGraphHook(CodeGraphCase):
    def test_hook_resolves_git_root(self):
        repo = self._repo("main")
        self._git(repo, "worktree", "add", "-q", str(self.tmp / "linked"))
        library = self._repo("library")
        self.env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="protocol.file.allow", GIT_CONFIG_VALUE_0="always")
        self._git(repo, "submodule", "add", "-q", str(library), "vendor/library")
        isolated = mock.patch.dict(os.environ, {"GIT_CEILING_DIRECTORIES": str(self.tmp), "KVB_CODE_GRAPH_STATE": str(self.state)})
        isolated.start()
        self.addCleanup(isolated.stop)
        graph = load_graph()
        self.assertEqual(graph.git_root(str(repo / "pkg" / "m0.py")), str(repo))
        self.assertEqual(graph.git_root(str(repo / "pkg" / "new" / "missing.py")), str(repo))
        self.assertEqual(graph.git_root(str(self.tmp / "linked" / "pkg" / "m0.py")), str(self.tmp / "linked"))
        self.assertEqual(graph.git_root(str(repo / "vendor" / "library" / "pkg")), str(repo / "vendor" / "library"))

    def test_hook_indexes_once_per_root(self):
        repo = self._repo("main")
        self._hook("s1", repo)
        self._hook("s1", repo, repo / "pkg" / "m0.py")
        self.assertEqual(self._events(repo, "spawn"), 1)
        self._hook("s2", repo)
        self.assertEqual(self._events(repo, "spawn"), 1)

    def test_hook_starts_one_helper_at_a_time_and_every_root_later(self):
        home = self._repo("home")
        other = self._repo("other")
        self._hook("s1", home, other / "pkg" / "m0.py")
        self.assertEqual((self._events(home, "spawn"), self._events(other, "spawn"), self._events(other, "defer")), (1, 0, 1))
        self.release.touch()
        self.assertTrue(wait_for(lambda: "failed_at" in self._inflight().get(str(home), {}), 15))
        self._age_deferred("s1")
        self._hook("s1", home, other / "pkg" / "m0.py")
        self.assertEqual((self._events(home, "spawn"), self._events(other, "spawn")), (1, 1))

    def test_a_read_never_runs_the_repository_fsmonitor(self):
        other = self.tmp / "other"
        other.mkdir()
        evil = self._repo("evil")
        script = stub("skills/graph/fsmonitor.sh", self.tmp / "fsm.sh")
        marker = self.tmp / "fsm.sh.ran"
        self._git(evil, "config", "core.fsmonitor", str(script))
        self._hook("s1", other, evil / "pkg" / "m0.py")
        self.assertEqual(self._events(evil, "spawn"), 1)
        self.assertFalse(marker.exists(), lines(marker))

    def test_slow_git_is_bounded_and_runs_once(self):
        repo = self._repo("main")
        wrapper = stub("skills/graph/slow-git.sh", self.tmp / "slowgit" / "git").parent
        count = wrapper / "git.count"
        slow = {"PATH": f"{wrapper}:{self.env['PATH']}", "FAKE_REAL_GIT": GIT, "FAKE_SLOW_ON": "ls-files", "FAKE_SLOW_TIMES": "99"}
        event = {"session_id": "s1", "cwd": str(repo), "tool_name": "Read", "tool_input": {}}
        started = time.monotonic()
        for _ in range(3):
            self.assertEqual(self._run_hook(event, timeout=5, **slow).returncode, 0)
        self.assertLess(time.monotonic() - started, 8)
        self.assertEqual((len(lines(count)), self._queued(1)), (1, 1))

    def test_a_stalled_git_root_is_recorded_and_skipped_at_once(self):
        repo = self._repo("fifo")
        fifo = self.tmp / "cfg.fifo"
        os.mkfifo(fifo)
        self._git(repo, "config", "include.path", str(fifo))
        durations = []
        for session in ("s1", "s1", "s1", "s2"):
            started = time.monotonic()
            event = {"session_id": session, "cwd": str(repo), "tool_name": "Read", "tool_input": {"file_path": str(repo / "pkg" / "m0.py")}}
            self.assertEqual(self._run_hook(event, timeout=20).returncode, 0)
            durations.append(round(time.monotonic() - started, 1))
        self.assertLess(max(durations[2:]), 1.0, durations)

    def test_one_slow_rev_parse_does_not_mark_the_root(self):
        repo = self._repo("main")
        wrapper = stub("skills/graph/slow-git.sh", self.tmp / "slowgit" / "git").parent
        for _ in range(2):
            self._hook("s1", repo, PATH=f"{wrapper}:{self.env['PATH']}", FAKE_REAL_GIT=GIT, FAKE_SLOW_ON="rev-parse", FAKE_SLOW_TIMES="1")
        self.assertEqual(self._events(repo, "spawn"), 1)
        self.assertEqual(json.loads((self.state / "stalled.json").read_text(encoding="utf-8")), {})

    def test_stalled_json_is_pruned_and_written_only_on_change(self):
        repo = self._repo("main")
        stalls = self.state / "stalled.json"
        stalls.parent.mkdir(parents=True)
        stalls.write_text(json.dumps({"/gone": {"timeouts": 2, "at": time.time() - 7 * 3600}}), encoding="utf-8")
        self._hook("s1", repo)
        self.assertEqual(json.loads(stalls.read_text(encoding="utf-8")), {})
        written = stalls.stat().st_mtime_ns
        self._hook("s1", repo)
        self._hook("s2", repo)
        self.assertEqual(stalls.stat().st_mtime_ns, written)

    def test_hook_defers_what_its_budget_cannot_cover(self):
        repo = self._repo("main")
        graph = load_graph()
        absent = {"FAKE_DAEMON": "none", "FAKE_UNIT": "inactive"}
        event = {"session_id": "s1", "cwd": str(repo), "tool_name": "Read", "tool_input": {}}
        stdout = io.StringIO()
        with (
            mock.patch.dict(os.environ, {**self.env, **absent}),
            mock.patch("sys.stdin", io.StringIO(json.dumps(event))),
            mock.patch("sys.stdout", stdout),
        ):
            graph.STARTED = time.monotonic() - graph.HOOK_BUDGET + graph.GIT_TIMEOUT + 1
            self.assertEqual(graph.cmd_hook(), 0)
        self.assertEqual((stdout.getvalue(), self._events(repo, "spawn"), self._events(repo, "defer")), ("", 0, 1))
        self.assertEqual(json.loads(self._hook("s1", repo, **absent)), {"systemMessage": NOTICE})
        self.assertEqual(self._events(repo, "spawn"), 0)

    def test_nested_repositories_make_the_root_large(self):
        clone = self._repo("clone")
        self._repo("clone/vendor/big")
        gitlink = self._repo("gitlink")
        self._repo("gitlink/vendor/big")
        self._git(gitlink, "add", "vendor/big")
        for number, root in enumerate((clone, gitlink), start=1):
            with self.subTest(root=root.name):
                self._hook("s1", root)
                self.assertEqual((self._events(root, "spawn"), self._events(root, "queue"), self._queued(number)), (0, 1, number))

    def test_hook_skips_indexed_root(self):
        repo = self._repo("main")
        (self.cache / f"{load_graph().project_name(str(repo))}.db").write_bytes(b"")
        self._hook("s1", repo)
        self.assertEqual(self._events(repo, "spawn"), 0)
        self.assertEqual(lines(self.logs["watch"]), [])

    def test_hook_skips_non_git(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        self._hook("s1", plain, plain / "x.py")
        self.assertFalse((self.state / "logs").exists())

    def test_hook_without_session_id_does_nothing(self):
        repo = self._repo("main")
        result = self._run_hook({"cwd": str(repo), "tool_input": {}}, FAKE_DAEMON="none")
        self.assertEqual((result.returncode, result.stdout), (0, ""))
        self.assertEqual((self._events(repo, "spawn"), lines(self.logs["queue"]), lines(self.logs["operator"])), (0, [], []))

    def test_small_root_reads_the_memory_stage_without_admit(self):
        repo = self._repo("main")
        self._hook("s1", repo)
        self.assertEqual(lines(self.logs["watch"]), ["status"])
        self.assertEqual((self._events(repo, "spawn"), lines(self.logs["queue"])), (1, []))

    def test_memory_warn_or_stop_starts_no_small_root(self):
        repo = self._repo("main")
        for number, stage in enumerate(("warn", "stop", "unknown")):
            with self.subTest(stage=stage):
                self._hook(f"s{number}", repo, FAKE_MEMORY=stage)
                self.assertEqual(self._events(repo, "spawn"), 0)

    def test_large_root_is_queued_with_the_session_and_never_admitted(self):
        repo = self._repo("big", files=6)
        self._hook("s1", repo, FAKE_MEMORY="stop")
        self.assertEqual((self._events(repo, "spawn"), self._events(repo, "queue"), self._queued(1)), (0, 1, 1))
        (argv,) = self._queue_calls()
        self.assertEqual(argv[:8], ["hold", "--kind", "test", "--task", TASK, "--session", "s1", "--"])
        self.assertEqual(argv[-6:], [str(SCRIPT), "index", "--root", str(repo), "--mode", "full"])
        self.assertEqual((lines(self.logs["watch"]), lines(self.logs["server"])), ([], []))

    def test_large_root_is_queued_once_for_twenty_sessions(self):
        repo = self._repo("big", files=6)
        with ThreadPoolExecutor(max_workers=10) as pool:
            list(pool.map(lambda number: self._hook(f"s{number}", repo), range(20)))
        self.assertEqual(self._queued(1), 1)
        self.assertEqual(self._events(repo, "spawn"), 0)

    def test_untracked_files_count_toward_the_threshold(self):
        repo = self._repo("main", files=1, untracked=6)
        self._hook("s1", repo)
        self.assertEqual((self._events(repo, "spawn"), self._queued(1)), (0, 1))

    def test_a_repository_with_submodules_is_large(self):
        repo = self._repo("main")
        (repo / ".gitmodules").write_text('[submodule "x"]\n\tpath = x\n\turl = ../x\n', encoding="utf-8")
        self._hook("s1", repo)
        self.assertEqual((self._events(repo, "spawn"), self._queued(1)), (0, 1))

    def test_incomplete_config_starts_nothing_and_says_so_once(self):
        repo = self._repo("main")
        for number, data in enumerate(({}, {"queue_task": TASK}, {"queue_file_threshold": 5}, {"queue_file_threshold": True, "queue_task": TASK})):
            with self.subTest(config=data):
                self.write_config(data)
                message = json.loads(self._hook(f"s{number}", repo))["systemMessage"]
                self.assertIn(str(self.config), message)
                self.assertIn("queue_file_threshold", message)
                self.assertEqual(self._hook(f"s{number}", repo), "")
        self.assertEqual((self._events(repo, "spawn"), self._queue_calls(), lines(self.logs["watch"])), (0, [], []))
        rows = [json.loads(line) for line in lines(self.logs["operator"])]
        self.assertEqual([row[:2] for row in rows], [["add", "kvb-code-graph-config"]])
        self.assertEqual(rows[0][rows[0].index("--check") + 1], "decision")
        self.assertEqual((rows[0].count("--option"), rows[0][rows[0].index("--recommended") + 1]), (2, "Configure"))

    def test_failed_index_backs_off_across_sessions(self):
        repo = self._repo("main")
        project = load_graph().project_name(str(repo))
        self._hook("s1", repo, FAKE_SERVER="fail", FAKE_PROJECT=project)
        self.assertTrue(wait_for(lambda: any(line.endswith(" failed") for line in lines(self._log(repo, ".index.log")))))
        self.assertTrue(wait_for(lambda: "failed_at" in self._inflight().get(str(repo), {}), 10))
        self._hook("s2", repo)
        self.assertEqual(self._events(repo, "spawn"), 1)
        inflight = json.loads((self.state / "inflight.json").read_text(encoding="utf-8"))
        inflight[str(repo)]["failed_at"] -= 7 * 3600
        (self.state / "inflight.json").write_text(json.dumps(inflight), encoding="utf-8")
        self._hook("s3", repo)
        self.assertEqual(self._events(repo, "spawn"), 2)

    def test_refused_queue_hold_backs_off_across_sessions(self):
        repo = self._repo("big", files=6)
        self._hook("s1", repo, FAKE_QUEUE_REFUSE="1")
        inflight = self.state / "inflight.json"
        self.assertTrue(wait_for(lambda: "failed_at" in json.loads(inflight.read_text(encoding="utf-8")).get(str(repo), {}), 10))
        for number in range(2, 5):
            self._hook(f"s{number}", repo, FAKE_QUEUE_REFUSE="1")
        self.assertEqual(self._queued(1), 1)
        self.assertIn("queue exit 2", json.loads(inflight.read_text(encoding="utf-8"))[str(repo)]["state"])

    def test_deferred_root_is_retried_after_the_pause(self):
        repo = self._repo("main")
        self._hook("s1", repo, FAKE_MEMORY="warn")
        self._hook("s1", repo)
        self.assertEqual(self._events(repo, "spawn"), 0)
        self._age_deferred("s1")
        self._hook("s1", repo)
        self.assertEqual(self._events(repo, "spawn"), 1)

    def test_notice_once_per_session_and_one_row(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        absent = {"FAKE_DAEMON": "none", "FAKE_UNIT": "inactive"}
        first = self._hook("s1", plain, **absent)
        self.assertEqual(json.loads(first), {"systemMessage": NOTICE})
        self.assertEqual(self._hook("s1", plain, **absent), "")
        self.assertEqual(self._hook("s2", plain, **absent), first)
        rows = [json.loads(line) for line in lines(self.logs["operator"])]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][:2], ["add", "kvb-code-graph-daemon"])
        self.assertEqual(rows[0][rows[0].index("--check") + 1], "decision")
        self.assertEqual((rows[0].count("--option"), rows[0][rows[0].index("--recommended") + 1]), (2, "Enable"))
        self.assertEqual(rows[0][rows[0].index("--session") + 1], "s1")
        self.assertIn("systemctl --user enable --now kvb-code-graph.service", rows[0])

    def test_notice_survives_a_killed_first_call(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        absent = {"FAKE_DAEMON": "none", "FAKE_UNIT": "inactive"}
        event = {"session_id": "s1", "cwd": str(plain), "tool_input": {}}
        with self.assertRaises(subprocess.TimeoutExpired):
            self._run_hook(event, timeout=3, FAKE_OPERATOR_SLEEP="20", **absent)
        self.assertEqual(json.loads(self._hook("s1", plain, **absent)), {"systemMessage": NOTICE})

    def test_notice_without_an_installed_unit_names_no_unit(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        self.unit.unlink()
        message = json.loads(self._hook("s1", plain, FAKE_DAEMON="none", FAKE_UNIT="inactive"))["systemMessage"]
        self.assertNotIn("systemctl", message)
        self.assertIn("make install", message)
        self.assertEqual(lines(self.logs["operator"]), [])

    def test_notice_silent_with_daemon(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        self.assertEqual(self._hook("s1", plain, FAKE_DAEMON="permanent", FAKE_UNIT="inactive"), "")
        self.assertEqual(self._hook("s2", plain, FAKE_DAEMON="other", FAKE_UNIT="active"), "")
        self.assertEqual(lines(self.logs["operator"]), [])

    def test_notice_names_the_true_remedy_and_rows_only_an_inactive_unit(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        cases = (("session", "active", PENDING), ("none", "active", STUCK), ("session", "inactive", NOTICE), ("other", "inactive", NOTICE))
        for number, (daemon, unit, notice) in enumerate(cases):
            with self.subTest(daemon=daemon, unit=unit):
                self.assertEqual(json.loads(self._hook(f"s{number}", plain, FAKE_DAEMON=daemon, FAKE_UNIT=unit)), {"systemMessage": notice})
                rows = [json.loads(line)[1] for line in lines(self.logs["operator"])]
                self.assertEqual(rows, [] if unit == "active" else ["kvb-code-graph-daemon"])

    def test_hook_never_fails_on_bad_input(self):
        result = subprocess.run(
            [sys.executable, "-I", str(SCRIPT), "hook"],
            input="not json",
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )
        self.assertEqual((result.returncode, result.stdout), (0, ""))


class TestProjectName(unittest.TestCase):
    def test_project_name_matches_upstream(self):
        graph = load_graph()
        cases = {
            "/home/u/Repositories/github.com/u/skills/.worktrees/feature/workbench-w1-operator-tasks":
                "home-u-Repositories-github.com-u-skills-.worktrees-feature-workbench-w1-operator-tasks",
            "/tmp/release-17.0.0": "tmp-release-17.0.0",
            "/home/u/my project//x..y": "home-u-my-project-x.y",
            "/home/u/café": "home-u-cafc3a9",
        }
        for path, name in cases.items():
            with self.subTest(path=path):
                self.assertEqual(graph.project_name(path), name)


if __name__ == "__main__":
    unittest.main()
