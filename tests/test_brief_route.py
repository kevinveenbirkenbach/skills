from __future__ import annotations

import subprocess
import sys
import unittest

from test_brief import FILES, READS_ENV, REPO, ROUTE_PY, TASK, BriefCase


class TestBriefRoute(BriefCase):
    def resolved(self, harness: str) -> subprocess.CompletedProcess:
        argv = ["resolve", "judgement", "--harness", harness, "--package", TASK, "--files", *FILES, "--branch", "feature/brief-lane"]
        return subprocess.run([sys.executable, "-I", str(ROUTE_PY), *argv], capture_output=True, text=True, env=self.env(self.host), cwd=self.host, check=False)

    def test_the_brief_carries_the_lines_the_spawns_own_route_py_resolve_prints(self):
        spawn = self.resolved("claude-code")
        self.assertEqual(spawn.returncode, 0, spawn.stderr)
        wanted = spawn.stdout.splitlines()[:-2]
        done = self.brief(self.host, READS_ENV)
        self.assertEqual(done.returncode, 0, done.stderr)
        lines = done.stdout.splitlines()
        self.assertTrue(any(lines[at : at + len(wanted)] == wanted for at in range(len(lines))), (wanted, lines[:12]))
        self.assertIn("where: local", wanted)

    def test_a_cloud_lane_that_stays_local_names_the_rule_and_a_local_lane_says_nothing(self):
        done = self.brief(self.host, READS_ENV)
        self.assertEqual((done.returncode, done.stderr), (0, f"brief: the cloud lane {TASK} stays local: rule branch; run it here\n"))
        local = self.run_brief(self.host, TASK, "--class", "judgement", "--harness", "claude-code", "--repo", REPO, "--commit", "fd7837f", "--files", *FILES, "--claims", "c",
                               "--memory", str(self.host / "memory"), "--scratch", str(self.host / "scratch"), "--logs", str(self.host / "logs"))
        self.assertEqual((local.returncode, local.stderr), (0, ""))

    def test_an_unknown_harness_is_refused_by_the_brief_with_route_pys_own_words(self):
        done = self.run_brief(self.host, TASK, "--class", "judgement", "--harness", "nope", "--repo", REPO, "--commit", "fd7837f", "--files", *FILES, "--claims", "c", "--memory", str(self.host / "memory"))
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertIn("route.py resolve judgement --harness nope: unknown harness", done.stderr)

    def test_a_brief_without_a_harness_is_a_usage_error(self):
        done = self.run_brief(self.host, TASK, "--class", "judgement", "--repo", REPO, "--commit", "fd7837f", "--files", *FILES, "--claims", "c", "--memory", str(self.host / "memory"))
        self.assertEqual(done.returncode, 2)
        self.assertIn("--harness", done.stderr)


if __name__ == "__main__":
    unittest.main()
