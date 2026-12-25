from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from stubs import stub

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "skills" / "kvb-agent-optimize" / "scripts" / "graph.py"
GIT = shutil.which("git")
TASK = "work/code-graph-index"
FAKE_BINARY = """import json, os, sys, time
refused = {"refuse": "async", "vanish": "status"}
daemon_file = os.environ.get("FAKE_DAEMON_FILE")
mode = open(daemon_file).read().strip() if daemon_file else os.environ.get("FAKE_DAEMON", "none")
def log(entry):
    with open(os.environ["FAKE_SERVER_LOG"], "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\\n")
if sys.argv[1:] == ["daemon", "start"]:
    log({"daemon": "start"})
    if daemon_file and mode != "session":
        open(daemon_file, "w").write("permanent")
    sys.exit(0)
if sys.argv[1:] == ["daemon", "status"]:
    lines = {
        "permanent": "daemon: active (permanent)",
        "session": "daemon: active (session-managed)",
        "other": "daemon: up, pid 7",
    }
    print(lines.get(mode, "daemon: not running"))
    sys.exit(0 if mode in lines else 1)
log({"cwd": os.getcwd()})
server = os.environ.get("FAKE_SERVER", "block")
if server == "block":
    deadline = time.time() + 30
    while not os.path.exists(os.environ["FAKE_RELEASE"]) and time.time() < deadline:
        time.sleep(0.05)
    sys.exit(0)
for line in sys.stdin:
    request = json.loads(line)
    params = request.get("params") or {}
    log({"method": request.get("method"), "name": params.get("name"), "arguments": params.get("arguments")})
    if "id" not in request or server == "silent":
        continue
    result = {"protocolVersion": "2025-06-18", "capabilities": {}}
    if request["method"] == "tools/call" and refused.get(server) == ("status" if params["arguments"].get("status") else "async"):
        result = {"content": [{"type": "text", "text": "daemon index job limit reached; async requests do not queue"}], "isError": True}
    elif request["method"] == "tools/call":
        arguments = params["arguments"]
        state = "queued"
        if arguments.get("status"):
            state = {"serve": "succeeded", "fail": "failed", "running": "running"}[server]
            if state == "succeeded":
                open(os.path.join(os.environ["CBM_CACHE_DIR"], os.environ["FAKE_PROJECT"] + ".db"), "w").close()
        result = {"content": [{"type": "text", "text": json.dumps({"state": state})}]}
    print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}), flush=True)
"""
FAKE_WATCH = """import os, sys
with open(os.environ["FAKE_WATCH_LOG"], "a", encoding="utf-8") as log:
    log.write(" ".join(sys.argv[1:]) + "\\n")
if sys.argv[1:] != ["status"]:
    time.sleep(5)
    sys.exit(3)
stage = os.environ.get("FAKE_MEMORY", "ok")
print(f"stage=ok free=100.0GB total=200.0GB samples=3 age=5s memory={stage} (MemAvailable 50 %)")
"""
FAKE_QUEUE = """import json, os, subprocess, sys, time
argv = sys.argv[1:]
with open(os.environ["FAKE_QUEUE_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(argv) + "\\n")
if "--session" not in argv[:argv.index("--")]:
    sys.exit(2)
if os.environ.get("FAKE_QUEUE_REFUSE") == "1":
    print("queue: work/code-graph-index is no open task of the kvb-org-rasci register", file=sys.stderr)
    sys.exit(2)
if os.environ.get("FAKE_QUEUE_RUN") == "1":
    sys.exit(subprocess.run(argv[argv.index("--") + 1:]).returncode)
deadline = time.time() + 30
while not os.path.exists(os.environ["FAKE_RELEASE"]) and time.time() < deadline:
    time.sleep(0.05)
"""
FAKE_OPERATOR = """import json, os, sys, time
with open(os.environ["FAKE_OPERATOR_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
if "--session" not in sys.argv:
    sys.exit(2)
deadline = time.time() + float(os.environ.get("FAKE_OPERATOR_SLEEP", "0"))
while time.time() < deadline and not os.path.exists(os.environ["FAKE_RELEASE"]):
    time.sleep(0.05)
"""


