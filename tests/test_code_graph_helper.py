from __future__ import annotations

import subprocess
import sys
import time
import unittest
from pathlib import Path

from _code_graph_support import SCRIPT, CodeGraphCase, lines, load_graph, wait_for


class TestCodeGraphHelper(CodeGraphCase):
    def _index(self, repo: Path, *args: str, **env: str) -> tuple[subprocess.CompletedProcess, float]:
        started = time.monotonic()
        result = subprocess.run(
            [sys.executable, "-I", str(SCRIPT), "index", "--root", str(repo), *args],
            capture_output=True,
            text=True,
            env={**self.env, "FAKE_PROJECT": load_graph().project_name(str(repo)), **env},
            check=False,
            timeout=60,
        )
        return result, time.monotonic() - started

    def test_helper_exits_on_a_silent_server(self):
        repo = self._repo("main")
        result, seconds = self._index(repo, "--call-timeout", "1", "--deadline", "30", FAKE_SERVER="silent")
        self.assertEqual(result.returncode, 1)
        self.assertLess(seconds, 10)
        self.assertIn("keeps running", result.stdout)

    def test_helper_enforces_the_overall_deadline(self):
        repo = self._repo("main")
        result, seconds = self._index(repo, "--call-timeout", "5", "--deadline", "3", FAKE_SERVER="running")
        self.assertEqual(result.returncode, 1)
        self.assertLess(seconds, 12)
        self.assertIn("deadline", result.stdout)

    def test_helper_ends_on_a_refused_or_unknown_job(self):
        for server in ("refuse", "vanish"):
            with self.subTest(server=server):
                repo = self._repo(server)
                result, seconds = self._index(repo, "--call-timeout", "5", "--deadline", "30", FAKE_SERVER=server)
                self.assertEqual(result.returncode, 1)
                self.assertLess(seconds, 8)
                self.assertIn("job limit reached", result.stdout)
                self.assertEqual(self._inflight()[str(repo)]["state"], "refused")

    def test_index_helpers_hold_one_slot(self):
        first, second = self._repo("first"), self._repo("second")
        holder = subprocess.Popen(
            [sys.executable, "-I", str(SCRIPT), "index", "--root", str(first), "--call-timeout", "20", "--deadline", "20"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=self.env,
        )
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        self.assertTrue(wait_for(lambda: {"cwd": str(first)} in self._calls(), 10))
        result, _ = self._index(second, "--deadline", "2")
        self.assertEqual(result.returncode, 1)
        self.assertIn("slot", result.stdout)
        self.assertNotIn({"cwd": str(second)}, self._calls())

    def _supervise(self, *args: str, **env: str) -> tuple[subprocess.CompletedProcess, float]:
        self.logs["server"].unlink(missing_ok=True)
        started = time.monotonic()
        result = subprocess.run(
            [sys.executable, "-I", str(SCRIPT), "supervise", *args],
            capture_output=True, text=True, env={**self.env, **env}, check=False, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result, time.monotonic() - started

    def test_supervisor_starts_a_daemon_only_when_none_or_unknown_runs(self):
        for daemon, starts in (("none", 1), ("other", 1), ("session", 0), ("permanent", 0)):
            with self.subTest(daemon=daemon):
                self._supervise("--rounds", "1", FAKE_DAEMON=daemon)
                self.assertEqual(self._calls().count({"daemon": "start"}), starts)

    def test_supervisor_backs_off_only_failing_starts(self):
        result, seconds = self._supervise("--rounds", "8", "--pause", "0.2", FAKE_DAEMON="none")
        self.assertLess(seconds, 8 * 0.2 + 4)
        self.assertEqual(result.stdout.splitlines(), ["graph: supervise: daemon none"])
        self.assertIn(self._calls().count({"daemon": "start"}), range(3, 8))

    def test_supervisor_takes_over_within_one_round_after_the_session_daemon_ends(self):
        state, output = self.tmp / "daemon-state", self.tmp / "supervise.log"
        state.write_text("session", encoding="utf-8")
        with open(output, "w", encoding="utf-8") as log:
            supervisor = subprocess.Popen(
                [sys.executable, "-I", str(SCRIPT), "supervise", "--pause", "0.5"],
                stdout=log, env={**self.env, "FAKE_DAEMON_FILE": str(state)},
            )
        self.addCleanup(supervisor.wait)
        self.addCleanup(supervisor.kill)
        self.assertTrue(wait_for(lambda: lines(output) == ["graph: supervise: daemon session-managed"], 10), lines(output))
        state.write_text("none", encoding="utf-8")
        ended = time.monotonic()
        self.assertTrue(wait_for(lambda: state.read_text(encoding="utf-8") == "permanent", 10))
        self.assertLess(time.monotonic() - ended, 1.5)
        expected = ["graph: supervise: daemon session-managed", "graph: supervise: daemon permanent"]
        self.assertTrue(wait_for(lambda: lines(output) == expected, 5), lines(output))


class TestCodeGraphPipeline(CodeGraphCase):
    def _pipeline(self, repo: Path, kind: str, **env: str) -> None:
        env = {"FAKE_SERVER": "serve", "FAKE_PROJECT": load_graph().project_name(str(repo)), **env}
        started = time.monotonic()
        self._hook("s1", repo, **env)
        self.assertLess(time.monotonic() - started, 10)
        graph = self.cache / f"{env['FAKE_PROJECT']}.db"
        log = self._log(repo, ".index.log")
        self.assertTrue(wait_for(graph.exists), lines(log))
        self.assertTrue(wait_for(lambda: any(line.endswith(" succeeded") for line in lines(log)), 15), lines(log))
        self.assertEqual([line.split()[:2] for line in lines(self._log(repo))], [["graph:", kind]])
        calls = self._calls()
        self.assertEqual(calls[0], {"cwd": str(repo)})
        self.assertEqual([call["method"] for call in calls[1:3]], ["initialize", "notifications/initialized"])
        tools = [call["arguments"] for call in calls if call.get("method") == "tools/call"]
        self.assertEqual(tools[0], {"repo_path": str(repo), "async": True, "mode": "full"})
        self.assertEqual(tools[-1], {"repo_path": str(repo), "status": True})
        self.assertTrue(all(call.get("name") == "index_repository" for call in calls if call.get("method") == "tools/call"))
        self.assertTrue(wait_for(lambda: str(repo) not in self._inflight(), 10))

    def test_small_root_hook_helper_server(self):
        repo = self._repo("main")
        self._pipeline(repo, "spawn")
        self.assertEqual(lines(self.logs["queue"]), [])

    def test_large_root_hook_queue_helper_server(self):
        repo = self._repo("big", files=6)
        self._pipeline(repo, "queue", FAKE_QUEUE_RUN="1")
        self.assertEqual(len(self._queue_calls()), 1)


if __name__ == "__main__":
    unittest.main()
