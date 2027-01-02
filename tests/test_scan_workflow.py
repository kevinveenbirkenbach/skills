"""The script review on GitHub tells the public nothing but green or red and proves which code ran."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml
from hub_support import openssl
from review_support import script

ROOT = Path(__file__).resolve().parents[1]
GITHUB = ROOT / ".github"
SECRET = "app.py:3 a finding nobody may read"
FLAKE = f"github:infinito-nexus/quality/{'2' * 40}"
SCAN = f"""#!/bin/sh
case "$1" in
  */answer.py) echo "$PATH" > "$SEEN"; echo "{SECRET}"; echo "{SECRET}" >&2; exit "$FAKE_EXIT" ;;
esac
/bin/mkdir -p "$4/bin"
printf '#!/bin/sh\\n' > "$4/bin/pip"
/bin/chmod +x "$4/bin/pip"
"""


class TestScanWorkflow(unittest.TestCase):
    def setUp(self):
        self.workflow = yaml.safe_load((GITHUB / "workflows" / "scan.yml").read_text(encoding="utf-8"))
        [self.job] = self.workflow["jobs"].values()

    def test_the_job_may_only_read_and_keeps_no_sign_in(self):
        self.assertIn("permissions", self.workflow, "without them the job gets the ones of the repository")
        granted = [level for place in (self.workflow, self.job) if "permissions" in place for level in place["permissions"].values()]
        self.assertLessEqual(set(granted), {"read", "none"})
        checkouts = [step["with"] for step in self.job["steps"] if step.get("uses", "").startswith("actions/checkout@")]
        self.assertTrue(checkouts)
        self.assertFalse(any(given["persist-credentials"] for given in checkouts))
        self.assertNotIn("secrets.", (GITHUB / "workflows" / "scan.yml").read_text(encoding="utf-8"))

    def test_only_a_push_or_a_start_without_inputs_runs_it_as_both_take_the_workflow_of_the_branch(self):
        self.assertIn("push", self.workflow[True])
        self.assertFalse([event for event in self.workflow[True] if event.startswith(("pull_request", "workflow_run", "workflow_call", "issue", "repository_dispatch"))])
        self.assertFalse(self.workflow[True]["workflow_dispatch"])

    def test_no_step_builds_its_command_from_the_event(self):
        ran = [step["run"] for step in self.job["steps"] if "run" in step]
        self.assertTrue(ran)
        self.assertEqual([text for text in ran if "${{" in text], [])

    def test_the_laptop_leaves_the_scan_only_to_branches_it_runs_for(self):
        run_for = {name.removesuffix("**") for name in self.workflow[True]["push"]["branches"]}
        self.assertEqual(set(script("review_answer").SCANNED) - run_for, set())

    def test_the_launcher_gives_the_scanner_the_cap_it_is_asked_for(self):
        with tempfile.TemporaryDirectory() as name:
            core = Path(name) / "medusa/core"
            core.mkdir(parents=True)
            (core / "parallel.py").write_text("PER_SCANNER_TIMEOUT = 60\n", encoding="utf-8")
            (core.parent / "cli.py").write_text("from medusa.core import parallel\n\n\ndef main():\n    print(parallel.PER_SCANNER_TIMEOUT)\n    return 3\n", encoding="utf-8")
            env = {**os.environ, "PYTHONPATH": name, "MEDUSA_SCANNER_TIMEOUT": "600"}
            done = subprocess.run([sys.executable, str(GITHUB / "scripts/launch.py")], env=env, capture_output=True, text=True, check=False)
        self.assertEqual((done.stdout, done.returncode), ("600\n", 3), done.stderr)

    def scan(self, code: str) -> subprocess.CompletedProcess:
        """Returns:
            The run of scan.sh with programs that say a finding aloud.
        """
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        for folder in ("bin", "runner"):
            (base / folder).mkdir()
        for path in (".github/scripts/launch.py", "skills/kvb-check-security/scripts/answer.py"):
            (base / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / path, base / path)
        (base / "skills/kvb-check-security/scripts/cloud").mkdir()
        (base / "skills/kvb-check-security/scripts/cloud/quality.txt").write_text(f"{FLAKE}\n", encoding="utf-8")
        openssl(["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=test", "-keyout", str(base / "key.pem"), "-out", str(base / ".github/script-review.pem")], b"")
        (base / "skills/more.py").write_text("raise SystemExit(9)\n", encoding="utf-8")
        for name, text in (("python3", SCAN), ("nix", '#!/bin/sh\necho "$@" >> "$SEEN.nix"\n'), ("git", "#!/bin/sh\necho HEAD\n"), ("docker", "#!/bin/sh\n"), ("openssl", f'#!/bin/sh\nexec {shlex.quote(shutil.which("openssl"))} "$@"\n')):
            (base / "bin" / name).write_text(text, encoding="utf-8")
            (base / "bin" / name).chmod(0o755)
        env = {"PATH": f"{base / 'bin'}:{os.environ['PATH']}", "RUNNER_TEMP": str(base / "runner"), "DEFAULT": "main", "FAKE_EXIT": code, "SEEN": str(base / "seen")}
        self.base = base
        return subprocess.run(["bash", str(GITHUB / "scripts" / "scan.sh")], cwd=base, env=env, capture_output=True, text=True, check=False)

    def test_the_scan_builds_its_programs_from_the_commit_beside_the_scanner(self):
        self.scan("0")
        asked = (self.base / "seen.nix").read_text(encoding="utf-8").splitlines()
        self.assertEqual([line for line in asked if FLAKE not in line], [])
        self.assertTrue(asked)

    def test_the_log_never_holds_what_the_scan_said(self):
        for code in ("0", "1"):
            with self.subTest(code=code):
                done = self.scan(code)
                self.assertEqual(str(done.returncode), code, done.stderr)
                self.assertNotIn(SECRET, done.stdout + done.stderr)

    def test_a_scan_that_broke_off_locks_its_log_for_the_laptop_in_whole_mebibytes(self):
        self.scan("0")
        self.assertFalse((self.base / "runner/script-review-log.cms").exists())
        self.scan("1")
        locked = self.base / "runner/script-review-log.cms"
        self.assertNotIn(SECRET.encode(), locked.read_bytes())
        told = openssl(["cms", "-decrypt", "-binary", "-inform", "DER", "-recip", str(self.base / ".github/script-review.pem"), "-inkey", str(self.base / "key.pem"), "-in", str(locked)], b"")
        self.assertEqual((told.rstrip(b"\0\n").decode().splitlines(), len(told) % (1 << 20)), ([SECRET, SECRET], 0))

    def test_the_scan_sees_only_its_own_programs_and_no_other_code_of_the_commit(self):
        self.scan("0")
        work = self.base / "runner/script-review"
        self.assertEqual((self.base / "seen").read_text(encoding="utf-8").strip(), str(work / "programs"))
        self.assertEqual([path.name for path in work.rglob("more.py")], [])
        self.assertEqual((work / "programs/medusa").read_text(encoding="utf-8").splitlines()[0], f"#!{work}/scanner/bin/python -I")


if __name__ == "__main__":
    unittest.main()
