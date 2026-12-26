from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ISSUES = REPO_ROOT / "skills" / "kvb-ci-tend-issues" / "scripts" / "tend_issues.py"
TRACK = REPO_ROOT / "skills" / "kvb-ci-observe" / "scripts" / "track.py"
FAKE_GH = f"""#!{sys.executable}
import json, os, sys
argv = sys.argv[1:]
with open(os.environ["GH_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(argv) + "\\n")
if argv[:2] == ["issue", "list"]:
    print(json.dumps([{{"number": 5, "title": "crash on start"}}]))
"""


class TestIssueFlow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        gh = base / "gh"
        gh.write_text(FAKE_GH, encoding="utf-8")
        gh.chmod(0o755)
        self.log = base / "gh.jsonl"
        self.env = {"PATH": f"{base}:/usr/bin:/bin", "HOME": str(base), "AGENTS_COUNCIL_ROOT": str(base / "council"), "GH_LOG": str(self.log)}

    def run_script(self, script: Path, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True, env=self.env, check=False)

    def test_a_fake_issue_reaches_its_comment_label_close_and_ack(self):
        target = self.run_script(TRACK, "add", "issues", "o/r").stdout.strip()
        fp = self.run_script(TRACK, "poll", target).stdout.split("\t", 1)[0]
        done = self.run_script(ISSUES, "settle", "o/r", "5", "--fp", fp, "--outcome", "duplicate", "--evidence", "#3")
        self.assertEqual(done.returncode, 0, done.stderr)
        steps = [json.loads(line)[:2] for line in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(steps[-3:], [["issue", "comment"], ["issue", "edit"], ["issue", "close"]])
        acks = json.loads((Path(self.env["AGENTS_COUNCIL_ROOT"]) / "track" / "acks.json").read_text(encoding="utf-8"))
        self.assertEqual(acks[fp]["verdict"], "duplicate: #3")
        self.assertEqual(self.run_script(TRACK, "poll", target).stdout, "")


if __name__ == "__main__":
    unittest.main()
