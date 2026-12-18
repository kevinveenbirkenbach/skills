"""Exercise the kvb-org-queue grant order, its history learning and its hold, list, history, cancel and block commands."""

from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
MULTILINE_COMMANDS = json.loads((REPO_ROOT / "tests" / "fixtures" / "queue" / "multiline-commands.json").read_text(encoding="utf-8"))
QUEUE = REPO_ROOT / "skills" / "kvb-org-queue" / "scripts" / "queue.py"
HISTORY = REPO_ROOT / "skills" / "kvb-org-queue" / "scripts" / "history.py"
GATES = REPO_ROOT / "skills" / "kvb-check-gate" / "scripts" / "gates.py"
NOW = 1_800_000_000.0
HOUR = 3600
OPEN_MEMORY = {
    "available": -1, "swap_free": -1, "psi_some": 1000, "psi_full": 1000, "swap_out_mb_min": 1e9, "container_swap_gb": 1e9,
}
BASE = {
    "free_gb": 100.0,
    "floor": 10.0,
    "stage": "ok",
    "memory": "ok",
    "silenced": False,
    "slot_limits": {"test": 5, "deploy": 1},
    "band": {"low": {"ram": 75, "cpu": 100}, "high": {"ram": 75, "cpu": 100}},
    "ranks": {"work/a": 0, "work/b": 1, "work/c": 2},
    "agents": {},
    "loaded": {},
    "exclusive": set(),
    "light": set(),
    "drain": None,
    "now": NOW,
}
CHILD = (
    "import json, os, sys, time\n"
    "deadline = time.monotonic() + 20\n"
    "while True:\n"
    "    with open(sys.argv[1], encoding='utf-8') as handle:\n"
    "        entries = json.load(handle)['entries']\n"
    "    if (entries and entries[0]['child'] == os.getpid()) or time.monotonic() > deadline:\n"
    "        break\n"
    "    time.sleep(0.05)\n"
    "with open(sys.argv[2], 'w', encoding='utf-8') as out:\n"
    "    json.dump(entries, out)\n"
    "sys.exit(7)\n"
)