def load_graph():
    spec = importlib.util.spec_from_file_location("kvb_code_graph", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines() if path.is_file() else []


def wait_for(predicate, seconds: float = 30) -> bool:
    deadline = time.monotonic() + seconds
    while not predicate() and time.monotonic() < deadline:
        time.sleep(0.1)
    return predicate()


@unittest.skipUnless(GIT, "git not installed")
class CodeGraphCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.release = self.tmp / "release"
        self.addCleanup(self._release)
        self.cache = self.tmp / "cache"
        self.cache.mkdir()
        self.state = self.tmp / "state"
        bin_dir = self._install_fakes()
        self.unit = self.tmp / ".config" / "systemd" / "user" / "kvb-code-graph.service"
        self.unit.parent.mkdir(parents=True)
        self.unit.write_text("[Unit]\n", encoding="utf-8")
        self.config = self.tmp / "config.json"
        self.write_config({"queue_file_threshold": 5, "queue_task": TASK})
        self.logs = {name: self.tmp / f"{name}.log" for name in ("server", "systemctl", "watch", "queue", "operator")}
        self.env = self._fake_env(bin_dir)

    def _install_fakes(self) -> Path:
        """Returns:
            The bin directory with the fake binary and systemctl.
        """
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        self.binary = bin_dir / "codebase-memory-mcp"
        self.binary.write_text(f"#!{sys.executable}\n{FAKE_BINARY}", encoding="utf-8")
        self.binary.chmod(0o755)
        stub("skills/graph/systemctl.sh", bin_dir / "systemctl")
        self.skills = self.tmp / "skills"
        for path, body in (
            ("kvb-org-queue/scripts/queue.py", FAKE_QUEUE),
            ("kvb-org-organize/scripts/watch.py", f"import time\n{FAKE_WATCH}"),
            ("kvb-org-operator/scripts/operator.py", FAKE_OPERATOR),
        ):
            (self.skills / path).parent.mkdir(parents=True)
            (self.skills / path).write_text(body, encoding="utf-8")
        return bin_dir

    def _fake_env(self, bin_dir: Path) -> dict[str, str]:
        return {
            "PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}",
            "HOME": str(self.tmp),
            "GIT_CEILING_DIRECTORIES": str(self.tmp),
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.org",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.org",
            "CBM_CACHE_DIR": str(self.cache),
            "KVB_CODE_GRAPH_STATE": str(self.state),
            "KVB_CODE_GRAPH_BIN": str(self.binary),
            "KVB_CODE_GRAPH_SKILLS": str(self.skills),
            "KVB_CODE_GRAPH_CONFIG": str(self.config),
            "FAKE_RELEASE": str(self.release),
            "FAKE_SERVER_LOG": str(self.logs["server"]),
            "FAKE_SYSTEMCTL_LOG": str(self.logs["systemctl"]),
            "FAKE_WATCH_LOG": str(self.logs["watch"]),
            "FAKE_QUEUE_LOG": str(self.logs["queue"]),
            "FAKE_OPERATOR_LOG": str(self.logs["operator"]),
            "FAKE_DAEMON": "permanent",
            "FAKE_UNIT": "active",
            "FAKE_MEMORY": "ok",
        }

    def write_config(self, data: dict) -> None:
        self.config.write_text(json.dumps(data), encoding="utf-8")

    def _git(self, cwd: Path, *args: str) -> None:
        subprocess.run([GIT, *args], cwd=cwd, env=self.env, check=True, capture_output=True)

    def _repo(self, name: str, files: int = 1, untracked: int = 0) -> Path:
        repo = self.tmp / name
        (repo / "pkg").mkdir(parents=True)
        for number in range(files):
            (repo / "pkg" / f"m{number}.py").write_text(f"def f{number}():\n    return {number}\n", encoding="utf-8")
        self._git(repo, "init", "-q")
        self._git(repo, "add", ".")
        self._git(repo, "commit", "-q", "-m", "init")
        for number in range(untracked):
            (repo / "pkg" / f"u{number}.py").write_text("x = 1\n", encoding="utf-8")
        return repo

    def _run_hook(self, event: dict, timeout: float = 60, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-I", str(SCRIPT), "hook"],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            env={**self.env, **env},
            check=False,
            timeout=timeout,
        )

    def _hook(self, session: str, cwd: Path, file_path: Path | None = None, **env: str) -> str:
        event = {"session_id": session, "cwd": str(cwd), "tool_name": "Read", "tool_input": {}}
        if file_path:
            event["tool_input"]["file_path"] = str(file_path)
        result = self._run_hook(event, **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def _log(self, root: Path, suffix: str = ".log") -> Path:
        return self.state / "logs" / f"{load_graph().project_name(str(root))}{suffix}"

    def _events(self, root: Path, kind: str) -> int:
        return sum(1 for line in lines(self._log(root)) if line.startswith(f"graph: {kind} "))

    def _inflight(self) -> dict:
        path = self.state / "inflight.json"
        return json.loads(path.read_text(encoding="utf-8") or "{}") if path.is_file() else {}

    def _release(self) -> None:
        graph = load_graph()
        with graph.locked_json(self.state / "inflight.json") as inflight:
            helpers = [entry.get("pid") for entry in inflight.values() if isinstance(entry, dict)]
        self.release.touch()
        wait_for(lambda: not any(graph.alive(pid) for pid in helpers), 15)

    def _age_deferred(self, session: str) -> None:
        path = self.state / "sessions" / f"{session}.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["deferred"] = {root: stamp - 3600 for root, stamp in data["deferred"].items()}
        path.write_text(json.dumps(data), encoding="utf-8")

    def _queue_calls(self) -> list[list[str]]:
        return [json.loads(line) for line in lines(self.logs["queue"])]

    def _queued(self, expected: int) -> int:
        wait_for(lambda: len(lines(self.logs["queue"])) >= expected, 10)
        time.sleep(0.3)
        return len(lines(self.logs["queue"]))

    def _calls(self) -> list[dict]:
        return [json.loads(line) for line in lines(self.logs["server"])]
