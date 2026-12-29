"""update.sh must reach every locked source and install for Claude Code only."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from stubs import stub

REPO_ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("jq") and shutil.which("bash"), "jq or bash missing")
class TestUpdate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bin = Path(self.tmp.name)
        scripts = self.bin / "repo" / "scripts"
        tools = scripts.with_name("tools")
        self.log = tools / "calls.log"
        stub("install/update-npx.sh", tools / "skills-cli.sh")
        scripts.mkdir()
        self.update = shutil.copy(REPO_ROOT / "scripts" / "update.sh", scripts)
        shutil.copy(REPO_ROOT / "skills-lock.json", scripts.parent)
        for tool in ("jq", "sort"):
            (self.bin / tool).symlink_to(shutil.which(tool))

    def test_every_source_is_updated_for_claude_code_only(self):
        lock = json.loads((REPO_ROOT / "skills-lock.json").read_text(encoding="utf-8"))
        sources = sorted({entry["source"] for entry in lock["skills"].values()})
        subprocess.run(
            ["bash", str(self.update)],
            check=True,
            capture_output=True,
            env={"PATH": f"{self.bin}:/usr/bin:/bin"},
            stdin=subprocess.DEVNULL,
        )
        calls = [c.split() for c in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([c[c.index("add") + 1] for c in calls], sources)
        for call in calls:
            self.assertEqual(call[call.index("--agent") + 1 :], ["claude-code"])


if __name__ == "__main__":
    unittest.main()