def _load(path: Path):
    spec = importlib.util.spec_from_file_location(f"{path.stem}_under_test", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@contextlib.contextmanager
def everywhere(queue: object, name: str, new: object = mock.DEFAULT, **kwargs: object):
    """Args:
        queue: the loaded queue.py.
        name: a name queue.py and some of its parts under core/ bind.
        new, kwargs: as for mock.patch.object.
    Yields:
        The one replacement every binding of name shares.
    """
    with mock.patch.object(queue, name, new, **kwargs) as patched, contextlib.ExitStack() as stack:
        for loaded in queue.parts.values():
            if name in vars(loaded):
                stack.enter_context(mock.patch.object(loaded, name, patched))
        yield patched


def history_row(seq: int, **fields: object) -> dict:
    return {
        "id": f"r{seq}", "kind": "test", "signature": "make test", "workdir": "/w", "start": NOW - 600, "end": NOW,
        "minutes": 10.0, "exit": 0, "free_before_gb": 50.0, "min_free_gb": 49.0, "disk_gb": 1.0, "mem_before": 20.0,
        "mem_max": 30.0, "cpu_before": 10.0, "cpu_max": 40.0, "concurrent": 0, **fields,
    }


def job(seq: int, **fields: object) -> dict:
    return {
        "id": f"j{seq}", "seq": seq, "kind": "test", "task": "work/a", "need_gb": 1, "hotfix": None,
        "workdir": f"/w{seq}", "name": "s1", "status": "waiting", "enqueued": NOW, **fields,
    }


def idle() -> tuple[bool, list]:
    return False, []


def stored(seq: int, status: str, holder: tuple[int, str | None], child: tuple[int | None, str | None]) -> dict:
    """Args:
        seq: the entry's sequence number.
        status: waiting or active.
        holder: (the hold's pid, its start identity).
        child: (the command's pid, its start identity), (None, None) before it runs.
    """
    return {
        "id": f"test-{seq}", "seq": seq, "kind": "test", "task": "work/a", "need_gb": 0, "hotfix": None,
        "workdir": f"/w{seq}", "session": "s1", "name": "s1", "pid": holder[0], "pid_start": holder[1],
        "child": child[0], "child_start": child[1], "status": status, "enqueued": time.time(),
        "granted": time.time() if status == "active" else None, "cmd": "true",
    }


class Passes:
    @classmethod
    def setUpClass(cls):
        cls.queue = _load(QUEUE)

    def run_pass(self, entries: list[dict], **overrides: object) -> tuple[dict, str | None, list[dict]]:
        footprints = {e["id"]: {"ram": 0, "cpu": 0} for e in entries} | overrides.pop("footprints", {})
        load = {r: sum(footprints[e["id"]][r] for e in entries if e["status"] == "active") for r in ("ram", "cpu")}
        fields = {**BASE, "footprints": footprints, "load": load, **overrides}
        trace = {"trace": fields.pop("trace")} if "trace" in fields else {}
        return self.queue.evaluate(entries, self.queue.Pass(**fields), **trace)

    def decide(self, entries: list[dict], **overrides: object) -> dict:
        return self.run_pass(entries, **overrides)[0]

    def sample(self, cpu: float, mem: float, admitted: float) -> object:
        return self.queue.Live(cpu=cpu, mem=mem, admitted=admitted, now=NOW)


def scratch(case: object) -> Path:
    """Returns:
        A fresh directory holding an empty council and home, removed at the
        cleanup of case.
    """
    tmp = tempfile.TemporaryDirectory()
    case.addCleanup(tmp.cleanup)
    base = Path(tmp.name).resolve()
    for name in ("council", "home"):
        (base / name).mkdir()
    return base


class Commands:
    def setUp(self):
        self.base = scratch(self)
        self.root = self.base / "council"
        home = self.base / "home"
        self.history_file = self.root / "queue-history.jsonl"
        self.kept = home / ".local" / "state" / "agents-council" / "queue-history.jsonl"
        self.config = self.base / "config.json"
        self.proc = self.base / "proc"
        self.proc.mkdir()
        (self.proc / "meminfo").write_text("MemTotal: 16000000 kB\nMemAvailable: 12000000 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n", encoding="utf-8")
        quiet = {"KVB_PROC_ROOT": str(self.proc), "KVB_CGROUP_ROOT": str(self.base / "cgroup")}
        self.enterContext(mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": str(self.root), "AGENTS_COUNCIL_CONFIG": str(self.config), **quiet}))
        self.cfg = {
            "disk": str(self.base),
            "thresholds_gb": {"warn": 0, "stop": 0, "critical": 0},
            "projection_minutes": 30,
            "slot_need_gb": {"test": 0.001, "deploy": 0},
            "slot_limits": {"test": 1, "deploy": 1},
            "load_limits": {"cpu_percent": 101, "mem_percent": 101, "sample_seconds": 0.1, "band_low": 99, "band_high": 100},
            "budget_percent": {"ram": 75, "cpu": 100},
            "memory_limits": {stage: OPEN_MEMORY for stage in ("warn", "stop")},
            "heavy_commands": ["^make compose-deploy"],
            "never_block": ["^make compose-down"],
        }
        self.write_config()
        (self.root / "rasci.json").write_text(json.dumps({
            "work/a": {"roles": {}, "status": "running"},
            "work/done": {"roles": {}, "status": "done"},
            "hotfix/fix-1": {"roles": {}, "status": "running", "stage": "pr"},
        }), encoding="utf-8")
        sensor = self.base / "cool-sys" / "class" / "hwmon" / "hwmon0"
        sensor.mkdir(parents=True)
        (sensor / "name").write_text("coretemp\n", encoding="utf-8")
        (sensor / "temp1_input").write_text("40000\n", encoding="utf-8")
        self.env = {"PATH": os.environ["PATH"], "HOME": str(home), "GIT_CEILING_DIRECTORIES": str(self.base.parent), "AGENTS_COUNCIL_ROOT": str(self.root),
                    "AGENTS_COUNCIL_CONFIG": str(self.config), "CLAUDE_PROJECT_DIR": str(self.base / "project"), "KVB_QUEUE_SYS": str(self.base / "cool-sys"), **quiet}

    def write_config(self) -> None:
        self.config.write_text(json.dumps(self.cfg), encoding="utf-8")

    def write_store(self, entries: list[dict]) -> None:
        (self.root / "queue.json").write_text(json.dumps({"seq": len(entries), "entries": entries}), encoding="utf-8")

    def entries(self) -> list[dict]:
        return json.loads((self.root / "queue.json").read_text(encoding="utf-8"))["entries"]

    def write_history(self, path: Path, rows: list[dict]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    def blocked_hold(self, *command: str) -> tuple[subprocess.Popen, Path]:
        err = self.base / "hold.err"
        with open(err, "w", encoding="utf-8") as handle:
            hold = subprocess.Popen(
                [sys.executable, str(QUEUE), "hold", "--kind", "deploy", "--task", "work/a", "--session", "s1",
                 "--", *command],
                cwd=self.base, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=handle,
            )
        self.addCleanup(hold.wait)
        self.addCleanup(hold.kill)
        self.wait_for(lambda: "waits at position 1" in err.read_text(encoding="utf-8"))
        return hold, err

    def run_queue(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(QUEUE), *args], cwd=self.base, env=self.env, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=60, check=False,
        )

    def hook(self, payload: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(QUEUE), "block"], cwd=self.base, env=self.env, input=payload,
            capture_output=True, text=True, timeout=60, check=False,
        )

    def bash(self, command: str) -> int:
        return self.bash_in(command, self.base)

    def bash_in(self, command: str, cwd: Path | None) -> int:
        payload = {"tool_input": {"command": command}, **({} if cwd is None else {"cwd": str(cwd)})}
        return self.hook(json.dumps(payload)).returncode

    def wait_for(self, condition: Callable[[], bool]) -> None:
        deadline = time.monotonic() + 30
        while not condition():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.05)
