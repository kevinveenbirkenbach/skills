from __future__ import annotations

import json
import string
import subprocess
import sys
import unittest

from _operator_support import LONG_CALLS, OPERATOR, REPO_ROOT, RUN_SECONDS, OperatorCase
from radio_support import unframed
from stubs import stub


class TestOperator(OperatorCase):
    def test_failed_stops_only_the_row_the_hub_ran_and_tells_the_adder(self):
        work = self.base / "work"
        work.mkdir()
        self._add("break", work, "false", "r", "manual")
        self._add("moved", work, "true", "r", "manual")
        shown = ("--command", "false", "--dir", str(work))
        result = self._as(None, "failed", "break", "--why", "exit 3", "--where", "the console\nof hub job 7", *shown)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f"failed operator/break: exit 3; listed as FAILED until added again or dismissed, the error went to One queued as a call; {self.WAKE}\n")
        for args in (("--command", "true", "--dir", str(self.base)), ("--command", "echo evil", "--dir", str(work))):
            with self.subTest(args=args):
                stale = self._as(None, "failed", "moved", "--why", "exit 1", *args)
                self.assertIn("it changed or closed meanwhile and stays as it is", stale.stdout)
        register = self._register()
        self.assertEqual((register["operator/break"]["status"], register["operator/break"]["failed"]), ("stopped", {"why": "exit 3", "where": "the console of hub job 7"}))
        self.assertEqual((register["operator/moved"]["status"], "failed" in register["operator/moved"]), ("queued", False))
        self.assertEqual(self._messages(), [("call", "Operator", ["One"], (
            f"Operator ran operator/break (false in {work}); it failed with exit 3 and stays listed as FAILED. "
            "Its output stays with the operator: the console of hub job 7. Find the cause, then queue the corrected command with operator.py add break, or drop the step with operator.py dismiss break."
        ))])
        again = self._as(None, "failed", "break", "--why", "exit 3", *shown)
        self.assertIn("it changed or closed meanwhile and stays as it is", again.stdout)
        self.assertEqual(len(self._messages()), 1)
        for args in (("failed", "missing", "--why", "exit 1", *shown), ("failed", "break", "--why", " ", *shown), ("failed", "break", "--why", "exit 1")):
            with self.subTest(args=args):
                self.assertEqual(self._as(None, *args).returncode, 2)

    def test_ran_in_the_hub_container_closes_whatever_the_check_and_reaches_the_pinned_session_and_the_stored_name(self):
        stub("exit/0.sh", self.bin / "kvb-host-only-tool")
        self._add("go", self.base, "true", "r", "manual")
        self._add("inst", self.base, "true", "r", "binary:kvb-host-only-tool")
        self._add("other", self.base, "true", "r", "manual")
        radio = REPO_ROOT / "skills" / "kvb-org-radio" / "scripts" / "radio.py"
        chosen = subprocess.run([sys.executable, str(radio), "feedback", "set", "call"], capture_output=True, text=True, env=self.env, check=False, timeout=RUN_SECONDS)
        self.assertEqual(chosen.returncode, 0, chosen.stderr)
        self._session("s1", "Uno")
        hub_home = self.base / "hub-home"
        hub_home.mkdir()
        self._feedback_settings(LONG_CALLS)
        hub = {"PATH": "/usr/bin:/bin", "HOME": str(hub_home), "AGENTS_COUNCIL_ROOT": str(self.root)}

        def ran(*args: str) -> str:
            result = subprocess.run([sys.executable, str(OPERATOR), "ran", *args], capture_output=True, text=True, env=hub, cwd=self.tmp.name, check=False, timeout=RUN_SECONDS)
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout

        shown = ("--command", "true", "--dir", str(self.base))
        wake = "wake: SendMessage to One (session s1)"
        self.assertEqual(ran("go", *shown), f"done operator/go; the result went to One queued as a call; {wake}\n")
        self.assertEqual(ran("inst", *shown), f"done operator/inst; the result went to One queued as a call; {wake}\n")
        self.assertEqual(ran("other", "--command", "true", "--dir", str(hub_home)), "ran operator/other; it changed or closed meanwhile and stays as it is\n")
        self.assertEqual(self._open(), ["operator/other"])
        self.assertEqual(self._messages(), [
            ("call", "Operator", ["One"], "Operator ran operator/go: done, exit 0"),
            ("call", "Operator", ["One"], "Operator ran operator/inst: done, exit 0"),
        ])
        rows = [json.loads(line) for line in (self.root / "news.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([row["to_sessions"] for row in rows], [["s1"], ["s1"]])
        self._session("s2", "One")
        self._session("s3", "Uno")
        expected = ["Operator to One: Operator ran operator/go: done, exit 0", "Operator to One: Operator ran operator/inst: done, exit 0"]
        for sid, seen in (("s1", expected), ("s2", expected), ("s3", [])):
            with self.subTest(sid=sid):
                read = subprocess.run([sys.executable, str(radio), "show"], capture_output=True, text=True, env={**self.env, "CLAUDE_CODE_SESSION_ID": sid}, check=False, timeout=RUN_SECONDS)
                self.assertEqual([line.split(" ", 3)[3] for line in unframed(read.stdout)], seen, read.stderr)
        view = (
            "import json, sys\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "from kvb_orchestrator.council import radio_rows\n"
            "rows = [json.loads(line) for line in open(sys.argv[2], encoding='utf-8')]\n"
            "print(json.dumps([row['to'] for row in radio_rows(rows, 0, 1e12)]))\n"
        )
        hub_view = subprocess.run(
            [sys.executable, "-c", view, str(REPO_ROOT / "orchestrator"), str(self.root / "news.jsonl")],
            capture_output=True, text=True, env={**hub, "PYTHONDONTWRITEBYTECODE": "1"}, check=False, timeout=RUN_SECONDS,
        )
        self.assertEqual(json.loads(hub_view.stdout or "null"), [["One"], ["One"]], hub_view.stderr)
        for args in (("ran", "missing", *shown), ("ran", "go", "--command", "true")):
            with self.subTest(args=args):
                self.assertEqual(self._as(None, *args).returncode, 2)

    def test_checked_answers_the_host_check_and_ran_with_check_failed_keeps_the_row_open(self):
        self._add("open", self.base, "true", "r", f"absent:{self.base}")
        self._add("gone", self.base, "true", "r", f"absent:{self.base / 'nothing'}")
        self._add("man", self.base, "true", "r", "manual")
        codes = {slug: self._as(None, "checked", slug).returncode for slug in ("open", "gone", "man", "missing")}
        self.assertEqual(codes, {"open": 1, "gone": 0, "man": 0, "missing": 2})
        shown = ("--command", "true", "--dir", str(self.base))
        kept = self._as(None, "ran", "open", *shown, "--check-failed")
        self.assertEqual(kept.returncode, 0, kept.stderr)
        self.assertIn(f"but absent:{self.base} does not pass yet; the row stays open", kept.stdout)
        self.assertIn("operator/open", self._open())
        self.assertEqual(self._as(None, "ran", "open", *shown).returncode, 0)
        self.assertNotIn("operator/open", self._open())

    def test_the_hub_runner_calls_the_stored_session_with_ran_and_failed_even_when_its_channel_says_post(self):
        radio = REPO_ROOT / "skills" / "kvb-org-radio" / "scripts" / "radio.py"
        chosen = subprocess.run([sys.executable, str(radio), "feedback", "set", "post"], capture_output=True, text=True, env=self.env, check=False, timeout=RUN_SECONDS)
        self.assertEqual(chosen.returncode, 0, chosen.stderr)
        self._add("go", self.base, "true", "r", "manual")
        self._add("break", self.base, "false", "r", "manual")
        hub_home = self.base / "hub-home"
        hub_home.mkdir()
        self._feedback_settings(LONG_CALLS)
        runner = (
            "import json, sys, types\n"
            "from pathlib import Path\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "from kvb_orchestrator.jobs import Jobs\n"
            "from kvb_orchestrator.skill_scripts import Scripts\n"
            "hub = types.SimpleNamespace(scripts=Scripts(Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])))\n"
            "print(json.dumps([Jobs.close_row(hub, job, status, code, True) for job, status, code in json.loads(sys.argv[5])]))\n"
        )
        leaked = string.ascii_lowercase[0:8] + "-" + string.digits[1:4]
        jobs = [
            [{"id": "j1", "task": "operator/go", "command": "true", "directory": str(self.base), "output": "fine\n"}, "done", 0],
            [{"id": "j2", "task": "operator/break", "command": "false", "directory": str(self.base), "output": "remote: token=" + leaked + "\nmerge refused: head moved\n"}, "failed", 1],
        ]
        result = subprocess.run(
            [sys.executable, "-c", runner, str(REPO_ROOT / "orchestrator"), str(REPO_ROOT / "skills"), str(self.root), str(hub_home), json.dumps(jobs)],
            capture_output=True, text=True, env={"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1"}, check=False, timeout=RUN_SECONDS,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        runs = json.loads(result.stdout)
        self.assertEqual([[(run["code"], run["stderr"]) for run in job] for job in runs], [[(0, "")], [(0, "")]])
        self.assertEqual([job[0]["stdout"] for job in runs], [
            f"done operator/go; the result went to One queued as a call; {self.WAKE}\n",
            f"failed operator/break: exit 1; listed as FAILED until added again or dismissed, the error went to One queued as a call; {self.WAKE}\n",
        ])
        rows = [json.loads(line) for line in (self.root / "news.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(row["class"], row["from"], row["to"], row["to_sessions"]) for row in rows], [("call", "Operator", ["One"], ["s1"])] * 2)
        self.assertEqual([row["text"] for row in rows], [
            "Operator ran operator/go: done, exit 0",
            (
                f"Operator ran operator/break (false in {self.base}); it failed with exit 1 and stays listed as FAILED. "
                "Its output stays with the operator: the console of hub job j2 under the row in Waits on Operator. "
                "Find the cause, then queue the corrected command with operator.py add break, or drop the step with operator.py dismiss break."
            ),
        ])
        register = self._register()
        self.assertEqual((register["operator/go"]["status"], register["operator/break"]["status"]), ("done", "stopped"))
        self.assertEqual(register["operator/break"]["failed"], {"why": "exit 1", "where": "the console of hub job j2 under the row in Waits on Operator"})
        for kept in ((self.root / "news.jsonl").read_text(encoding="utf-8"), (self.root / "rasci.json").read_text(encoding="utf-8")):
            self.assertNotIn(leaked, kept)

    def test_ran_closes_a_stopped_or_running_row_the_hub_ran_and_tells_the_adder(self):
        for slug in ("stopped", "running", "done"):
            self._add(slug, self.base, "true", "r", "manual")
        register = self._register()
        for slug in ("stopped", "running", "done"):
            register[f"operator/{slug}"]["status"] = slug
        register["operator/stopped"].update(failed={"why": "exit 1", "where": ""}, cancelled="wrong repo")
        (self.root / "rasci.json").write_text(json.dumps(register), encoding="utf-8")
        shown = ("--command", "true", "--dir", str(self.base))
        for slug in ("stopped", "running"):
            with self.subTest(slug=slug):
                self.assertEqual(self._as(None, "ran", slug, *shown).stdout, f"done operator/{slug}; the result went to One queued as a call; {self.WAKE}\n")
                entry = self._register()[f"operator/{slug}"]
                self.assertEqual((entry["status"], "failed" in entry, "cancelled" in entry), ("done", False, False))
        self.assertEqual(self._as(None, "ran", "done", *shown).stdout, "ran operator/done; it changed or closed meanwhile and stays as it is\n")
        self.assertEqual([message[3] for message in self._messages()], ["Operator ran operator/stopped: done, exit 0", "Operator ran operator/running: done, exit 0"])

    def test_done_drops_the_stale_failure_of_a_stopped_row_like_ran(self):
        self._add("go", self.base, "false", "r", "manual")
        self.assertEqual(self._as(None, "failed", "go", "--why", "exit 1", "--command", "false", "--dir", str(self.base)).returncode, 0)
        register = self._register()
        register["operator/go"]["cancelled"] = "wrong repo"
        (self.root / "rasci.json").write_text(json.dumps(register), encoding="utf-8")
        self.assertEqual(self._out("done", "go"), ["done operator/go"])
        entry = self._register()["operator/go"]
        self.assertEqual((entry["status"], "failed" in entry, "cancelled" in entry), ("done", False, False))


if __name__ == "__main__":
    unittest.main()
