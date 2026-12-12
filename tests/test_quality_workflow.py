"""Parse the test workflow: Quality's reusable workflow, pinned to a release commit, gates every push and pull request."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "test.yml"
QUALITY = "infinito-nexus/quality/"
USES = re.compile(rf"^{re.escape(QUALITY)}\.github/workflows/quality\.yml@[0-9a-f]{{40}}$")
PINNED = re.compile(r"^\s*uses: (?P<uses>\S+) # v\d+\.\d+\.\d+$", re.MULTILINE)


def jobs_calling_quality(text: str) -> dict[str, str]:
    """
    Args:
        text: a workflow file.

    Returns:
        Each job whose `uses:` names Quality's reusable workflow, mapped to that reference.
    """
    workflow = yaml.safe_load(text)
    return {
        name: job["uses"]
        for name, job in workflow["jobs"].items()
        if "uses" in job and job["uses"].startswith(QUALITY)
    }


class TestQualityWorkflow(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")
        self.workflow = yaml.safe_load(self.text)

    def test_runs_on_every_push_and_pull_request(self):
        triggers = self.workflow[True]
        self.assertIsNone(triggers["pull_request"])
        self.assertIsNone(triggers["push"])

    def test_the_commit_carries_its_release_tag(self):
        pinned = [m["uses"] for m in PINNED.finditer(self.text) if m["uses"].startswith(QUALITY)]
        self.assertEqual(pinned, list(jobs_calling_quality(self.text).values()))

    def test_a_branch_or_tag_reference_is_refused(self):
        for reference in ("main", "v1.3.0", "1f3537c"):
            with self.subTest(reference=reference):
                self.assertNotRegex(f"infinito-nexus/quality/.github/workflows/quality.yml@{reference}", USES)
        self.assertEqual(jobs_calling_quality("jobs:\n  test:\n    runs-on: ubuntu-24.04\n"), {})


if __name__ == "__main__":
    unittest.main()
