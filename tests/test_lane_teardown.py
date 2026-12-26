from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "skills" / "kvb-org-parallel" / "scripts"
LANES_PY = SCRIPTS / "lanes.py"
BRIEF_PY = SCRIPTS / "brief.py"
RASCI_PY = REPO_ROOT / "skills" / "kvb-org-rasci" / "scripts" / "rasci.py"
TASK = "work/lane-413"
KEPT = 3


class LaneCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.scratch = self.base / "scratchpad"
        self.logs = self.base / "logs"
        self.logs.mkdir()
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.base), "AGENTS_COUNCIL_ROOT": str(self.base / "council")}

    def run_script(self, path: Path, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", str(path), *args], capture_output=True, text=True, env=self.env, cwd=self.base, check=False)

    def briefed_lane(self) -> Path:
        for args in (("set", TASK, "--objective", "Scratch dies at hand-back", "--branch", "lane-413", "--base", "main", "--workdir", str(self.base)),
                     ("kr", TASK, "add", "lane folder gone")):
            done = self.run_script(RASCI_PY, *args)
            self.assertEqual(done.returncode, 0, done.stderr)
        (self.base / "memory").mkdir()
        done = self.run_script(BRIEF_PY, TASK, "--class", "judgement", "--harness", "claude-code", "--repo", "kevinveenbirkenbach/skills", "--commit", "f427a4e",
                               "--files", "tests/test_lane_teardown.py", "--claims", "the lane folder goes", "--memory", str(self.base / "memory"),
                               "--scratch", str(self.scratch), "--logs", str(self.logs))
        self.assertEqual(done.returncode, 0, done.stderr)
        named = [Path(word.rstrip("/,")) for line in done.stdout.splitlines() for word in line.split() if word.startswith(str(self.scratch))]
        self.assertEqual(len(named), 1, done.stdout)
        return named[0]

    def fake_lane(self, lane: Path) -> tuple[Path, Path, Path]:
        (lane / "copy" / "skills").mkdir(parents=True)
        (lane / "copy" / "skills" / "mutant.py").write_text("raise SystemExit(1)\n", encoding="utf-8")
        inner = lane / "runs" / "negative-control.log"
        inner.parent.mkdir()
        inner.write_text("1 failed\n", encoding="utf-8")
        outer = self.logs / "gate-1.log"
        outer.write_text("6 passed\n", encoding="utf-8")
        message = self.base / "handback.txt"
        message.write_text("\n".join([
            "Hand-back:",
            "Verdict: ready, all criteria proven",
            f"Evidence: proven: {outer} shows 6 passed; proven: the negative control in {inner}, 1 failed.",
            "Commands: python3 -m pytest -q tests/test_x.py 2>&1 | tee " + str(outer),
        ]) + "\n", encoding="utf-8")
        return inner, outer, message

    def teardown_lane(self, message: Path, *extra: str) -> subprocess.CompletedProcess:
        return self.run_script(LANES_PY, "teardown", TASK, "--scratch", str(self.scratch), "--logs", str(self.logs), "--message", str(message), *extra)


class TestTeardown(LaneCase):
    def test_after_the_hand_back_the_briefed_lane_folder_is_gone_and_every_cited_log_survives(self):
        lane = self.briefed_lane()
        _, outer, message = self.fake_lane(lane)
        done = self.teardown_lane(message)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse(lane.exists())
        self.assertEqual(outer.read_text(encoding="utf-8"), "6 passed\n")
        copies = [Path(line.split(" -> ")[1]) for line in done.stdout.splitlines() if line.startswith("copied ")]
        self.assertEqual(len(copies), 1, done.stdout)
        self.assertTrue(copies[0].is_relative_to(self.logs))
        self.assertEqual(copies[0].read_text(encoding="utf-8"), "1 failed\n")

    def test_a_lane_whose_background_work_still_runs_keeps_its_folder(self):
        lane = self.briefed_lane()
        inner, _, message = self.fake_lane(lane)
        done = self.teardown_lane(message, "--running")
        self.assertEqual(done.returncode, KEPT, done.stderr)
        self.assertTrue(inner.exists())
        self.assertEqual(list((self.logs).glob("lanes/**/*.log")), [])

    def test_a_log_folder_inside_the_lane_folder_is_refused_and_the_folder_stays(self):
        lane = self.briefed_lane()
        inner, _, message = self.fake_lane(lane)
        done = self.run_script(LANES_PY, "teardown", TASK, "--scratch", str(self.scratch), "--logs", str(lane / "runs"), "--message", str(message))
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertTrue(inner.exists())


if __name__ == "__main__":
    unittest.main()
