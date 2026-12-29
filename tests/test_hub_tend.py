from __future__ import annotations

import importlib
import json
import re
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from stubs import stub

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
ALERTS_GH = f"""#!{sys.executable}
import json, sys
argv = sys.argv[1:]
path = next((word for word in argv if "repos/o/r/" in word), "")
if argv[:2] == ["api", "-i"] and "/code-scanning/" in path:
    sys.stdout.write('HTTP/2.0 404 Not Found\\r\\n\\r\\n{{"message": "no analysis found"}}')
    sys.exit(1)
elif argv[:2] == ["api", "-i"] and ("/secret-scanning/" in path or "/dependabot/" in path):
    sys.stdout.write('HTTP/2.0 200 OK\\r\\nEtag: "a1"\\r\\n\\r\\n[]')
elif argv[:2] == ["api", "-i"]:
    sys.stdout.write("HTTP/2.0 304 Not Modified\\r\\n\\r\\n")
elif path.endswith("/secret-scanning/alerts/9/locations"):
    print(json.dumps({{"path": "config/app.env", "line": 3}}))
elif "/secret-scanning/alerts?" in path:
    print(json.dumps({{"number": 9, "type": "some_token"}}))
else:
    sys.stderr.write("gh: this source just broke (HTTP 502)\\n")
    sys.exit(1)
"""

KILLING_GH = f"""#!{sys.executable}
import os, signal
os.kill(os.getppid(), signal.SIGKILL)
"""


class TestTendPass(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.council = base / "council"
        bin_dir = base / "bin"
        bin_dir.mkdir()
        self.gh = bin_dir / "gh"
        self.gh.write_text(FAKE_GH, encoding="utf-8")
        self.gh.chmod(0o755)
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

    def test_a_pass_writes_through_no_link_an_agent_left(self):
        self.tend("add", "o/r", "--owner", "Skills")
        mine = self.council.parent / "mine"
        mine.write_text("mine", encoding="utf-8")
        for name in ("registry", "etags", "sent"):
            (self.council / "tend" / f"{name}.tmp").symlink_to(mine)
        self.tend("poll")
        self.assertEqual(mine.read_text(encoding="utf-8"), "mine")
        self.assertEqual(len(self.calls()), 1)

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

    def test_a_repository_without_code_scanning_still_reports_its_secret_alert_and_a_source_that_breaks_later_is_printed(self):
        self.gh.write_text(ALERTS_GH, encoding="utf-8")
        self.tend("add", "o/r", "--owner", "Skills")
        done = self.tend("poll")
        self.assertEqual([("kvb-ci-tend-security" in call["text"], "config/app.env" in call["text"]) for call in self.calls()], [(True, False)])
        self.assertIn("o/r code scanning: HTTP 404: no analysis found", done.stderr)
        self.assertIn("this source just broke (HTTP 502)", done.stderr)

    def called(self) -> list[str]:
        return sorted(re.search("kvb-ci-tend-[a-z]+", call["text"])[0] for call in self.calls())

    def test_a_change_whose_poll_failed_once_is_called_on_the_next_pass_whatever_its_source(self):
        stub("skills/tend/flaky-gh.py", self.gh)
        self.tend("add", "o/r", "--owner", "Skills")
        self.tend("poll")
        self.assertEqual(self.called(), ["kvb-ci-tend-prs"])
        for _ in range(2):
            self.tend("poll")
            self.assertEqual(self.called(), ["kvb-ci-tend-issues", *["kvb-ci-tend-prs"] * 2, "kvb-ci-tend-security"])
        findings = json.loads((self.council / "tend" / "sent.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(int(re.search(r"tend: ([0-9]+) new findings? in o/r", call["text"])[1]) for call in self.calls()), [1, 1, 1, 3])
        self.assertEqual({line.split("\t")[0] for line in self.tend("found", "o/r").stdout.splitlines()}, {*findings})
        self.assertEqual((len(findings), [fp for fp, row in findings.items() if row["at"] is None or row["resent"]]), (6, []))

    def test_a_pass_that_is_killed_has_already_sent_what_the_last_one_left(self):
        self.tend("add", "o/r", "--owner", "Skills")
        (self.council / "tend" / "sent.json").write_text(json.dumps({"f1": {"repo": "o/r", "skill": "kvb-ci-tend-prs", "at": None, "resent": False}}), encoding="utf-8")
        self.gh.write_text(KILLING_GH, encoding="utf-8")
        for _ in range(2):
            done = subprocess.run([sys.executable, str(TEND), "poll"], capture_output=True, text=True, env=self.env, check=False)
            self.assertEqual((done.returncode, self.called()), (-signal.SIGKILL, ["kvb-ci-tend-prs"]))

    def test_a_finding_whose_call_failed_is_called_on_every_pass_until_the_radio_takes_it(self):
        self.tend("add", "o/r", "--owner", "Skills")
        lock = self.council / "news.lock"
        lock.symlink_to(self.council / "elsewhere")
        for _ in range(2):
            self.assertIn("the call to Skills failed", self.tend("poll").stderr)
            self.assertEqual(self.called(), [])
        lock.unlink()
        for _ in range(2):
            self.tend("poll")
            self.assertEqual(self.called(), ["kvb-ci-tend-issues"])


if __name__ == "__main__":
    unittest.main()
