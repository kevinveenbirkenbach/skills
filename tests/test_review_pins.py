from __future__ import annotations

import base64
import contextlib
import importlib
import io
import json
import subprocess
import sys
import unittest
import unittest.mock
from pathlib import Path

import yaml

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "kvb-code-review" / "scripts"
sys.path.insert(0, str(SCRIPTS))
review_pins = importlib.import_module("review_pins")
USES = f"infinito-nexus/quality/.github/workflows/quality.yml@{'a' * 40}"
TYPES = "{types: [opened, synchronize, reopened, ready_for_review]}"


def workflow(trigger: str, job: str = "", more: str = "") -> str:
    return f"on: {trigger}\njobs:\n  quality:\n    uses: {USES} # v1.7.0\n{job}{more}"


def job(line: str) -> str:
    return f"    {line}\n"


class TestChecksAll(unittest.TestCase):
    def test_a_workflow_that_runs_quality_on_every_pull_request_counts(self):
        for text in (
            workflow("pull_request"), workflow("[push, pull_request]"), workflow("{pull_request: , push: {branches: [main]}}"),
            workflow(f"{{pull_request: {TYPES}}}", job("if: github.event.pull_request.draft != true")),
            workflow("pull_request", job("if: github.event_name == 'pull_request' || github.ref == 'refs/heads/main'")),
            workflow("pull_request", job("needs: lint"), "  lint:\n    runs-on: ubuntu-latest\n"),
        ):
            with self.subTest(text=text):
                self.assertTrue(review_pins.checks_all(yaml.safe_load(text)))

    def test_a_workflow_that_leaves_a_pull_request_out_does_not(self):
        for text in (
            workflow("push"), workflow("{pull_request: {branches: [main]}}"), workflow("{pull_request: {paths: ['**.py']}}"),
            workflow("{pull_request: {types: [opened]}}"),
            workflow("pull_request", job("if: github.event.pull_request.draft != true")),
            workflow("pull_request", job("if: false")), workflow("pull_request", job("with: {base-ref: HEAD}")),
            workflow("pull_request", job("needs: [lint]"), "  lint:\n    if: github.actor == 'one'\n    runs-on: ubuntu-latest\n"),
            workflow("pull_request").replace("a" * 40, "v1.7.0"), workflow("pull_request").replace("quality.yml", "tool.yml"),
            "on: pull_request\n", "[]\n",
        ):
            with self.subTest(text=text):
                self.assertFalse(review_pins.checks_all(yaml.safe_load(text)))


class TestList(unittest.TestCase):
    def ran(self, text: str) -> tuple[int, str, str]:
        answers = {
            "repos/some/one/contents/.github/workflows": [{"type": "file", "name": "ci.yml", "path": ".github/workflows/ci.yml", "sha": "b10b"}],
            "repos/some/one/git/blobs/b10b": {"content": base64.b64encode(text.encode()).decode()},
        }
        out, err = io.StringIO(), io.StringIO()
        with unittest.mock.patch.object(review_pins, "asked", answers.__getitem__), unittest.mock.patch.object(sys, "argv", ["review_pins.py", "some/one"]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = review_pins.main()
        return code, out.getvalue(), err.getvalue()

    def test_the_list_names_the_workflow_by_its_blob(self):
        code, out, _ = self.ran(workflow("pull_request"))
        self.assertEqual((code, json.loads(out)), (0, {"github.com/some/one": {".github/workflows/ci.yml": "b10b"}}))

    def test_a_repository_without_such_a_workflow_is_named_and_left_out(self):
        code, out, err = self.ran(workflow("push"))
        self.assertEqual((code, json.loads(out)), (1, {}))
        self.assertIn("some/one", err)

    def test_a_repository_without_workflows_is_left_out_and_an_answer_that_fails_stops_everything(self):
        for said, code in (("gh: Not Found (HTTP 404)", 1), ("gh: Bad Gateway (HTTP 502)", 2), (None, 2)):
            answer = {"side_effect": FileNotFoundError("gh")} if said is None else {"return_value": subprocess.CompletedProcess([], 1, "", said)}
            with self.subTest(said=said), unittest.mock.patch.object(review_pins.subprocess, "run", **answer), unittest.mock.patch.object(sys, "argv", ["review_pins.py", "some/one"]), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(review_pins.main(), code)


if __name__ == "__main__":
    unittest.main()
