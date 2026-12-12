from __future__ import annotations

import importlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

importlib.import_module("hub_support")

register = importlib.import_module("kvb_orchestrator.register")
REPO_ROOT = Path(__file__).resolve().parents[1]
TEND = REPO_ROOT / "skills" / "kvb-ci-tend" / "scripts" / "tend.py"
FAKE_GH = f"""#!{sys.executable}
import json, sys
argv = sys.argv[1:]
if argv[:2] == ["issue", "list"]:
    print(json.dumps([{{"number": 5, "title": "leaky issue title"}}]))
elif argv[:2] == ["api", "-i"] and "/issues?" in argv[-1] and not any(a.startswith("If-None-Match") for a in argv):
    sys.stdout.write('HTTP/2.0 200 OK\\r\\nEtag: "e1"\\r\\n\\r\\n[]')
elif argv[:2] == ["api", "-i"]:
    sys.stdout.write("HTTP/2.0 304 Not Modified\\r\\n\\r\\n")
else:
    sys.exit(1)
"""


class TestTendPass(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.council = base / "council"
        bin_dir = base / "bin"
        bin_dir.mkdir()
        gh = bin_dir / "gh"
        gh.write_text(FAKE_GH, encoding="utf-8")
        gh.chmod(0o755)
        self.env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(base), "AGENTS_COUNCIL_ROOT": str(self.council)}

    def tend(self, *args: str) -> subprocess.CompletedProcess:
        done = subprocess.run([sys.executable, str(TEND), *args], capture_output=True, text=True, env=self.env, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done

    def calls(self) -> list[dict]:
        news = self.council / "news.jsonl"
        rows = [json.loads(line) for line in news.read_text(encoding="utf-8").splitlines()] if news.exists() else []
        return [row for row in rows if row["class"] == "call"]

    def row(self) -> dict:
        return json.loads((self.council / "rasci.json").read_text(encoding="utf-8"))["tend/o/r"]

    def test_a_pass_against_a_fake_github_calls_the_owner_and_an_unacked_call_marks_the_card(self):
        self.tend("add", "o/r", "--owner", "Skills")
        self.tend("poll")
        calls = self.calls()
        self.assertEqual(len(calls), 1)
        self.assertEqual((calls[0]["from"], calls[0]["to"]), ("kvb-ci-tend", ["Skills"]))
        self.assertIn("kvb-ci-tend-issues", calls[0]["text"])
        self.assertNotIn("leaky", calls[0]["text"])
        self.assertEqual(self.row()["status"], "running")

        self.tend("poll")
        self.assertEqual(len(self.calls()), 1)

        sent_path = self.council / "tend" / "sent.json"
        sent = json.loads(sent_path.read_text(encoding="utf-8"))
        for entry in sent.values():
            entry["at"] -= 1800
        sent_path.write_text(json.dumps(sent), encoding="utf-8")
        self.tend("poll")
        self.assertEqual(len(self.calls()), 2)
        self.assertEqual(self.row()["status"], "blocked")
        card = register.register_row("tend/o/r", self.row())
        self.assertEqual(card["status"], "blocked")
        self.assertTrue(card["why"].startswith("agent not listening: Skills"), card)
        self.assertIn("agent not listening", self.tend("list").stdout)


if __name__ == "__main__":
    unittest.main()
