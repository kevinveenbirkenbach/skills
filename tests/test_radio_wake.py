from __future__ import annotations

import fcntl
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from radio_support import unframed

REPO_ROOT = Path(__file__).resolve().parents[1]
RADIO = REPO_ROOT / "skills" / "kvb-org-radio" / "scripts" / "radio.py"
OPERATOR = REPO_ROOT / "skills" / "kvb-org-operator" / "scripts" / "operator.py"
RESULT = "✅ commit-x exit 0"
PREFIX = "wake: SendMessage to "
WAKE = "Two (session s2)"


class TestWakeList(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.home, self.hub, self.root = self.base / "home", self.base / "hub", self.base / "council"
        sessions = self.home / ".claude" / "sessions"
        sessions.mkdir(parents=True)
        self.hub.mkdir()
        for sid, name in (("s1", "One"), ("s2", "Two"), ("s3", "Three")):
            (sessions / f"{sid}.json").write_text(json.dumps({"sessionId": sid, "name": name}), encoding="utf-8")

    def _env(self, home: Path, sid: str | None) -> dict[str, str]:
        env = {"PATH": "/usr/bin:/bin", "HOME": str(home), "AGENTS_COUNCIL_ROOT": str(self.root), "AGENTS_COUNCIL_CONFIG": str(self.base / "config.json")}
        return {**env, "CLAUDE_CODE_SESSION_ID": sid} if sid else env

    def _run(self, script: Path, home: Path, sid: str | None, stdin: str, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(script), *args], input=stdin, capture_output=True, text=True,
            env=self._env(home, sid), cwd=self.base, check=False, timeout=30,
        )

    def _operator_call(self, to: str, sid: str, text: str = RESULT) -> list[str]:
        sent = self._run(RADIO, self.hub, None, "", "send", "call", f"--to={to}", f"--sid={sid}", "--session=Operator", text)
        self.assertEqual(sent.returncode, 0, sent.stderr)
        return unframed(sent.stdout)[1:]

    def _hook(self, command: str, sid: str) -> subprocess.CompletedProcess:
        return self._run(RADIO, self.home, None, json.dumps({"session_id": sid}), command)

    def _context(self, sid: str) -> list[str]:
        out = self._hook("tool", sid).stdout
        return json.loads(out)["hookSpecificOutput"]["additionalContext"].splitlines() if out else []

    def _wakes(self, sid: str) -> list[str]:
        return self._named(self._context(sid))

    def _named(self, lines: list[str]) -> list[str]:
        return [line.removeprefix(PREFIX).partition(": ")[0] for line in lines if line.startswith(PREFIX)]

    def test_show_prints_a_call_a_hook_took_exactly_once(self):
        self._operator_call("Two", "s2")
        self.assertIn(RESULT, "".join(self._context("s2")))
        self.assertEqual([self._run(RADIO, self.home, "s2", "", "show").stdout.count(RESULT) for _ in range(2)], [1, 0])

    def _entries(self) -> list[dict]:
        path = self.root / "radio-wake.json"
        return json.loads(path.read_text(encoding="utf-8"))["entries"] if path.exists() else []

    def _rows(self) -> list[dict]:
        return [json.loads(line) for line in (self.root / "news.jsonl").read_text(encoding="utf-8").splitlines()]

    def _beat(self, sid: str) -> None:
        pidfile = self.root / "radio-listen" / f"{sid}.pid"
        pidfile.parent.mkdir(parents=True, exist_ok=True)
        pidfile.write_text("1", encoding="utf-8")

    def test_an_operator_call_no_listener_takes_enters_the_wake_list_once_and_others_none(self):
        self.assertEqual(self._operator_call("Two", "s2"), ["sent call to Two", "wake: SendMessage to Two (session s2)"])
        entries = self._entries()
        self.assertEqual([(e["to"], e["session"], e.get("text"), e["row"]) for e in entries], [("Two", "s2", None, self._rows()[0]["ts"])])
        self.assertLess(abs(entries[0]["since"] - time.time()), 30)
        self._beat("s3")
        self.assertEqual(self._operator_call("Three", "s3"), ["sent call to Three"])
        agent = self._run(RADIO, self.home, "s1", "", "send", "call", "answer", "--to", "Three", "--to", "Two")
        self.assertEqual(unframed(agent.stdout)[1:], ["sent call to Three, Two", "wake: SendMessage to Two"])
        self.assertEqual(len(self._entries()), 1)

    def test_one_hook_takes_an_entry_and_takes_it_again_only_after_the_retry(self):
        self._operator_call("Two", "s2")
        self.assertEqual(self._wakes("s3"), [WAKE])
        self.assertEqual((self._wakes("s1"), self._wakes("s3")), ([], []))
        self.assertEqual(self._hook("mailbox", "s2").returncode, 0)
        self.assertEqual([(e["by"], "taken" in e) for e in self._entries()], [("s3", True)])
        wake = self.root / "radio-wake.json"
        entries = self._entries()
        entries[0]["taken"] -= 3600
        wake.write_text(json.dumps({"entries": entries}), encoding="utf-8")
        self.assertEqual(self._wakes("s1"), [WAKE])
        entries = self._entries()
        entries[0].update(taken=entries[0]["taken"] - 3600, tries=99)
        wake.write_text(json.dumps({"entries": entries}), encoding="utf-8")
        self.assertEqual(self._wakes("s3"), [])

    def test_the_stop_hook_relays_a_due_entry_and_keeps_the_agent_awake(self):
        self._operator_call("Two", "s2")
        stopped = self._hook("mailbox", "s3")
        self.assertEqual((stopped.returncode, self._named(stopped.stderr.splitlines())), (2, [WAKE]))
        self.assertEqual(self._hook("mailbox", "s1").returncode, 0)

    def test_hooks_at_the_same_time_take_every_entry_exactly_once_oldest_first(self):
        for n in range(3):
            (self.home / ".claude" / "sessions" / f"t{n}.json").write_text(json.dumps({"sessionId": f"t{n}", "name": f"Two{n}"}), encoding="utf-8")
            self._operator_call(f"Two{n}", "s2")
        hooks = []
        for sid in ("s1", "s3", "s1", "s3"):
            payload = self.base / f"payload-{sid}.json"
            payload.write_text(json.dumps({"session_id": sid}), encoding="utf-8")
            with payload.open(encoding="utf-8") as stdin:
                hooks.append(subprocess.Popen([sys.executable, str(RADIO), "tool"], stdin=stdin, stdout=subprocess.PIPE, text=True, env=self._env(self.home, None)))
        outs = [hook.communicate(timeout=30)[0] for hook in hooks]
        taken = [json.loads(out)["hookSpecificOutput"]["additionalContext"].splitlines() for out in outs if out]
        self.assertEqual(len(taken), 1)
        self.assertEqual(self._named(taken[0]), [f"Two{n} (session s2)" for n in range(3)])

    def test_a_hook_takes_nothing_while_another_holds_the_lock(self):
        self._operator_call("Two", "s2")
        with (self.root / "radio-wake.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertEqual(self._wakes("s3"), [])
        self.assertNotIn("taken", self._entries()[0])
        self.assertEqual(self._wakes("s3"), [WAKE])

    def test_the_receipt_clears_only_the_addressees_entry(self):
        self._operator_call("Two", "s2")
        self._operator_call("Three", "s3")
        self.assertEqual(self._wakes("s1"), [WAKE, "Three (session s3)"])
        prompted = self._hook("hook", "s2")
        self.assertIn(f"Operator to Two: {RESULT}", prompted.stdout)
        self.assertEqual([e["to"] for e in self._entries()], ["Three"])

    def test_a_call_that_was_read_wakes_nobody_also_where_its_receipt_found_no_place(self):
        self._operator_call("Two", "s2")
        with (self.root / "news.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertIn(RESULT, self._hook("hook", "s2").stdout)
        self.assertEqual((self._entries(), self._wakes("s3")), ([], []))

    def _claim(self, sid: str, name: str, runtime: str, office: str = "") -> None:
        office = office or name.lower()
        folder = self.root / "work" / office
        folder.mkdir(parents=True, exist_ok=True)
        claim = {"office": f"work/{office}", "session": sid, "runtime": runtime, "name": name, "since": time.time(), "beat": time.time()}
        (folder / "claim.json").write_text(json.dumps(claim), encoding="utf-8")

    def _call(self, *names: str) -> list[str]:
        sent = self._run(RADIO, self.hub, None, "", "send", "call", *(f"--to={name}" for name in names), "--session=Operator", RESULT)
        self.assertEqual(sent.returncode, 0, sent.stderr)
        return unframed(sent.stdout)[1:]

    def test_a_call_read_under_one_name_wakes_the_session_under_none_of_its_others(self):
        self._claim("s2", "Second", "claude")
        self.assertEqual(len(self._call("Two", "Second", "s2")), 4)
        self.assertEqual([entry["to"] for entry in self._entries()], ["Two", "Second", "s2"])
        self.assertIn(RESULT, self._hook("hook", "s2").stdout)
        self.assertEqual((self._entries(), self._wakes("s3")), ([], []))

    def test_a_call_to_the_name_of_a_claim_reaches_the_listener_of_its_session(self):
        self._claim("s2", "Second", "claude")
        self._beat("s2")
        sent = self._run(RADIO, self.home, "s1", "", "send", "call", "--to=Second", RESULT)
        self.assertEqual(unframed(sent.stdout)[1:], ["sent call to Second"])
        self.assertIn(RESULT, "".join(self._context("s2")))
        self.assertEqual(self._context("s3"), [])

    def test_a_claim_under_the_name_of_another_session_takes_none_of_its_calls(self):
        self._claim("s2", "Three", "claude")
        self._call("Two", "Three")
        self.assertIn(RESULT, self._hook("hook", "s2").stdout)
        self.assertEqual([entry["to"] for entry in self._entries()], ["Three"])
        self._call("Three")
        self.assertEqual(self._hook("hook", "s2").stdout, "")

    def test_a_claim_a_dead_session_left_behind_takes_no_call_from_the_one_that_goes_on(self):
        self._claim("s2", "Second", "claude")
        self._claim("dead", "Second", "claude-code", office="old")
        self._call("Second")
        self.assertIn(RESULT, self._hook("hook", "s2").stdout)

    def test_a_post_wakes_nobody(self):
        sent = self._run(RADIO, self.home, "s1", "", "post", RESULT, "--to=Two")
        self.assertEqual((sent.returncode, unframed(sent.stdout)[1:]), (0, ["sent post to Two"]))
        self.assertEqual((self._entries(), self._wakes("s3")), ([], []))
        self.assertEqual((self._hook("hook", "s2").stdout, self._context("s2")), ("", []))

    def test_a_resumed_session_has_a_fresh_beat_before_its_first_turn(self):
        self._beat("s2")
        pidfile, silent = self.root / "radio-listen" / "s2.pid", time.time() - 3600
        os.utime(pidfile, (silent, silent))
        payload = self.base / "resume.json"
        payload.write_text(json.dumps({"session_id": "s2", "hook_event_name": "SessionStart", "source": "resume"}), encoding="utf-8")
        with payload.open(encoding="utf-8") as stdin:
            listener = subprocess.Popen([sys.executable, str(RADIO), "listen"], stdin=stdin, stderr=subprocess.PIPE, text=True, env=self._env(self.home, None))
        self.addCleanup(listener.stderr.close)
        self.addCleanup(listener.wait)
        self.addCleanup(listener.kill)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and pidfile.read_text(encoding="utf-8") != str(listener.pid):
            time.sleep(0.02)
        self.assertLess(time.time() - pidfile.stat().st_mtime, 90)
        self.assertEqual(self._operator_call("Two", "s2"), ["sent call to Two"])
        self.assertIn(RESULT, listener.communicate(timeout=30)[1])
        self.assertEqual(listener.returncode, 2)

    def test_a_planted_wake_list_never_breaks_a_hook(self):
        self.root.mkdir(mode=0o700)
        junk = [{"to": ["x"], "session": [1], "row": [2], "since": "x"}, "x", {"to": "Two", "session": None, "text": "ok", "since": time.time(), "row": 1.5}]
        (self.root / "radio-wake.json").write_text(json.dumps({"entries": junk}), encoding="utf-8")
        self.assertEqual(self._wakes("s3"), ["Two"])
        self.assertEqual(self._hook("mailbox", "s1").returncode, 0)

    def test_a_row_result_reaches_an_idle_owner_through_another_agent_and_its_receipt_clears_it(self):
        work = self.base / "work"
        work.mkdir()
        added = self._run(OPERATOR, self.home, "s2", "", "add", "x", "--dir", str(work), "--command", "true", "--reason", "r", "--check", "manual")
        self.assertEqual(added.returncode, 0, added.stderr)
        done = self._run(OPERATOR, self.hub, None, "", "done", "x")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("wake: SendMessage to Two (session s2)", done.stdout)
        text = self._rows()[-1]["text"]
        self.assertEqual(self._wakes("s3"), [WAKE])
        self.assertEqual(self._wakes("s1"), [])
        self.assertIn(text, self._hook("hook", "s2").stdout)
        self.assertEqual(self._entries(), [])


if __name__ == "__main__":
    unittest.main()
