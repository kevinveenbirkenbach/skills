from __future__ import annotations

import collections
import contextlib
import importlib.util
import io
import os
import re
import subprocess
import sys
import threading
import time
from unittest import TestCase, main, mock

from _hub_history import Size, write_history
from hub_case import HubCase
from hub_support import REPO_ROOT, server
from kvb_orchestrator.errors import ToolError
from stubs import STUBS, stub

SCRIPT = REPO_ROOT / "scripts" / "hub" / "profile.py"
START = SCRIPT.with_suffix(".sh")
EACH = 2000
LONG = Size(jobs=EACH, reviews=EACH, asks=EACH, stale=EACH // 3, decisions=EACH, messages=EACH, news=300, history=300, tasks=100, live=3, output=60)
IDENT = "0123456789abcdef"
ROW = re.compile(r" +(\d+) +(\d+) +([\d.]+) +([\d.]+)  GET (\S+)")
WATCHED_SECONDS = 1.5


def loaded() -> object:
    spec = importlib.util.spec_from_file_location("hub_profile", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


hub_profile = loaded()


class TestMeter(TestCase):
    def test_a_program_the_hub_started_counts_with_the_hub(self):
        meter = hub_profile.Meter(os.getpid())
        before = meter.seconds()
        subprocess.run([sys.executable, str(STUBS / "hub" / "profile" / "third.py")], check=True)
        self.assertGreaterEqual(meter.seconds() - before, 0.25)


class TestReport(TestCase):
    def report(self, asked: dict[tuple[str, str], int], cost: dict[str, float], refused: dict[str, int]) -> list[str]:
        return hub_profile.report(hub_profile.Watched(collections.Counter(asked), 2.0, 30.0), cost, refused)

    def test_a_cheap_answer_asked_often_stands_above_a_dear_one_asked_once(self):
        lines = self.report({("GET", "/api/state"): 30, ("GET", "/api/tree"): 1}, {"/api/tree": 0.2, "/api/state": 0.05}, {})
        rows = [ROW.fullmatch(line).groups() for line in lines if ROW.fullmatch(line)]
        self.assertEqual(rows, [("3000", "75", "60.0", "50.0", "/api/state"), ("400", "10", "2.0", "200.0", "/api/tree")])
        self.assertIn("85 %", lines[4])

    def test_a_request_nobody_measured_is_named_with_its_reason(self):
        lines = self.report({("GET", "/api/state"): 1, ("GET", "/api/board"): 2, ("POST", "/api/ask"): 3}, {"/api/state": 0.1}, {"/api/board": 401})
        self.assertEqual([line.split(maxsplit=1)[1] for line in lines[-2:]], ["POST /api/ask (not asked)", "GET /api/board (answered 401)"])

    def test_an_id_in_an_address_is_not_printed_and_counts_with_its_kind(self):
        log = f'h - - [t] "GET /api/voice/{IDENT}" 200 -\nh - - [t] "GET /api/voice/{IDENT[::-1]}" 200 -\nTraceback "GET /half'
        self.assertEqual(hub_profile.requests_of(log), {("GET", "/api/voice/*"): 2})


class TestProfile(HubCase):
    def new_hub(self) -> object:
        write_history(LONG, self.state, self.council, time.time())
        return super().new_hub()

    def setUp(self):
        super().setUp()
        self.log = self.state.parent / "hub.log"
        self.log.touch()
        lock = threading.Lock()

        def kept(handler: server.Handler, line: str, *values: object) -> None:
            with lock, self.log.open("a", encoding="utf-8") as log:
                log.write(f"{handler.address_string()} - - [{handler.log_date_time_string()}] {line % values}\n")

        for patch in (mock.patch.object(server.Handler, "log_message", kept), mock.patch.object(hub_profile, "SHARED_SECONDS", 0)):
            patch.start()
            self.addCleanup(patch.stop)

    def profile(self, *asked: str) -> tuple[int, str, str]:
        """Args:
            asked: what an open page asks for while the hub is watched.

        Returns:
            The exit code of the script and what it printed.
        """
        page = threading.Timer(WATCHED_SECONDS / 10, lambda: [self.get(path) for path in asked])
        out, err = io.StringIO(), io.StringIO()
        page.start()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = hub_profile.main([str(self.port), str(os.getpid()), str(WATCHED_SECONDS), "cat", str(self.log)])
        page.join()
        return code, out.getvalue(), err.getvalue()

    def test_the_request_that_reads_a_long_history_stands_first(self):
        self.assertGreaterEqual(LONG.stored(), 10000)
        code, printed, _ = self.profile("/api/limits", "/api/state?since=0", "/api/limits", "/api/runner/jobs")
        rows = {found[5]: float(found[4]) for found in ROW.finditer(printed)}
        self.assertEqual((code, list(rows)), (0, ["/api/state", "/api/limits"]))
        self.assertGreater(rows["/api/state"], rows["/api/limits"])
        self.assertIn("GET /api/runner/jobs (not asked)", printed)

    def test_a_hub_nobody_asked_anything_leaves_nothing_to_measure(self):
        code, printed, said = self.profile()
        self.assertEqual((code, printed), (1, ""))
        self.assertIn("open the hub in a browser", said)

    def test_the_start_script_finds_the_port_the_process_and_the_log_of_the_hub(self):
        home, programs = self.state.parent / "home", self.state.parent / "programs"
        placed = home / ".local" / "share" / "kvb-orchestrator"
        placed.mkdir(parents=True)
        programs.mkdir()
        (placed / ".env").write_text(f"KVB_ORCHESTRATOR_PORT={self.port}\n", encoding="utf-8")
        stub("hub/profile/docker.sh", programs / "docker")
        stub("hub/profile/pgrep.sh", programs / "pgrep")
        env = {**os.environ, "HOME": str(home), "PATH": f"{programs}:{os.environ['PATH']}", "HUB_LOG": str(self.log), "HUB_PID": str(os.getpid())}
        with mock.patch.object(type(self.httpd.hub), "wip_view", side_effect=ToolError("no agent works")):
            self.get("/api/wip")
            done = subprocess.run(["bash", str(START), "1"], env=env, capture_output=True, text=True, check=False)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("GET /api/wip (answered 400)", done.stdout)

    def test_the_hub_answers_every_address_it_may_ask(self):
        self.assertEqual({path: status for path in sorted(hub_profile.READS) if (status := self.get(path)[0]) != 200}, {})


if __name__ == "__main__":
    main()
