"""A GitHub with one fork and its upstream, both real local repositories."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

CLI = Path(__file__).resolve().parents[1] / "skills" / "kvb-git-update-branches" / "scripts" / "forks" / "cli.py"
UP, FORK, ID = "maker/tool", "robot/tool", 7
SILENT = {"wakeAgent": False}
MESSAGES = {
    "diverged": "DIVERGED {name} {pull}", "conflict": "CONFLICT {name} {files} {pull}",
    "identity": "IDENTITY {name}", "unreadable": "UNREADABLE {name}", "refused": "REFUSED {name}",
}


class Fault(Exception):
    pass


class GitHub:
    def __init__(self, root: Path, env: dict[str, str]) -> None:
        self.root, self.env = root, env
        self.writes, self.pulls = [], []
        self.parent = {"id": ID, "full_name": UP, "default_branch": "main"}
        self.fork = True
        self.pushes, self.others, self.others_pushes = [], [], []
        self.theirs, self.broken = 0, ""
        self.checks, self.statuses, self.runs = {}, {}, {}
        self.meanwhile = None

    def git(self, repo: str, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.root / f"{repo}.git", env=self.env, capture_output=True, text=True, check=True).stdout.strip()

    def head(self, repo: str, branch: str) -> str:
        try:
            return self.git(repo, "rev-parse", "--verify", "-q", f"refs/heads/{branch}")
        except subprocess.CalledProcessError as error:
            raise Fault(404) from error

    def share(self) -> None:
        for repo, other in ((UP, FORK), (FORK, UP)):
            self.git(repo, "fetch", "-q", str(self.root / f"{other}.git"), "+refs/heads/*:refs/net/*")

    def repo(self) -> dict:
        return {"fork": self.fork, "default_branch": "main", "parent": self.parent}

    def compare(self, pair: str) -> dict:
        self.share()
        base, tip = (side.split(":")[-1] for side in pair.split("..."))
        behind, ahead = self.git(UP, "rev-list", "--left-right", "--count", f"{base}...{tip}").split()
        fork_point = self.git(UP, "merge-base", base, tip)
        names = self.git(UP, "diff", "--name-only", "--no-renames", fork_point, tip).splitlines()
        return {"ahead_by": int(ahead), "behind_by": int(behind), "merge_base_commit": {"sha": fork_point}, "files": [{"filename": name} for name in names]}

    def listed(self, query: dict) -> list[dict]:
        return [pull for pull in reversed(self.pulls) if f"robot:{pull['head']['ref']}" == query["head"][0]][:1]

    def read(self, path: str, query: dict):
        if self.broken and re.search(self.broken, path):
            raise Fault(500)
        commit = path.split("/")[-2]
        fixed = {
            "user/repos": lambda: self.others, "search/issues": lambda: {"total_count": self.theirs}, f"repos/{FORK}": self.repo,
            f"repos/{FORK}/activity": lambda: self.pushes, "repos/robot/other/activity": lambda: self.others_pushes,
            f"repos/{FORK}/pulls": lambda: self.listed(query),
            f"repos/{UP}/commits/{commit}/check-runs": lambda: {"check_runs": self.checks.get(commit, [])},
            f"repos/{UP}/commits/{commit}/status": lambda: {"statuses": self.statuses.get(commit, [])},
            f"repos/{UP}/actions/runs": lambda: {"workflow_runs": self.runs.get(query["head_sha"][0], [])},
        }
        if path in fixed:
            return fixed[path]()
        if found := re.fullmatch(rf"repos/({UP}|{FORK})/git/ref/heads/(.+)", path):
            return {"object": {"sha": self.head(*found.groups())}}
        if found := re.fullmatch(rf"repos/{UP}/compare/(.+)", path):
            return self.compare(found[1])
        raise Fault(404)

    def write(self, method: str, path: str, body: dict):
        self.writes.append((method, path, body))
        if self.meanwhile:
            act, self.meanwhile = self.meanwhile, None
            act()
        self.share()
        if (method, path) == ("POST", f"repos/{FORK}/git/refs"):
            self.git(FORK, "update-ref", body["ref"], body["sha"], "0" * 40)
            return {}
        if method == "PATCH" and (found := re.fullmatch(rf"repos/{FORK}/git/(refs/heads/.+)", path)):
            old = self.git(FORK, "rev-parse", found[1])
            if body["force"] or self.git(FORK, "merge-base", old, body["sha"]) != old:
                raise Fault(422)
            self.git(FORK, "update-ref", found[1], body["sha"], old)
            return {}
        if (method, path) == ("POST", f"repos/{FORK}/pulls"):
            number = len(self.pulls) + 1
            pull = {"number": number, "state": "open", "merged_at": None, "body": body["body"], "html_url": f"https://hub.test/{FORK}/pull/{number}",
                    "head": {"ref": body["head"], "sha": self.head(FORK, body["head"])}}
            self.pulls.append(pull)
            return pull
        if method == "PATCH" and (found := re.fullmatch(rf"repos/{FORK}/pulls/(\d+)", path)):
            self.pulls[int(found[1]) - 1].update(body)
            return {}
        raise Fault(404)


def handler(hub: GitHub) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def answer(self) -> None:
            parts = urlsplit(self.path)
            path = parts.path.removeprefix("/")
            size = self.headers["Content-Length"]
            try:
                if size is None:
                    data = hub.read(path, parse_qs(parts.query))
                else:
                    data = hub.write(self.command, path, json.loads(self.rfile.read(int(size))))
                code = 200
            except Fault as fault:
                code, data = fault.args[0], {}
            text = json.dumps(data).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(text)))
            self.end_headers()
            self.wfile.write(text)

        do_GET = do_POST = do_PATCH = answer

        def log_message(self, *args: object) -> None:
            pass

    return Handler


class ForkCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / ".gitconfig").write_text(
            "[user]\n name = t\n email = t@example.org\n[init]\n defaultBranch = main\n[uploadpack]\n allowFilter = true\n allowAnySHA1InWant = true\n", encoding="utf-8")
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.root), "GITHUB_TOKEN": "made-up", "GIT_CONFIG_NOSYSTEM": "1"}
        self.hub = GitHub(self.root, self.env)
        self.work = self.root / "work"
        for repo in (UP, FORK):
            self.git(self.root, "init", "-q", "--bare", str(self.root / f"{repo}.git"))
        self.git(self.root, "init", "-q", str(self.work))
        self.first = self.commit("base", {"shared.txt": "one\n"})
        self.push(UP)
        self.push(FORK)
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler(self.hub))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.state = self.root / "state" / "forks.json"
        self.pin = {"upstream": UP, "id": ID, "branch": "main", "use": "own", "listed": False, "guarded": ["charter/*"]}
        self.settings = {
            "login": "robot", "api": f"http://127.0.0.1:{server.server_port}", "git": self.root.as_uri(), "active_days": 30,
            "state": str(self.state), "messages": MESSAGES, "forks": {"tool": self.pin},
        }

    def git(self, folder: Path, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=folder, env=self.env, capture_output=True, text=True, check=True).stdout.strip()

    def commit(self, message: str, files: dict[str, str]) -> str:
        for name, text in files.items():
            path = self.work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        self.git(self.work, "add", "-A")
        self.git(self.work, "commit", "-q", "-m", message)
        return self.git(self.work, "rev-parse", "HEAD")

    def push(self, repo: str) -> None:
        self.git(self.work, "push", "-q", str(self.root / f"{repo}.git"), "HEAD:refs/heads/main")

    def advance(self, repo: str, name: str, text: str) -> str:
        """Returns:
            The new commit on main of repo, whose only change is one file.
        """
        self.git(self.work, "fetch", "-q", str(self.root / f"{repo}.git"), "main")
        self.git(self.work, "checkout", "-q", "--detach", "FETCH_HEAD")
        commit = self.commit(f"{repo} {name}", {name: text})
        self.push(repo)
        return commit

    def heads(self) -> tuple[str, str]:
        return self.hub.head(UP, "main"), self.hub.head(FORK, "main")

    def refs(self, repo: str) -> str:
        return self.hub.git(repo, "for-each-ref", "refs/heads")

    def call(self, *args: str, **env: str) -> subprocess.CompletedProcess:
        config = self.root / "forks-settings.json"
        config.write_text(json.dumps(self.settings), encoding="utf-8")
        return subprocess.run([sys.executable, str(CLI), "--config", str(config), *args], env={**self.env, **env}, capture_output=True, text=True, timeout=60, check=False)

    def rows(self, code: int, *args: str) -> list[dict]:
        done = self.call(*args)
        self.assertEqual(done.returncode, code, done.stderr)
        return json.loads(done.stdout)

    def scheduled(self, command: str) -> str:
        done = self.call(command, "--all", "--schedule")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout.strip()

    def kept(self) -> dict:
        return json.loads(self.state.read_text(encoding="utf-8"))

    def pushed_now(self, ref: str) -> dict:
        return {"activity_type": "push", "ref": f"refs/heads/{ref}", "timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")}
