"""Exercise quality_check.py: the installed quality binary by absolute path, a missing or failing one never a pass."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "skills" / "kvb-code-clean" / "scripts" / "quality_check.py"
STUB = """#!{python}
import json
import os
import sys
from pathlib import Path

Path({log!r}).write_text(json.dumps({{"argv": sys.argv[1:], "cwd": os.getcwd()}}), encoding="utf-8")
print({stdout!r})
sys.exit({code})
"""
NO_PASS = "; a missing or failing quality is no pass\n"


class TestQualityCheck(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.home = self.tmp / "home"
        self.repo = self.tmp / "repo"
        self.path_bin = self.tmp / "path-bin"
        for folder in (self.home, self.repo, self.path_bin):
            folder.mkdir()
        self.binary = self.home / ".nix-profile" / "bin" / "quality"
        self.log = self.tmp / "quality.argv"
        self.env = {"HOME": str(self.home), "PATH": str(self.path_bin)}

    def _stub(self, path: Path, code: int, stdout: str, mode: int) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(STUB.format(python=sys.executable, log=str(self.log), stdout=stdout, code=code), encoding="utf-8")
        path.chmod(mode)

    def _run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args], env=self.env, capture_output=True, text=True, check=False
        )

    def _seen(self) -> dict:
        return json.loads(self.log.read_text(encoding="utf-8"))

    def test_present_and_clean_passes_with_quality_output(self):
        self._stub(self.binary, 0, "quality: 0 finding(s)", 0o755)
        result = self._run("--repo", str(self.repo), "--staged")
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "quality: 0 finding(s)\n", ""))
        self.assertEqual(self._seen(), {"argv": ["check", "--staged"], "cwd": str(self.repo)})

    def test_present_with_a_finding_exits_1(self):
        finding = '[{"rule": "coding.unused-import"}]'
        self._stub(self.binary, 1, finding, 0o755)
        result = self._run("--repo", str(self.repo), "--base", "origin/main", "--json")
        self.assertEqual((result.returncode, result.stdout, result.stderr), (1, finding + "\n", ""))
        self.assertEqual(self._seen()["argv"], ["check", "--base", "origin/main", "--json"])

    def test_quality_gets_the_worker_count_of_the_queue_hold_it_runs_in_and_none_outside_one(self):
        self._stub(self.binary, 0, "quality: 0 finding(s)", 0o755)
        job, workers, plain = {"KVB_QUEUE_JOB": "test-1"}, {"INFINITO_WORKER_CPU": "4"}, self.env
        for held, threads in (({}, []), (job, []), (workers, []), ({**job, **workers}, ["--threads", "4"])):
            with self.subTest(held=held):
                self.env = {**plain, **held}
                self.assertEqual(self._run("--repo", str(self.repo), "--staged").returncode, 0)
                self.assertEqual(self._seen()["argv"], ["check", "--staged", *threads])

    def test_a_workflow_that_pins_another_version_is_named_and_the_same_one_is_not(self):
        self._stub(self.binary, 0, "quality 1.7.0", 0o755)
        workflow = self.repo / ".github" / "workflows" / "ci.yml"
        workflow.parent.mkdir(parents=True)
        for version, named in (("1.6.0", True), ("1.7.0", False)):
            with self.subTest(version=version):
                workflow.write_text(f"    uses: infinito-nexus/quality/.github/workflows/quality.yml@{'a' * 40} # v{version}\n", encoding="utf-8")
                result = self._run("--repo", str(self.repo), "--staged")
                self.assertEqual((result.returncode, f"with quality {version}," in result.stderr), (0, named))
                self.assertEqual(self._seen()["argv"], ["check", "--staged"])

    def test_missing_binary_fails(self):
        result = self._run("--repo", str(self.repo), "--staged")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stderr, f"quality_check: {self.binary} is missing; install it with "
                         f"`nix profile install github:infinito-nexus/quality/<release-tag>`{NO_PASS}")

    def test_a_quality_on_path_is_never_used(self):
        self._stub(self.path_bin / "quality", 0, "quality: 0 finding(s)", 0o755)
        result = self._run("--repo", str(self.repo), "--staged")
        self.assertEqual(result.returncode, 2)
        self.assertIn(f"{self.binary} is missing", result.stderr)
        self.assertFalse(self.log.exists())

    def test_not_executable_binary_fails(self):
        self._stub(self.binary, 0, "quality: 0 finding(s)", 0o644)
        result = self._run("--repo", str(self.repo), "--staged")
        self.assertEqual(result.returncode, 2)
        self.assertTrue(result.stderr.startswith(f"quality_check: {self.binary} is not executable"), result.stderr)
        self.assertFalse(self.log.exists())

    def test_a_directory_in_its_place_fails(self):
        self.binary.mkdir(parents=True)
        result = self._run("--repo", str(self.repo), "--staged")
        self.assertEqual(result.returncode, 2)
        self.assertIn(f"{self.binary} is missing", result.stderr)

    def test_failing_binary_fails(self):
        for code in (2, 3, 127):
            with self.subTest(code=code):
                self._stub(self.binary, code, "", 0o755)
                result = self._run("--repo", str(self.repo), "--staged")
                self.assertEqual(result.returncode, 2)
                self.assertTrue(result.stderr.endswith(f"{self.binary} exited {code}{NO_PASS}"), result.stderr)

    def test_unstartable_binary_fails(self):
        self.binary.parent.mkdir(parents=True)
        self.binary.write_text("#!/nonexistent/interpreter\n", encoding="utf-8")
        self.binary.chmod(0o755)
        result = self._run("--repo", str(self.repo), "--staged")
        self.assertEqual(result.returncode, 2)
        self.assertIn(f"{self.binary} did not start", result.stderr)

    def test_home_unset_or_relative_fails(self):
        self._stub(self.binary, 0, "", 0o755)
        for env in ({"PATH": str(self.path_bin)}, {"PATH": str(self.path_bin), "HOME": "home"}):
            with self.subTest(env=env):
                self.env = env
                result = self._run("--repo", str(self.repo), "--staged")
                self.assertEqual(result.returncode, 2)
                self.assertIn("HOME", result.stderr)
        self.assertFalse(self.log.exists())

    def test_usage_errors(self):
        self._stub(self.binary, 0, "", 0o755)
        for args in (
            ("--repo", str(self.repo)),
            ("--repo", str(self.repo), "--staged", "--base", "main"),
            ("--staged",),
            ("--repo", str(self.tmp / "absent"), "--staged"),
        ):
            with self.subTest(args=args):
                self.assertEqual(self._run(*args).returncode, 2)
        self.assertFalse(self.log.exists())


if __name__ == "__main__":
    unittest.main()
