"""The browser jobs of the test workflow together run every spec file, each once."""

from __future__ import annotations

import os
import shlex
import subprocess
import unittest
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "test.yml"


class TestE2eShards(unittest.TestCase):
    def test_the_jobs_of_the_workflow_split_the_spec_files_without_a_gap_or_a_double(self):
        shards = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["e2e"]["strategy"]["matrix"]["shard"]
        parts = [self.specs(f"{shard}/{len(shards)}") for shard in shards]
        self.assertEqual(sorted(spec for part in parts for spec in part), sorted(str(path.relative_to(REPO_ROOT)) for path in (REPO_ROOT / "tests" / "e2e").glob("test_*.py")))
        self.assertLessEqual(max(map(len, parts)) - min(map(len, parts)), 1)

    def test_the_job_over_all_parts_passes_only_when_every_part_passed(self):
        job = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["e2e-all"]
        (step,) = job["steps"]
        for result, passed in (("success", True), ("failure", False), ("cancelled", False), ("skipped", False), ("", False)):
            with self.subTest(result=result):
                ran = subprocess.run(["bash", "-e", "-c", step["run"]], env={"PATH": os.environ["PATH"], "RESULT": result}, timeout=60, check=False)
                self.assertEqual(ran.returncode == 0, passed)

    def specs(self, shard: str) -> list[str]:
        """
        Args:
            shard: n/m, as the workflow hands it to make; ONLY goes along, so the words of the command stay apart.
        """
        shown = subprocess.run(["make", "-n", "--no-print-directory", "-C", str(REPO_ROOT), "e2e", f"SHARD={shard}", "ONLY=home"], capture_output=True, text=True, timeout=60, check=True)
        return [word for word in shlex.split(shown.stdout) if word.startswith("tests/e2e/")]


if __name__ == "__main__":
    unittest.main()
