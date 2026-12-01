"""Parse the quality workflow: Quality's reusable workflow, pinned to a release commit, gates every pull request."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "quality.yml"
USES = re.compile(r"^infinito-nexus/quality/\.github/workflows/quality\.yml@[0-9a-f]{40}$")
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
        if "uses" in job and job["uses"].startswith("infinito-nexus/quality/")
    }


class TestQualityWorkflow(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")
        self.workflow = yaml.safe_load(self.text)

    def test_runs_on_pull_requests_and_main_pushes(self):
        triggers = self.workflow[True]
        self.assertIn("pull_request", triggers)
        self.assertEqual(triggers["push"], {"branches": ["main"]})

    def test_calls_the_reusable_workflow_by_a_full_commit(self):
        calls = jobs_calling_quality(self.text)
        self.assertEqual(list(calls), ["quality"])
        self.assertRegex(calls["quality"], USES)

    def test_the_commit_carries_its_release_tag(self):
        self.assertEqual([m["uses"] for m in PINNED.finditer(self.text)], list(jobs_calling_quality(self.text).values()))

    def test_grants_read_only_contents(self):
        self.assertEqual(self.workflow["permissions"], {"contents": "read"})

    def test_a_branch_or_tag_reference_is_refused(self):
        for reference in ("main", "v1.3.0", "1f3537c"):
            with self.subTest(reference=reference):
                self.assertNotRegex(f"infinito-nexus/quality/.github/workflows/quality.yml@{reference}", USES)
        self.assertEqual(jobs_calling_quality("jobs:\n  test:\n    runs-on: ubuntu-24.04\n"), {})


if __name__ == "__main__":
    unittest.main()
