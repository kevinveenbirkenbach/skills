from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
TEND = REPO_ROOT / "skills" / "kvb-ci-tend" / "scripts" / "tend.py"
FP = "a1b2c3d4e5f6"


def load():
    spec = importlib.util.spec_from_file_location("tend", TEND)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestRegistry(unittest.TestCase):
    def test_add_list_and_remove_keep_the_registry_and_the_tasks_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"PATH": "/usr/bin:/bin", "HOME": tmp, "AGENTS_COUNCIL_ROOT": str(Path(tmp) / "council")}
            run = lambda *args: subprocess.run([sys.executable, str(TEND), *args], capture_output=True, text=True, env=env, check=False)
            self.assertEqual(run("add", "o/r", "--owner", "Skills").stdout, "tending o/r for Skills\n")
            self.assertEqual(run("list").stdout, "o/r\tSkills\tlistening\n")
            self.assertEqual(json.loads(run("list", "--json").stdout), [{"repo": "o/r", "owner": "Skills", "listening": True}])
            tasks = json.loads((Path(tmp) / "council" / "rasci.json").read_text(encoding="utf-8"))
            self.assertEqual((tasks["tend/o/r"]["title"], tasks["tend/o/r"]["status"]), ("Tend o/r", "running"))
            self.assertEqual(run("add", "not a repo", "--owner", "x").returncode, 2)
            self.assertEqual(run("remove", "o/r").stdout, "no longer tending o/r\n")
            self.assertEqual(run("list").stdout, "\n")
            self.assertEqual(run("remove", "o/r").returncode, 2)


class TestPoll(unittest.TestCase):
    def setUp(self):
        self.tend = load()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.tend.write(self.root / "tend" / "registry.json", {"o/r": {"owner": "Skills", "deaf": False}})
        self.calls, self.marks, self.tracked = [], [], []
        self.answers = {"prs": (200, "e1", [{"number": 7}]), "issues": (304, "", None), "security": (304, "", None)}
        self.findings = [f"{FP}\tcomments-x\tthread bob\t1\tsecret text of the finding"]
        patches = [
            mock.patch.object(self.tend, "conditional", side_effect=lambda repo, path, etag: self.answers[next(area for area, (_, p) in self.tend.AREAS.items() if p == path)]),
            mock.patch.object(self.tend, "track", side_effect=self.fake_track),
            mock.patch.object(self.tend, "call", side_effect=lambda owner, text: self.calls.append((owner, text)) or True),
            mock.patch.object(self.tend, "marked", side_effect=lambda repo, listening, owner: self.marks.append((repo, listening))),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def fake_track(self, argv):
        self.tracked.append(argv)
        return "comments-x\n" if argv[0] == "add" else "\n".join(self.findings)

    def ack(self, fp):
        self.tend.write(self.root / "track" / "acks.json", {fp: {"verdict": "fixed", "ts": 1}})

    def test_all_304_sends_nothing_and_tracks_nothing(self):
        self.answers["prs"] = (304, "", None)
        self.tend.poll(self.root, 1000)
        self.assertEqual((self.calls, self.tracked), ([], []))

    def test_a_new_fingerprint_calls_the_owner_once_with_the_skill_and_no_finding_text(self):
        self.tend.poll(self.root, 1000)
        self.assertEqual(self.tracked, [["add", "comments", "o/r", "7"], ["poll", "comments-x"]])
        self.assertEqual(len(self.calls), 1)
        owner, text = self.calls[0]
        self.assertEqual(owner, "Skills")
        self.assertIn(FP, text)
        self.assertIn("kvb-ci-tend-prs", text)
        self.assertNotIn("secret text", text)
        self.tend.poll(self.root, 1100)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.tend.read(self.root / "tend" / "etags.json"), {"o/r prs": "e1"})

    def test_an_acked_fingerprint_never_sends(self):
        self.ack(FP)
        self.tend.poll(self.root, 1000)
        self.assertEqual(self.calls, [])

    def test_no_ack_within_30_minutes_resends_once_marks_not_listening_and_the_ack_clears_it(self):
        self.tend.poll(self.root, 1000)
        self.findings = []
        self.tend.poll(self.root, 1000 + self.tend.RESEND - 1)
        self.assertEqual((len(self.calls), self.marks), (1, []))
        self.tend.poll(self.root, 1000 + self.tend.RESEND)
        self.assertEqual((len(self.calls), self.marks), (2, [("o/r", False)]))
        self.tend.poll(self.root, 1000 + 3 * self.tend.RESEND)
        self.assertEqual(len(self.calls), 2)
        self.ack(FP)
        self.tend.poll(self.root, 1000 + 4 * self.tend.RESEND)
        self.assertEqual(self.marks, [("o/r", False), ("o/r", True)])
        self.assertEqual(self.tend.read(self.root / "tend" / "sent.json"), {})


class TestConditional(unittest.TestCase):
    def test_the_etag_travels_as_if_none_match_and_the_answer_parses(self):
        tend = load()
        answer = "HTTP/2.0 200 OK\r\nEtag: W/\"abc\"\r\n\r\n[{\"number\": 3}]"
        with mock.patch.object(tend.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, answer, "")) as ran:
            self.assertEqual(tend.conditional("o/r", "pulls", "W/\"old\""), (200, "W/\"abc\"", [{"number": 3}]))
        self.assertEqual(ran.call_args[0][0], ["gh", "api", "-i", "-H", "If-None-Match: W/\"old\"", "repos/o/r/pulls"])
        with mock.patch.object(tend.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "HTTP/2.0 304 Not Modified\r\n\r\n", "")):
            self.assertEqual(tend.conditional("o/r", "pulls", "x"), (304, "", None))
        self.assertTrue(os.access(TEND, os.X_OK))


if __name__ == "__main__":
    unittest.main()
