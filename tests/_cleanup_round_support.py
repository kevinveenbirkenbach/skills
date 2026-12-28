from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest.mock
from collections.abc import Callable
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CLEANUP = REPO_ROOT / "skills" / "kvb-org-queue-cleanup" / "scripts" / "cleanup.py"
SESSIONS = {"s0": "Main", "s1": "Skills", "s2": "IAM"}
WINDOW = 900
HOLD = (
    "import ctypes, fcntl, struct, subprocess, sys\n"
    "ctypes.CDLL(None).prctl(1, 9)\n"
    "handle = open(sys.argv[1], 'a')\n"
    "if sys.argv[2] == 'posix':\n"
    "    fcntl.lockf(handle, fcntl.LOCK_EX)\n"
    "elif sys.argv[2] == 'ofd':\n"
    "    fcntl.fcntl(handle, fcntl.F_OFD_SETLK, struct.pack('hhqqi4x', fcntl.F_WRLCK, 0, 0, 0, 0))\n"
    "else:\n"
    "    fcntl.flock(handle, fcntl.LOCK_EX)\n"
    "if sys.argv[2] == 'child':\n"
    "    subprocess.Popen([sys.executable, '-c', 'import sys; sys.stdin.read()'], pass_fds=[handle.fileno()])\n"
    "print('ready', flush=True)\n"
    "sys.stdin.read()\n"
)


def _load(path: Path):
    spec = importlib.util.spec_from_file_location(f"{path.stem}_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeClock:
    def __init__(self, wall: float, hook: Callable[[float], None]):
        self.wall, self.mono, self.hook = wall, 0.0, hook

    def time(self) -> float:
        return self.wall

    def monotonic(self) -> float:
        return self.mono

    def sleep(self, seconds: float) -> None:
        self.hook(seconds)
        self.wall += seconds
        self.mono += seconds


class QueueCleanupCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.root = base / "council"
        self.holds = self.root / "holds"
        self.holds.mkdir(parents=True, mode=0o700)
        self.home = base / "home"
        sessions = self.home / ".claude" / "sessions"
        sessions.mkdir(parents=True)
        for sid, name in SESSIONS.items():
            (sessions / f"{sid}.json").write_text(json.dumps({"sessionId": sid, "name": name}), encoding="utf-8")
        self.kept = self.home / ".local" / "state" / "agents-council"
        self.kept.mkdir(parents=True, mode=0o700)
        env = unittest.mock.patch.dict(os.environ, {
            "AGENTS_COUNCIL_ROOT": str(self.root), "HOME": str(self.home), "AGENTS_COUNCIL_CONFIG": str(base / "config.json"),
        })
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        self.cleanup = _load(CLEANUP)
        self.last = WINDOW // self.cleanup.POLL_SECONDS - 1
        self.clock = FakeClock(float(int(time.time())), self.tick)
        for module in (self.cleanup, self.cleanup.radio):
            patch = unittest.mock.patch.object(module, "time", self.clock)
            patch.start()
            self.addCleanup(patch.stop)
        self.actions: dict[tuple[str, int], Callable[[], object]] = {}
        self.jumps: dict[tuple[str, int], tuple[float, float]] = {}
        self.slept: list[tuple[str, float]] = []
        self.seq = 0
        self.chair("s0")

    def tick(self, seconds: float) -> None:
        phase = self.state()["phase"]
        step = (phase, sum(p == phase for p, _ in self.slept))
        self.slept.append((phase, seconds))
        if step in self.actions:
            self.actions[step]()
        if step in self.jumps:
            wall, mono = self.jumps[step]
            self.clock.wall += wall
            self.clock.mono += mono

    def state(self) -> dict:
        return json.loads((self.kept / "queue-cleanup.json").read_text(encoding="utf-8"))

    def write_state(self, state: dict) -> None:
        (self.kept / "queue-cleanup.json").write_text(json.dumps(state), encoding="utf-8")

    def chair(self, session: str) -> None:
        office = self.root / "chair"
        office.mkdir(exist_ok=True)
        claim = {"office": "chair", "session": session, "runtime": "claude-code", "name": SESSIONS.get(session),
                 "beat": time.time(), "work": "chair"}
        (office / "claim.json").write_text(json.dumps(claim), encoding="utf-8")

    def entry(self, status: str, born: float = 0) -> dict:
        self.seq += 1
        return {
            "id": f"test-{self.seq}", "seq": self.seq, "kind": "test", "task": "work/a", "need_gb": 0, "hotfix": None,
            "workdir": f"/w{self.seq}", "session": "s1", "name": "Skills", "lock": f"{self.seq}-{time.time_ns() + int(born * 1e9)}",
            "host": False, "pid": 1, "pid_start": None, "child": None, "child_start": None, "status": status,
            "enqueued": time.time(), "granted": None, "cmd": "true",
        }

    def lock_file(self, entry: dict) -> Path:
        return self.holds / f"{entry['lock']}.lock"

    def holder(self, path: Path, mode: str = "flock") -> subprocess.Popen:
        proc = subprocess.Popen([sys.executable, "-c", HOLD, str(path), mode], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.stdin.close)
        self.addCleanup(proc.stdout.close)
        self.assertEqual(proc.stdout.readline(), "ready\n")
        return proc

    def kill(self, proc: subprocess.Popen) -> None:
        proc.kill()
        proc.wait()

    def held(self, status: str, mode: str = "flock") -> dict:
        entry = self.entry(status)
        self.holder(self.lock_file(entry), mode)
        return entry

    def dead(self, status: str, born: float = 0) -> dict:
        entry = self.entry(status, born)
        self.kill(self.holder(self.lock_file(entry)))
        return entry

    def queue(self, *entries: object) -> None:
        (self.root / "queue.json").write_text(json.dumps({"seq": self.seq, "entries": list(entries)}), encoding="utf-8")

    def entries(self) -> list[object]:
        return json.loads((self.root / "queue.json").read_text(encoding="utf-8"))["entries"]

    def rows(self) -> list[dict]:
        news = self.root / "news.jsonl"
        return [json.loads(line) for line in news.read_text(encoding="utf-8").splitlines()] if news.exists() else []

    def classes(self) -> list[str]:
        return [row["class"] for row in self.rows()]

    def register(self) -> dict:
        return json.loads((self.root / "rasci.json").read_text(encoding="utf-8"))["queue-cleanup"]

    def cli(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = self.cleanup.main(list(args))
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue(), err.getvalue()

    def round(self) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = self.cleanup.run_round(WINDOW, self.clock)
        return code, out.getvalue()

    def ends(self, out: str, tail: str) -> None:
        self.assertTrue(out.endswith(tail + "\n"), out)

    def at_the_close(self, action: Callable[[], None]) -> tuple[int, str, str]:
        original = self.cleanup.top_chair

        def chair_then_act() -> tuple[str | None, str]:
            if (self.kept / "queue-cleanup.json").exists() and self.state()["phase"] == "closing":
                action()
            return original()

        out, err = io.StringIO(), io.StringIO()
        with unittest.mock.patch.object(self.cleanup, "top_chair", chair_then_act), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.cleanup.run_round(WINDOW, self.clock)
        return code, out.getvalue(), err.getvalue()
