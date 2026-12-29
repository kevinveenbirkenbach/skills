from __future__ import annotations

import http.server
import json
import os
import pty
import select
import shutil
import signal
import socket
import subprocess
import sys
import termios
import threading
import time
import unittest

from _operator_support import (
    OPERATOR,
    REPO_ROOT,
    RUN_SECONDS,
    OperatorCase,
    operator_script,
)

STYLES = ("\x1b[1m", "\x1b[2m", "\x1b[1;36m", "\x1b[33m")
RESET = "\x1b[0m"


class TestOperator(OperatorCase):
    def _tty(self, extra: dict[str, str]) -> str:
        leader, follower = pty.openpty()
        self.addCleanup(os.close, leader)
        try:
            result = subprocess.run(
                [sys.executable, str(OPERATOR), "run"], input=b"q\n", stdout=follower, stderr=subprocess.PIPE,
                env={**self.env, "SHELL": "/bin/sh", **extra}, cwd=self.tmp.name, check=False, timeout=RUN_SECONDS,
            )
        finally:
            os.close(follower)
        self.assertEqual(result.returncode, 0, result.stderr)
        chunks = []
        while True:
            try:
                chunk = os.read(leader, 65536)
            except OSError:
                break
            if not chunk:
                break
            chunks.append(chunk)
        return b"".join(chunks).decode()

    @staticmethod
    def _chunk(leader: int) -> bytes:
        if not select.select([leader], [], [], 30)[0]:
            return b""
        try:
            return os.read(leader, 65536)
        except OSError:
            return b""

    @staticmethod
    def _iutf8(leader: int) -> bool:
        return bool(termios.tcgetattr(leader)[0] & operator_script.IUTF8)

    def _terminal(self, args: list[str], steps: list[tuple[bytes, bytes | signal.Signals]]) -> tuple[int, str, list[bool]]:
        """Args:
            args: the operator.py arguments.
            steps: each prompt to wait for and what the operator does at it:
                the keys typed, or a signal sent once operator.py waits in
                the read.

        Returns:
            The exit code of operator.py on a terminal without IUTF8 under a
            strict UTF-8 stdin, everything the terminal showed, and whether
            IUTF8 was set at each prompt reached and after the exit.
        """
        leader, follower = pty.openpty()
        self.addCleanup(os.close, leader)
        mode = termios.tcgetattr(follower)
        termios.tcsetattr(follower, termios.TCSANOW, [mode[0] & ~operator_script.IUTF8, *mode[1:]])
        try:
            child = subprocess.Popen(
                [sys.executable, str(OPERATOR), *args], stdin=follower, stdout=follower, stderr=follower,
                env={**self.env, "SHELL": "/bin/sh", "PYTHONIOENCODING": "utf-8:strict"}, cwd=self.tmp.name,
            )
        finally:
            os.close(follower)
        self.addCleanup(child.kill)
        shown, start, modes = b"", 0, []
        for prompt, act in steps:
            while prompt not in shown[start:] and (chunk := self._chunk(leader)):
                shown += chunk
            if prompt not in shown[start:]:
                break
            start = shown.index(prompt, start) + len(prompt)
            modes.append(self._iutf8(leader))
            if isinstance(act, bytes):
                os.write(leader, act)
            else:
                time.sleep(0.3)
                child.send_signal(act)
        while chunk := self._chunk(leader):
            shown += chunk
        return child.wait(timeout=30), shown.decode(errors="replace"), [*modes, self._iutf8(leader)]

    def test_run_shows_each_step_and_runs_only_approved_ones(self):
        work = self.base / "work"
        work.mkdir()
        self._add("first", work, "touch ran-first", "approve me", "manual")
        self._add("second", work, "touch ran-second", "skip me", "manual")
        result = self._feed("maybe\ny\ns\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((work / "ran-first").exists())
        self.assertFalse((work / "ran-second").exists())
        out = result.stdout
        self.assertLess(out.index("  command    touch ran-first"), out.index("Run it?"))
        self.assertIn("done operator/first", out)
        self.assertIn("skipped operator/second", out)
        self.assertNotIn("\x1b", out)
        self.assertEqual(self._open(), ["operator/second"])

    def test_run_skips_a_commit_row_while_a_review_it_verifies_is_unapproved_or_the_hub_is_silent(self):
        statuses = {"a" * 16: "pending", "b" * 16: "approved", "d" * 16: "approved"}
        proofs = {"b" * 16: {"payload": {"expires": int(time.time()) + 3600}}, "d" * 16: {"payload": {"expires": int(time.time()) - 60}}}

        class Hub(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                review = self.path.rsplit("/", 1)[-1]
                if review == "c" * 16:
                    self.send_response(302)
                    self.send_header("Location", f"/api/reviews/{'b' * 16}")
                    self.end_headers()
                    return
                guarded = self.headers.get("X-Kvb-Orchestrator") == "1"
                body = json.dumps({"status": statuses.get(review) if guarded else "approved", "proof": proofs.get(review)}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                return

        hub = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hub)
        self.addCleanup(hub.server_close)
        threading.Thread(target=hub.serve_forever, daemon=True).start()
        self.addCleanup(hub.shutdown)
        silent = socket.socket()
        silent.bind(("127.0.0.1", 0))
        dead = silent.getsockname()[1]
        silent.close()
        port = hub.server_address[1]
        work = self.base / "work"
        work.mkdir()
        rows = {"pending": (port, "a"), "huge": (65536 + port, "b"), "approved": (port, "b"), "offline": (dead, "b"), "redirect": (port, "c"), "expired": (port, "d")}
        for slug, (target, letter) in rows.items():
            self._add(slug, work, f"true approval.py verify --port {target} --review {letter * 16} && touch ran-{slug}", "commit", "manual")
        missing = self._feed("")
        self.assertIn("waits operator/approved: the hub does not answer about the reviews its commit verifies, or", missing.stdout)
        client = self.home / ".local" / "share" / "kvb-orchestrator" / "client"
        client.mkdir(parents=True)
        shutil.copy(REPO_ROOT / "orchestrator" / "client" / "hub_api.py", client / "hub_api.py")
        result = self._feed("y\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(path.name for path in work.iterdir()), ["ran-approved"])
        self.assertIn(f"waits operator/pending: 1 reviews its commit verifies are not approved yet ({'a' * 16})", result.stdout)
        self.assertIn("waits operator/offline: the hub does not answer", result.stdout)
        self.assertIn("waits operator/redirect: the hub does not answer", result.stdout)
        self.assertIn("waits operator/huge: the hub does not answer", result.stdout)
        self.assertIn(f"waits operator/expired: the approval of 1 reviews its commit verifies has expired ({'d' * 16}); re-approve them in the hub", result.stdout)
        self.assertEqual(sorted(self._open()), ["operator/expired", "operator/huge", "operator/offline", "operator/pending", "operator/redirect"])

    def test_run_colors_only_on_a_terminal_without_no_color(self):
        self._add("go", self.base, "true", "runnable", "manual")
        piped = self._feed("q\n").stdout
        self.assertIn("  command    true\n", piped)
        self.assertNotIn("\x1b", piped)
        colored = self._tty({})
        self.assertIn("\x1b[1m── [1/1] operator/go ─", colored)
        self.assertIn("  \x1b[2mcommand    \x1b[0m\x1b[1;36mtrue\x1b[0m\r\n", colored)
        for style in (*STYLES, RESET):
            colored = colored.replace(style, "")
        self.assertNotIn("\x1b", colored)
        plain = self._tty({"NO_COLOR": "1"})
        self.assertIn("  command    true\r\n", plain)
        self.assertNotIn("\x1b", plain)

    def test_run_wraps_long_values_under_their_column_on_a_terminal(self):
        why = " ".join(f"word{n}" for n in range(30))
        self._add("long", self.base, "true", why, "manual")
        lines = self._tty({"NO_COLOR": "1", "COLUMNS": "60"}).split("\r\n")
        start = next(n for n, line in enumerate(lines) if line.startswith("  why        word0 "))
        tail = [line for line in lines[start + 1:] if line.startswith(" " * 13)]
        self.assertGreaterEqual(len(tail), 2)
        self.assertTrue(all(len(line) <= 60 for line in lines[start:start + 1 + len(tail)]))
        self.assertEqual(" ".join([lines[start][13:], *(line[13:] for line in tail)]), why)

    def test_cancel_needs_a_reason_stops_the_row_and_calls_the_adding_agent_with_it(self):
        work = self.base / "work"
        work.mkdir()
        self._add("keep", work, "touch kept", "stays", "manual")
        self._add("drop", work, "touch dropped", "wrong target", "manual")
        result = self._feed("s\nc\n   \nc\nwrong  repo,\tredo it\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((result.stdout.count("Why cancel?"), result.stdout.count("Run it?")), (2, 3))
        self.assertIn(f"cancelled operator/drop; the reason went to One queued as a call; {self.WAKE}", result.stdout)
        self.assertFalse((work / "dropped").exists())
        entry = self._register()["operator/drop"]
        self.assertEqual((entry["status"], entry["cancelled"]), ("stopped", "wrong repo, redo it"))
        self.assertEqual(self._open(), ["operator/keep"])
        self.assertEqual(self._messages(), [
            ("call", "Operator", ["One"], f"Operator cancelled operator/drop (touch dropped in {work}): wrong repo, redo it"),
        ])
        self._add("drop", work, "touch dropped", "right target", "manual")
        self.assertNotIn("cancelled", self._register()["operator/drop"])

    def test_cancel_without_a_reason_stops_the_walk_and_keeps_the_row(self):
        self._add("drop", self.base, "true", "r", "manual")
        result = self._feed("c\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("operator: stopped", result.stdout)
        self.assertEqual(self._open(), ["operator/drop"])
        self.assertFalse((self.root / "news.jsonl").exists())

    def test_a_cancel_reason_typed_on_a_terminal_keeps_an_erased_umlaut_whole_and_replaces_a_bad_byte(self):
        self._add("drop", self.base, "true", "r", "manual")
        self._add("bad", self.base, "true", "r", "manual")
        code, shown, modes = self._terminal(["run"], [
            (b"Run it?", b"c\n"),
            (b"Why cancel?", "I h\N{LATIN SMALL LETTER A WITH DIAERESIS}\x7f\N{LATIN SMALL LETTER A WITH DIAERESIS}d rather see a command that shows what happens\n".encode()),
            (b"Run it?", b"c\n"),
            (b"Why cancel?", b"kaputt \xff " + "👀\n".encode()),
        ])
        self.assertEqual(code, 0, shown)
        self.assertNotIn("Traceback", shown)
        self.assertEqual(modes, [True, True, True, True, False])
        register = self._register()
        self.assertEqual(register["operator/drop"]["cancelled"], "I h\N{LATIN SMALL LETTER A WITH DIAERESIS}d rather see a command that shows what happens")
        self.assertEqual(register["operator/bad"]["cancelled"], "kaputt � 👀")

    def test_a_granted_cancel_typed_on_a_terminal_keeps_an_erased_umlaut_whole_and_restores_the_mode(self):
        self._add("paint", self.base, "true", "r", "manual")
        code, shown, modes = self._terminal(
            ["granted", "operator/paint", "--dir", str(self.base), "--check", "manual", "--", "/bin/sh", "-ic", "true"],
            [(b"Run it?", b"c\n"), (b"Why cancel?", "I h\N{LATIN SMALL LETTER A WITH DIAERESIS}\x7f\N{LATIN SMALL LETTER A WITH DIAERESIS}d rather see a command\n".encode())],
        )
        self.assertEqual((code, modes), (75, [True, True, False]), shown)
        self.assertEqual(self._register()["operator/paint"]["cancelled"], "I h\N{LATIN SMALL LETTER A WITH DIAERESIS}d rather see a command")

    def test_an_interrupt_at_a_prompt_restores_the_terminal_mode(self):
        self._add("drop", self.base, "true", "r", "manual")
        code, shown, modes = self._terminal(["run"], [(b"Run it?", b"c\n"), (b"Why cancel?", signal.SIGINT)])
        self.assertNotEqual(code, 0, shown)
        self.assertIn("KeyboardInterrupt", shown)
        self.assertEqual(modes, [True, True, False], shown)
        self.assertEqual(self._open(), ["operator/drop"])

    def test_run_with_stdin_closed_and_nothing_open_says_so(self):
        result = subprocess.run(
            ["/bin/sh", "-c", 'exec "$0" "$1" run <&-', sys.executable, str(OPERATOR)],
            capture_output=True, text=True, env={**self.env, "SHELL": "/bin/sh"}, cwd=self.tmp.name, check=False, timeout=RUN_SECONDS,
        )
        self.assertEqual((result.returncode, result.stdout), (0, "operator: nothing to run\n"), result.stderr)

    def test_cancel_escapes_the_post_and_works_on_a_granted_row(self):
        work = self.base / "work"
        work.mkdir()
        self._add("paint", work, "echo boom", "r", "manual")
        result = subprocess.run(
            [sys.executable, str(OPERATOR), "granted", "operator/paint", "--dir", str(work), "--check", "manual",
             "--", "/bin/sh", "-ic", "echo boom"],
            input="c\nnot\x1b[31m this\n", capture_output=True, text=True, env={**self.env, "SHELL": "/bin/sh"},
            cwd=self.base, check=False, timeout=RUN_SECONDS,
        )
        self.assertEqual(result.returncode, 75, result.stderr)
        self.assertIn(f"cancelled operator/paint; the reason went to One queued as a call; {self.WAKE}", result.stdout)
        self.assertEqual(self._register()["operator/paint"]["status"], "stopped")
        post = json.loads((self.root / "news.jsonl").read_text(encoding="utf-8"))
        self.assertNotIn("\x1b", post["text"])
        self.assertEqual(post["text"], f"Operator cancelled operator/paint (echo boom in {work}): not\\x1b[31m this")

    def test_an_interrupt_keeps_the_row_and_a_leftover_process_does_not_block(self):
        work = self.base / "work"
        work.mkdir()
        self._add("abort", work, "(exit 130)", "r", "manual")
        self._add("spawn", work, "sleep 5 >/dev/null & (exit 1)", "r", "manual")
        began = time.monotonic()
        result = self._feed("y\ny\nn\n")
        self.assertLess(time.monotonic() - began, 4)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("interrupted operator/abort: exit 130; the row stays open", result.stdout)
        self.assertIn("failed operator/spawn: exit 1; listed as FAILED until added again or dismissed", result.stdout)
        self.assertEqual(self._open(), ["operator/abort", "operator/spawn"])
        self.assertEqual(len((self.root / "news.jsonl").read_text(encoding="utf-8").splitlines()), 1)

    def test_a_command_with_a_control_character_is_refused_and_never_run(self):
        result = self._run("add", "two", "--dir", str(self.base), "--command", "echo a\ntouch b", "--reason", "r", "--check", "manual")
        self.assertEqual(result.returncode, 2)
        self.assertIn("holds a control character", result.stderr)
        self._add("forged", self.base, "true", "r", "manual")
        register = self._register()
        register["operator/forged"]["title"] = f"echo a\ntouch {self.base / 'b'}"
        (self.root / "rasci.json").write_text(json.dumps(register), encoding="utf-8")
        self.assertNotIn("```bash", "\n".join(self._out("list")))
        ran = self._feed("y\n")
        self.assertIn("operator: nothing to run", ran.stdout)
        self.assertFalse((self.base / "b").exists())

    def test_a_command_that_cannot_start_leaves_the_queue_too(self):
        gone = self.base / "gone"
        gone.mkdir()
        self._add("gone", gone, "true", "r", "manual")
        gone.rmdir()
        result = self._feed("y\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"failed operator/gone: no start (ENOENT); listed as FAILED until added again or dismissed, the error went to One queued as a call; {self.WAKE}", result.stdout)
        self.assertEqual(self._register()["operator/gone"]["failed"], {"why": "no start (ENOENT)", "where": ""})
        self.assertEqual(self._messages(), [("call", "Operator", ["One"], (
            f"Operator ran operator/gone (true in {gone}); it failed with no start (ENOENT) and stays listed as FAILED. "
            "It wrote no output. Find the cause, then queue the corrected command with operator.py add gone, or drop the step with operator.py dismiss gone."
        ))])

    def test_run_needs_shell(self):
        self._add("x", self.base, "true", "r", "manual")
        result = subprocess.run(
            [sys.executable, str(OPERATOR), "run"], input="y\n", capture_output=True, text=True,
            env=self.env, cwd=self.tmp.name, check=False, timeout=RUN_SECONDS,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("SHELL is not set", result.stderr)


if __name__ == "__main__":
    unittest.main()
