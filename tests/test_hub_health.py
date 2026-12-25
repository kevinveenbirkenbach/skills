"""The health check asks a real question, ends a silent hub, and the next start says so (431)."""

from __future__ import annotations

import contextlib
import http.server
import importlib
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
import urllib.request
from pathlib import Path

import yaml
from hub_engines import OPERATOR_VOICE, write_engines
from hub_support import HOST_STATE, HUB
from kvb_orchestrator import lastrun

health = importlib.import_module("health")
DEAF = """
import signal, socket, sys, time
signal.signal(signal.SIGTERM, signal.SIG_IGN)
listener = socket.create_server(("127.0.0.1", 0))
print(listener.getsockname()[1], flush=True)
time.sleep(120)
"""


class Refusing(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_error(401)

    def log_message(self, *_args: object) -> None:
        return


class Slow(Refusing):
    def do_GET(self) -> None:
        time.sleep(4)
        with contextlib.suppress(OSError):
            self.send_error(401)


class TestHealthCheck(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state, self.scratch = Path(tmp.name) / "state", Path(tmp.name) / "scratch"
        for folder in (self.state, self.scratch):
            folder.mkdir()
        for name, value in (("ANSWER_SECONDS", 0.3), ("GRACE", 0.3)):
            patch = unittest.mock.patch.object(health, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def deaf(self) -> subprocess.Popen:
        """Returns:
            A process that takes connections, never answers and ignores TERM,
            named to the health check as the hub.
        """
        process = subprocess.Popen([sys.executable, "-c", DEAF], stdout=subprocess.PIPE, text=True)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait, 10)
        self.addCleanup(process.kill)
        self.named(process.pid, int(process.stdout.readline()), health.STARTING)
        return process

    def named(self, pid: int, port: int, age: float) -> None:
        """Args:
            pid: the process the health check takes for the hub.
            port: the port it asks.
            age: seconds since that hub started.
        """
        lastrun.watched(self.scratch, port, f"127.0.0.1:{port}")
        run = self.scratch / lastrun.RUN
        run.write_text(json.dumps({**json.loads(run.read_text(encoding="utf-8")), "pid": pid, "began": time.monotonic() - age}), encoding="utf-8")

    def silent_for(self, seconds: float) -> None:
        (self.scratch / lastrun.SILENT).write_text(json.dumps({"since": time.monotonic() - seconds, "at": time.time() - seconds}), encoding="utf-8")

    def spared(self, hub: subprocess.Popen, cause: str) -> None:
        """Args:
            hub: a deaf() hub silent for long enough.
            cause: why two checks in a row leave it alone with one notice.
        """
        self.assertEqual(health.main(self.state, self.scratch), 1)
        notice = lastrun.read(self.state / lastrun.NOTICE)
        self.assertEqual((notice["title"], notice["cause"]), (lastrun.SILENCE, cause))
        self.assertEqual(health.main(self.state, self.scratch), 1)
        self.assertEqual(lastrun.read(self.state / lastrun.NOTICE), notice)
        self.assertIsNone(hub.poll())
        self.assertEqual(lastrun.left_behind(self.state), {})

    def test_a_hub_that_started_lately_is_left_alone_with_a_notice_and_an_older_one_is_ended(self):
        hub = self.deaf()
        port = lastrun.read(self.scratch / lastrun.RUN)["port"]
        self.named(hub.pid, port, health.STARTING - 60)
        self.silent_for(health.PATIENCE)
        self.spared(hub, lastrun.STARTED_LATELY.format(health.STARTING // 60))
        self.named(hub.pid, port, health.STARTING)
        self.silent_for(health.PATIENCE)
        health.main(self.state, self.scratch)
        self.assertEqual(hub.wait(10), -signal.SIGKILL)

    def test_a_hub_ended_lately_is_left_alone_with_a_notice_and_ended_again_after_the_rest(self):
        first = self.deaf()
        self.silent_for(health.PATIENCE)
        health.main(self.state, self.scratch)
        self.assertEqual(first.wait(10), -signal.SIGKILL)
        (self.state / lastrun.RUNNING).unlink()
        second = self.deaf()
        self.silent_for(health.PATIENCE)
        self.spared(second, lastrun.ENDED_LATELY.format(health.REST // 60))
        rested = time.time() - health.REST - 1
        os.utime(self.state / lastrun.ENDED, (rested, rested))
        health.main(self.state, self.scratch)
        self.assertEqual(second.wait(10), -signal.SIGKILL)

    def test_an_end_that_cannot_be_noted_ends_nothing(self):
        hub = self.deaf()
        self.silent_for(health.PATIENCE)
        with unittest.mock.patch.object(Path, "touch", side_effect=OSError("disk full")), self.assertRaises(OSError):
            health.main(self.state, self.scratch)
        self.assertIsNone(hub.poll())

    def test_a_hub_that_takes_the_connection_but_never_answers_is_ended_only_after_the_patience(self):
        hub = self.deaf()
        self.assertEqual(health.main(self.state, self.scratch), 1)
        self.silent_for(health.PATIENCE - 60)
        self.assertEqual(health.main(self.state, self.scratch), 1)
        self.assertEqual([(self.state / name).exists() for name in (lastrun.ENDED, lastrun.NOTICE)], [False, False])
        self.assertIsNone(hub.poll())
        self.silent_for(health.PATIENCE)
        self.assertEqual(health.main(self.state, self.scratch), 1)
        self.assertEqual(hub.wait(10), -signal.SIGKILL)
        left = lastrun.left_behind(self.state)
        self.assertNotIn(left["cause"], (lastrun.KILLED, lastrun.SWITCHED_OFF))
        self.assertAlmostEqual(left["at"], time.time() - health.PATIENCE, delta=30)

    def test_any_answer_is_a_sign_of_life_and_starts_the_patience_anew(self):
        server = http.server.HTTPServer(("127.0.0.1", 0), Refusing)
        thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.named(os.getpid(), server.server_address[1], health.STARTING)
        self.silent_for(health.PATIENCE * 2)
        with unittest.mock.patch.object(lastrun, "ended", side_effect=AssertionError("ended a hub that answers")):
            self.assertEqual(health.main(self.state, self.scratch), 0)
        self.assertFalse((self.scratch / lastrun.SILENT).exists())

    def test_before_the_hub_named_itself_nothing_is_ended(self):
        self.silent_for(health.PATIENCE * 2)
        with unittest.mock.patch.object(lastrun, "ended", side_effect=AssertionError("ended an unknown process")):
            self.assertEqual(health.main(self.state, self.scratch), 1)


class TestCheckTimes(unittest.TestCase):
    def test_docker_gives_the_longest_check_five_seconds_more_than_it_takes(self):
        check = yaml.safe_load((HUB / "compose.yml").read_text(encoding="utf-8"))["services"]["hub"]["healthcheck"]
        self.assertGreaterEqual(int(check["timeout"].removesuffix("s")), health.ANSWER_SECONDS + health.GRACE + 5)

    def test_an_answer_after_four_seconds_is_a_sign_of_life(self):
        server = http.server.HTTPServer(("127.0.0.1", 0), Slow)
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.assertTrue(health.answers(server.server_address[1], "127.0.0.1"))


class TestLastRun(unittest.TestCase):
    def test_another_boot_and_a_lost_run_of_this_boot_name_different_causes(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            self.assertEqual(lastrun.left_behind(state), {})
            for boot, cause in ((lastrun.boot(), lastrun.KILLED), ("another", lastrun.SWITCHED_OFF)):
                (state / lastrun.RUNNING).write_text(json.dumps({"boot": boot}), encoding="utf-8")
                self.assertEqual(lastrun.left_behind(state)["cause"], cause)


class TestStoppedHub(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        for name in ("council", "pages", "state", "projects", "timers", "kept", "skills"):
            (self.base / name).mkdir()
        self.engines = write_engines(self.base)
        with socket.create_server(("127.0.0.1", 0)) as free:
            self.port = free.getsockname()[1]

    def started(self) -> subprocess.Popen:
        """Returns:
            The hub as the container starts it, once the health check calls
            it healthy.
        """
        base, state = self.base, self.base / "state"
        places = {"council": base / "council", "pages": base / "pages", "state": state, "host-state": HOST_STATE, "skills": base / "skills", "transcripts": base / "projects", "templates": HUB / "templates",
                  "tree-file": base / "tree.json", "timers": base / "timers", "kept": base / "kept", "vendor": HUB / "vendor", "cleanup": state / "cleanup", "offices": state / "offices", "approvers": base / "approvers.json"}
        engines = {"piper": self.engines.piper, "voices": self.engines.voices, "operator-voice": OPERATOR_VOICE, "whisper": self.engines.whisper, "whisper-model": self.engines.whisper_model, "scratch": self.engines.scratch}
        others = {"bind": "127.0.0.1", "listen-port": self.port, "public-port": self.port, "principal-port": 0, "llm-url": "", "llm-model": "", "llm-key-file": os.devnull, "speech-url": "", "speech-key-file": os.devnull}
        argv = [str(part) for name, value in {**places, **engines, **others}.items() for part in (f"--{name}", value)]
        hub = subprocess.Popen([sys.executable, str(HUB / "server.py"), *argv], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(hub.wait, 10)
        self.addCleanup(hub.kill)
        until = time.monotonic() + 60
        while health.main(state, self.engines.scratch) != 0:
            self.assertIsNone(hub.poll())
            self.assertLess(time.monotonic(), until)
            time.sleep(0.2)
        return hub

    def asked(self, path: str) -> dict:
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=30) as response:
            return json.load(response)

    def stopped_rows(self) -> list[str]:
        return [event["text"] for event in self.asked("/api/events?kinds=run")["events"]]

    def ended(self, hub: subprocess.Popen, number: int) -> None:
        hub.send_signal(number)
        hub.wait(20)

    def test_only_a_start_after_no_clean_stop_says_so_once_in_the_stream_and_the_state(self):
        hub = self.started()
        self.assertEqual((self.asked("/api/state")["stopped"], self.stopped_rows()), ({}, []))
        self.ended(hub, signal.SIGTERM)
        hub = self.started()
        self.assertEqual((self.asked("/api/state")["stopped"], self.stopped_rows()), ({}, []))
        self.ended(hub, signal.SIGKILL)
        hub = self.started()
        stopped = self.asked("/api/state")["stopped"]
        self.assertAlmostEqual(stopped["at"], time.time(), delta=60)
        [row] = self.stopped_rows()
        self.assertIn(stopped["cause"], row)
        self.ended(hub, signal.SIGTERM)
        self.started()
        self.assertEqual((self.asked("/api/state")["stopped"], self.stopped_rows()), (stopped, [row]))


if __name__ == "__main__":
    unittest.main()
