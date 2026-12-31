from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest

from _operator_support import LONG_CALLS, OPERATOR, REPO_ROOT, RUN_SECONDS, OperatorCase
from radio_support import unframed


class TestOperator(OperatorCase):
    def test_a_failed_command_leaves_the_queue_and_the_adder_gets_its_exit_and_where_the_output_stays(self):
        work = self.base / "work"
        work.mkdir()
        command = "echo fine; echo err-$((9 * 9)) >&2; (exit 3)"
        self._add("break", work, command, "r", "manual")
        result = self._feed("y\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("fine", result.stdout)
        self.assertIn("err-81", result.stderr)
        self.assertIn(f"failed operator/break: exit 3; listed as FAILED until added again or dismissed, the error went to One queued as a call; {self.WAKE}", result.stdout)
        listed, log = json.loads("\n".join(self._out("list", "--json"))), self.home / ".local/state/agents-shared/operator-logs/break.log"
        self.assertEqual([(row["task"], row["failed"]) for row in listed], [("operator/break", True)])
        self.assertIn(f"FAILED with exit 3; output: {log}; add it again with operator.py add break, or operator.py dismiss break", listed[0]["waits"])
        again = self._feed("")
        self.assertIn("failed operator/break: FAILED with exit 3", again.stdout)
        self.assertIn("operator: nothing to run", again.stdout)
        entry = self._register()["operator/break"]
        self.assertEqual((entry["status"], entry["failed"]), ("stopped", {"why": "exit 3", "where": str(log)}))
        post = json.loads((self.root / "news.jsonl").read_text(encoding="utf-8"))
        self.assertEqual((post["class"], post["from"], post["to"], post["to_sessions"]), ("call", "Operator", ["One"], ["s1"]))
        self.assertEqual(post["text"], (
            f"Operator ran operator/break ({command} in {work}); it failed with exit 3 and stays listed as FAILED. "
            f"Its output stays with the operator: {log}. "
            "Find the cause, then queue the corrected command with operator.py add break, or drop the step with operator.py dismiss break."
        ))
        self._add("break", work, "true", "r", "manual")
        self.assertNotIn("failed", self._register()["operator/break"])
        self.assertEqual(self._open(), ["operator/break"])

    def test_a_failure_keeps_no_output_line_not_even_a_credential(self):
        work = self.base / "work"
        work.mkdir()
        self._add("quiet", work, 'echo "password: hunter-$((6 * 7))" >&2; (exit 1)', "r", "manual")
        result = self._feed("y\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("hunter-42", result.stderr)
        for kept in ((self.root / "news.jsonl").read_text(encoding="utf-8"), (self.root / "rasci.json").read_text(encoding="utf-8")):
            self.assertNotIn("hunter-42", kept)

    def test_a_done_run_calls_the_renamed_adder_by_its_stored_name_and_session(self):
        work = self.base / "work"
        work.mkdir()
        self._add("go", work, "true", "r", "manual")
        self._add("later", work, "true", "r", "manual")
        self.assertEqual(self._register()["operator/go"]["sessions"], {"One": "s1"})
        self._session("s1", "Uno")
        listener = self.root / "radio-listen" / "s1.pid"
        listener.parent.mkdir()
        listener.write_text(str(os.getpid()), encoding="utf-8")
        result = self._feed("y\ns\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("done operator/go; the result went to One as a call", result.stdout)
        self.assertIn("skipped operator/later", result.stdout)
        self.assertEqual(self._messages(), [("call", "Operator", ["One"], "Operator ran operator/go: done, exit 0")])
        radio = REPO_ROOT / "skills" / "kvb-org-radio" / "scripts" / "radio.py"
        seen = subprocess.run([sys.executable, str(radio), "show"], capture_output=True, text=True, env=self.env, check=False, timeout=RUN_SECONDS)
        self.assertEqual([line.split(" ", 3)[3] for line in unframed(seen.stdout)], ["Operator to One: Operator ran operator/go: done, exit 0"], seen.stderr)

    def test_a_card_row_added_under_its_agents_name_stores_the_session_id_and_calls_it(self):
        work = self.base / "work"
        work.mkdir()
        spec = ("--dir", str(work), "--command", "true", "--reason", "r", "--check", "manual", "--session", "One")
        added = self._as(None, "add", "card", *spec, "--sid", "real-1")
        self.assertEqual(added.returncode, 0, added.stderr)
        self.assertEqual(self._register()["operator/card"]["sessions"], {"One": "real-1"})
        self.assertEqual(self._as(None, "done", "card").returncode, 0)
        rows = [json.loads(line) for line in (self.root / "news.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(row["to"], row["to_sessions"]) for row in rows], [(["One"], ["real-1"])])
        self.assertEqual(self._as(None, "add", "bad", *spec, "--sid", "real 1").returncode, 2)

    def test_run_calls_the_stored_session_with_every_outcome_even_when_its_channel_says_post(self):
        work = self.base / "work"
        work.mkdir()
        stale = self.base / "stale"
        stale.write_text("x", encoding="utf-8")
        radio = REPO_ROOT / "skills" / "kvb-org-radio" / "scripts" / "radio.py"
        chosen = subprocess.run([sys.executable, str(radio), "feedback", "set", "post"], capture_output=True, text=True, env=self.env, check=False, timeout=RUN_SECONDS)
        self.assertEqual(chosen.returncode, 0, chosen.stderr)
        self._add("open", work, "echo out-$((7 * 8)) >&2", "r", f"absent:{stale}")
        self._add("go", work, "echo out-$((6 * 7))", "r", "manual")
        self._add("drop", work, "true", "r", "manual")
        self._add("break", work, "echo out-$((8 * 9)); echo err-$((9 * 9)) >&2; (exit 3)", "r", "manual")
        self._session("s1", "Uno")
        result = self._feed("y\ny\nc\nwrong repo\ny\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count(f"One queued as a call; {self.WAKE}"), 4, result.stdout)
        rows = [json.loads(line) for line in (self.root / "news.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(row["class"], row["from"], row["to"], row["to_sessions"]) for row in rows], [("call", "Operator", ["One"], ["s1"])] * 4)
        still, done, dropped, broke = (row["text"] for row in rows)
        self.assertEqual(still, f"Operator ran operator/open; exit 0, but absent:{stale} does not pass yet; the row stays open")
        self.assertEqual(done, "Operator ran operator/go: done, exit 0")
        self.assertEqual(dropped, f"Operator cancelled operator/drop (true in {work}): wrong repo")
        self.assertEqual(self._register()["operator/break"]["failed"], {"why": "exit 3", "where": str(log := self.home / ".local/state/agents-shared/operator-logs/break.log")})
        self.assertTrue(broke.startswith("Operator ran operator/break ("), broke)
        self.assertIn(f"; it failed with exit 3 and stays listed as FAILED. Its output stays with the operator: {log}. ", broke)
        for text in (still, done, dropped, broke):
            for output in ("out-56", "out-42", "out-72", "err-81"):
                with self.subTest(text=text[:30], output=output):
                    self.assertNotIn(output, text)
        self.assertEqual(subprocess.run([sys.executable, str(radio), "feedback", "show"], capture_output=True, text=True, env=self.env, check=False, timeout=RUN_SECONDS).stdout, "post\n")

    def test_an_older_row_without_a_session_calls_its_party_name_and_an_open_check_is_reported(self):
        stale = self.base / "stale"
        stale.write_text("x", encoding="utf-8")
        self._add("old", self.base, "true", "r", f"absent:{stale}")
        register = self._register()
        register["operator/old"].pop("sessions")
        (self.root / "rasci.json").write_text(json.dumps(register), encoding="utf-8")
        self._session("s1", "Uno")
        result = self._feed("y\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        pending = f"absent:{stale} does not pass yet; the row stays open"
        self.assertIn(f"ran operator/old, but {pending}; the result went to One queued as a call; wake: SendMessage to One\n", result.stdout)
        self.assertEqual(self._messages(), [("call", "Operator", ["One"], f"Operator ran operator/old; exit 0, but {pending}")])
        self.assertNotIn("to_sessions", json.loads((self.root / "news.jsonl").read_text(encoding="utf-8")))
        self.assertEqual(self._open(), ["operator/old"])

    def test_list_and_done_tell_every_holder_but_the_caller(self):
        self._session("s2", "Two")
        stale = self.base / "stale"
        stale.write_text("x", encoding="utf-8")
        for slug in ("mine", "theirs"):
            self._add(slug, self.base, "true", "r", f"absent:{stale}")
        self._add("manual", self.base, "true", "r", "manual")
        self._add("hub", self.base, "true", "r", "manual")
        self._add("self", self.base, "true", "r", "manual")
        stale.unlink()
        self.assertEqual(self._out("list", "--json")[0], "[")
        self._add("mine", self.base, "true", "r", f"absent:{self.base / 'gone'}")
        self.assertEqual(self._as(None, "list", "--session", "s1").stderr, "")
        self.assertEqual(self._messages(), [])
        self._add("theirs", self.base, "true", "r", f"absent:{self.base / 'gone'}")
        listed = self._as("s2", "list", "--json")
        self.assertEqual((listed.returncode, listed.stderr), (0, f"operator: operator/theirs done; the result went to One queued as a call; {self.WAKE}\n"))
        self.assertEqual([row["task"] for row in json.loads(listed.stdout)], ["operator/manual", "operator/hub", "operator/self"])
        self.assertEqual(self._as("s2", "done", "manual").stdout, f"done operator/manual; the result went to One queued as a call; {self.WAKE}\n")
        self.assertEqual(self._as("s2", "done", "manual").stdout, "done operator/manual\n")
        self.assertEqual(self._as(None, "done", "hub").returncode, 0)
        self.assertEqual(self._out("done", "self"), ["done operator/self"])
        self.assertEqual(self._messages(), [
            ("call", "Operator", ["One"], f"operator/theirs done: check passed (absent:{self.base / 'gone'})"),
            ("call", "Operator", ["One"], "operator/manual marked done by Two"),
            ("call", "Operator", ["One"], "operator/hub marked done by Operator"),
        ])
        self._add("flag", self.base, "true", "r", "manual")
        self.assertEqual(self._as(None, "done", "flag", "--session", "s2").returncode, 0)
        self.assertEqual(self._messages()[-1][-1], "operator/flag marked done by Two")
        self._add("late", self.base, "true", "r", f"absent:{self.base / 'gone'}")
        victim = self.base / "victim"
        victim.write_text("keep", encoding="utf-8")
        (self.root / "news.lock").unlink()
        (self.root / "news.lock").symlink_to(victim)
        unsent = self._as("s2", "list")
        self.assertEqual(unsent.returncode, 0, unsent.stderr)
        self.assertRegex(unsent.stderr, r"^operator: operator/late done; the message to One failed: .+\n$")
        self.assertEqual(victim.read_text(encoding="utf-8"), "keep")

    def _hub_ran(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(OPERATOR), "ran", *args], capture_output=True, text=True,
                              env={key: value for key, value in self.env.items() if key != "CLAUDE_CODE_SESSION_ID"}, cwd=self.tmp.name, check=False, timeout=RUN_SECONDS)

    def test_by_default_a_success_wakes_its_waiting_requester_and_a_failure_is_a_short_call_without_the_command(self):
        (self.root / "feedback.json").unlink()
        self._add("go", self.base, "echo secret-path", "r", "manual")
        self._add("break", self.base, "echo secret-path", "r", "manual")
        shown = ("--command", "echo secret-path", "--dir", str(self.base))
        self.assertIn("the result went to One queued as a call; wake: SendMessage to One (session s1)", self._hub_ran("go", *shown).stdout)
        self.assertEqual(self._as(None, "failed", "break", "--why", "exit 3", *shown).returncode, 0)
        self.assertEqual([(row[0], row[3]) for row in self._messages()], [("call", "✅ go exit 0"), ("call", "❌ break exit 3")])
        self.assertFalse(any("secret-path" in row[3] for row in self._messages()))
        self.assertEqual(self._register()["operator/break"]["code"], 3)

    def test_by_default_a_success_of_a_row_without_a_stored_session_stays_a_post(self):
        (self.root / "feedback.json").unlink()
        self._add("legacy", self.base, "true", "r", "manual")
        register = self._register()
        register["operator/legacy"].pop("sessions")
        (self.root / "rasci.json").write_text(json.dumps(register), encoding="utf-8")
        self.assertIn("the result went to One as a post", self._hub_ran("legacy", "--command", "true", "--dir", str(self.base)).stdout)
        self.assertEqual([(row[0], row[3]) for row in self._messages()], [("post", "✅ legacy exit 0")])

    def test_feedback_settings_pick_the_note_content_and_switch_an_outcome_off(self):
        self._feedback_settings({"success": {"channel": "off", "content": "code"}, "failure": {"channel": "call", "content": "note"}})
        self._add("go", self.base, "true", "r", "manual")
        self._add("break", self.base, "false", "r", "manual")
        self.assertIn("stays on the row only", self._hub_ran("go", "--command", "true", "--dir", str(self.base)).stdout)
        self._as(None, "failed", "break", "--why", "exit 3", "--command", "false", "--dir", str(self.base))
        self.assertEqual([row[3] for row in self._messages()], ["❌ break exit 3: exit 3; operator.py show break"])
        self._feedback_settings({"failure": {"channel": "loud", "content": "everything"}})
        self._add("again", self.base, "false", "r", "manual")
        self._as(None, "failed", "again", "--why", "exit 4", "--command", "false", "--dir", str(self.base))
        self.assertEqual(self._messages()[-1][::3], ("call", "❌ again exit 4"))

    def test_a_note_only_reject_keeps_the_reason_on_the_row_and_sends_only_the_cancel_code(self):
        (self.root / "feedback.json").unlink()
        self._add("push", self.base, "git push", "r", "manual")
        noted = self._as(None, "noted", "push", "--reason", "wrong remote", "--command", "git push", "--dir", str(self.base))
        self.assertEqual(noted.returncode, 0, noted.stderr)
        self.assertIn("cancelled operator/push; the code went to One", noted.stdout)
        self.assertEqual([(row[0], row[3]) for row in self._messages()], [("call", "🚫 push cancelled exit 130")])
        entry = self._register()["operator/push"]
        self.assertEqual((entry["status"], entry["cancelled"], entry["code"]), ("stopped", "wrong remote", 130))
        self.assertIn("note: wrong remote", self._run("show", "push").stdout)
        moved = self._as(None, "noted", "push", "--reason", "x", "--command", "git push", "--dir", str(self.base))
        self.assertIn("changed or closed", moved.stdout)
        self.assertEqual(len(self._messages()), 1)

    def test_done_leaves_out_the_caller_by_session_id_and_by_name_each_on_its_own(self):
        self._add("by-sid", self.base, "true", "r", "manual")
        self._add("by-name", self.base, "true", "r", "manual")
        register = self._register()
        register["operator/by-name"].pop("sessions")
        (self.root / "rasci.json").write_text(json.dumps(register), encoding="utf-8")
        hub_home = self.base / "hub-home"
        hub_home.mkdir()
        self._feedback_settings(LONG_CALLS)
        hub = {"PATH": "/usr/bin:/bin", "HOME": str(hub_home), "AGENTS_COUNCIL_ROOT": str(self.root)}
        by_sid = subprocess.run([sys.executable, str(OPERATOR), "done", "by-sid", "--session", "s1"], capture_output=True, text=True, env=hub, check=False, timeout=RUN_SECONDS)
        self.assertEqual((by_sid.returncode, by_sid.stdout), (0, "done operator/by-sid\n"), by_sid.stderr)
        self.assertEqual(self._out("done", "by-name"), ["done operator/by-name"])
        self.assertEqual(self._messages(), [])

    def test_a_row_closed_outside_run_calls_its_initiator_once_even_when_its_channel_says_post(self):
        radio = REPO_ROOT / "skills" / "kvb-org-radio" / "scripts" / "radio.py"
        chosen = subprocess.run([sys.executable, str(radio), "feedback", "set", "post"], capture_output=True, text=True, env=self.env, check=False, timeout=RUN_SECONDS)
        self.assertEqual(chosen.returncode, 0, chosen.stderr)
        marks = {slug: self.base / slug for slug in ("swept", "legacy", "later")}
        for slug, mark in marks.items():
            mark.write_text("x", encoding="utf-8")
            self._add(slug, self.base, "true", "r", f"absent:{mark}")
        self._add("manual", self.base, "true", "r", "manual")
        register = self._register()
        register["operator/legacy"].pop("sessions")
        (self.root / "rasci.json").write_text(json.dumps(register), encoding="utf-8")
        self._session("s1", "Uno")
        marks["swept"].unlink()
        marks["legacy"].unlink()
        listed = self._as(None, "list")
        self.assertEqual(listed.stderr, (
            "operator: operator/legacy done; the result went to One queued as a call; wake: SendMessage to One\n"
            f"operator: operator/swept done; the result went to One queued as a call; {self.WAKE}\n"
        ))
        self.assertEqual(self._as(None, "done", "swept").stdout, "done operator/swept\n")
        self.assertEqual(self._as(None, "done", "manual").stdout, f"done operator/manual; the result went to One queued as a call; {self.WAKE}\n")
        self.assertEqual(self._as(None, "done", "manual").stdout, "done operator/manual\n")
        marks["later"].unlink()
        ran = self._feed("q\n")
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertIn("operator: nothing to run", ran.stdout)
        self.assertEqual(self._as(None, "done", "later").stdout, "done operator/later\n")
        self.assertEqual(self._as(None, "list").stdout, "operator: nothing open\n")
        rows = [json.loads(line) for line in (self.root / "news.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(row["class"], row["from"], row["to"], row.get("to_sessions"), row["text"]) for row in rows], [
            ("call", "Operator", ["One"], None, f"operator/legacy done: check passed (absent:{marks['legacy']})"),
            ("call", "Operator", ["One"], ["s1"], f"operator/swept done: check passed (absent:{marks['swept']})"),
            ("call", "Operator", ["One"], ["s1"], "operator/manual marked done by Operator"),
            ("call", "Operator", ["One"], ["s1"], f"operator/later done: check passed (absent:{marks['later']})"),
        ])

    def test_done_by_the_successor_holding_the_stored_name_reaches_the_renamed_adder_by_its_session_only(self):
        self._add("go", self.base, "true", "r", "manual")
        self._session("s1", "Uno")
        self._session("s2", "One")
        done = self._as("s2", "done", "go")
        self.assertEqual((done.returncode, done.stdout), (0, "done operator/go; the result went to s1 queued as a call; wake: SendMessage to s1 (session s1)\n"), done.stderr)
        self.assertEqual(self._messages(), [("call", "Operator", ["s1"], "operator/go marked done by One")])
        radio = REPO_ROOT / "skills" / "kvb-org-radio" / "scripts" / "radio.py"
        for sid, seen in (("s1", 1), ("s2", 0)):
            with self.subTest(sid=sid):
                read = subprocess.run([sys.executable, str(radio), "show"], capture_output=True, text=True, env={**self.env, "CLAUDE_CODE_SESSION_ID": sid}, check=False, timeout=RUN_SECONDS)
                self.assertEqual(len(unframed(read.stdout)), seen, read.stderr)
        self._add("own", self.base, "true", "r", "manual")
        self.assertEqual(self._as("s1", "done", "own").stdout, "done operator/own\n")
        self.assertEqual([(kind, to) for kind, _, to, _ in self._messages()], [("call", ["s1"])])

    def test_feedback_for_an_ended_adder_reaches_the_session_now_holding_its_name(self):
        self._add("go", self.base, "true", "r", "manual")
        sessions = self.home / ".claude" / "sessions"
        (sessions / "s1.json").unlink()
        self._session("s2", "One")
        self.assertEqual(self._as(None, "failed", "go", "--why", "exit 1", "--command", "true", "--dir", str(self.base)).returncode, 0)
        radio = REPO_ROOT / "skills" / "kvb-org-radio" / "scripts" / "radio.py"
        seen = subprocess.run([sys.executable, str(radio), "show"], capture_output=True, text=True, env={**self.env, "CLAUDE_CODE_SESSION_ID": "s2"}, check=False, timeout=RUN_SECONDS)
        self.assertEqual(len(unframed(seen.stdout)), 1, seen.stderr)
        self.assertIn("Operator to One: Operator ran operator/go (true in", seen.stdout)


if __name__ == "__main__":
    unittest.main()
