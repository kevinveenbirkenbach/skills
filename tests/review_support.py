from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from collections.abc import Iterator
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL = REPO_ROOT / "skills" / "kvb-code-review"
COUNCILROOT = "kvb-org-organize/scripts/councilroot.py"
NOFOLLOW = Path(COUNCILROOT).with_name("nofollow.py")
SESSIONDOOR = "kvb-org-organize/scripts/parts/sessiondoor.py"
CORES = "kvb-org-queue/scripts/cores.py"
SHELF = "kvb-check-security/scripts/shelf.py"
ACCEPTS = "kvb-check-security/scripts/accepts.py"
DESIGN_RULES = ("kvb-check-design/limits.json", "kvb-check-design/reader.md")
STORE = "council/review.sqlite3"
LENS_SCRIPTS = {
    "security": "kvb-check-security/scripts/security.py",
    "principles": "kvb-check-principles/scripts/principles.py",
    "performance": "kvb-check-efficiency/scripts/measure.py",
    "queue": "kvb-org-queue/scripts/queue.py",
    "design": "kvb-check-design/scripts/design.py",
}
OUTPUTS = {"security": {"security": 100, "findings": []}, "principles": [], "performance": {"efficiency": 90, "speed": 95}, "quality": {"findings": []}, "design": {"findings": [], "problem": None}}
FAKE = """import json, os, subprocess, sys, time
NAME = {name!r}
if NAME == "quality" and sys.argv[1:] == ["--version"]:
    print("quality 0.3.0")
    sys.exit(0)
with open(os.environ["REVIEW_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps([NAME, time.time(), sys.argv[1:]]) + "\\n")
if NAME == "queue":
    done = subprocess.run(sys.argv[sys.argv.index("--") + 1:], check=False)
    sys.exit(done.returncode)
plan = json.loads(os.environ.get("REVIEW_FAKE", "{{}}")).get(NAME, {{}})
time.sleep(plan.get("sleep", 0))
print(json.dumps(plan.get("out", {default!r})))
sys.exit(plan.get("exit", 0))
"""
GH = """import json, os, sys
print(os.environ.get("GH_PR", ""))
sys.exit(0 if os.environ.get("GH_PR") else 1)
"""
STANDARDS = {
    "AGENTS.md": "# Agents\n\nThe whole agents body sentence that a brief must never carry.\n\n## Comments\n\nNo comments.\n",
    "CONTRIBUTING.md": "# Contributing\n\nRead the docs.\n",
    "docs/contributing/style.md": "# Style\n\n## Names\n\nNames say what a thing is.\n",
    "roles/web-app-x/AGENTS.md": "# Role x\n\nKeep the role small.\n",
}
GIT_ENV = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.org",
           "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.org"}


def store_module():
    spec = importlib.util.spec_from_file_location("review_store_under_test", SKILL / "scripts" / "review_store.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def queue_job_variable() -> str:
    spec = importlib.util.spec_from_file_location("review_cores_under_test", REPO_ROOT / "skills" / CORES)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.JOB


def stored_stamp(root: Path, tree: str, entry: object) -> None:
    """Args:
        root: the install() folder whose STORE receives the stamp.
        entry: the stamp as review_stamp writes it, or any JSON value.
    """
    store = store_module()
    with store.opened(root / STORE) as connection:
        store.written(connection, "stamps", [(tree, entry, None)])


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, env={**os.environ, **GIT_ENV}, capture_output=True, text=True, check=True).stdout


def install(root: Path, with_quality: bool) -> dict[str, str]:
    """Args:
        root: a scratch folder that becomes a skills root and a bin folder.
        with_quality: whether a fake quality CLI is on PATH.

    Returns:
        The environment review.py runs in: PATH with the fake gh, the log
        every fake lens appends its start to, the fake plan variable, HOME
        at <root>/home, so no host review model table leaks in, the
        council root at <root>/council, so the review store is <root>/STORE,
        and no queue job variable, so a suite run inside a hold reviews too.
    """
    shutil.copytree(SKILL, root / "skills" / "kvb-code-review", ignore=shutil.ignore_patterns("__pycache__"))
    (root / "skills" / SESSIONDOOR).parent.mkdir(parents=True, exist_ok=True)
    for name in (COUNCILROOT, NOFOLLOW, SESSIONDOOR):
        shutil.copy2(REPO_ROOT / "skills" / name, root / "skills" / name)
    shutil.copytree(REPO_ROOT / "skills" / "kvb-org-route", root / "skills" / "kvb-org-route", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(REPO_ROOT / "skills" / "kvb-org-perform", root / "skills" / "kvb-org-perform", ignore=shutil.ignore_patterns("__pycache__"), dirs_exist_ok=True)
    for name, script in LENS_SCRIPTS.items():
        path = root / "skills" / script
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(FAKE.format(name=name, default=OUTPUTS.get(name, {})), encoding="utf-8")
    shutil.copy2(REPO_ROOT / "skills" / CORES, root / "skills" / CORES)
    for name in (SHELF, ACCEPTS, *DESIGN_RULES):
        shutil.copy2(REPO_ROOT / "skills" / name, root / "skills" / name)
    (root / "skills" / "kvb-check-legal").mkdir(parents=True, exist_ok=True)
    (root / "skills" / "kvb-check-legal" / "checks.md").write_text("# Legal checks\n\n## Licences\n\nCheck them.\n", encoding="utf-8")
    bin_dir = root / "bin"
    bin_dir.mkdir()
    (bin_dir / "gh").write_text(f"#!/usr/bin/python3\n{GH}", encoding="utf-8")
    if with_quality:
        (bin_dir / "quality").write_text(f"#!/usr/bin/python3\n{FAKE.format(name='quality', default=OUTPUTS['quality'])}", encoding="utf-8")
    for tool in bin_dir.iterdir():
        tool.chmod(0o755)
    (root / "home").mkdir(exist_ok=True)
    outside = {key: value for key, value in os.environ.items() if key != queue_job_variable()}
    return {**outside, **GIT_ENV, "HOME": str(root / "home"), "PATH": f"{bin_dir}:/usr/bin:/bin", "REVIEW_LOG": str(root / "lens.log"), "REVIEW_FAKE": "{}",
            "AGENTS_COUNCIL_ROOT": str(root / "council")}


def session_home(root: Path, env: dict[str, str]) -> dict[str, str]:
    """Returns:
        The environment whose XDG_RUNTIME_DIR holds the door folder that
        door_of() and session() serve, as review_stamp.session_door() finds
        it from a process this test started.
    """
    return {**env, "XDG_RUNTIME_DIR": str(root / "run")}


def door_of(root: Path, proxy: object) -> contextlib.AbstractContextManager:
    """Returns:
        A context serving the real mcp_proxy.Door of proxy for this test
        process as the runtime, at session_home()'s folder.
    """

    @contextlib.contextmanager
    def serving() -> Iterator[object]:
        door = proxy_module().Door(proxy, os.getpid(), root / "run" / proxy_module().DOOR_FOLDER)
        thread = threading.Thread(target=door.serve, daemon=True)
        thread.start()
        try:
            yield door
        finally:
            door.close()
            thread.join(10)

    return serving()


def proxy_module():
    client = str(REPO_ROOT / "orchestrator" / "client")
    if client not in sys.path:
        sys.path.insert(0, client)
    return importlib.import_module("mcp_proxy")


@contextlib.contextmanager
def session(root: Path, signed: dict[str, tuple[str, str]], bound: str = "Skills") -> Iterator:
    """Args:
        signed: per message id the text the operator signed and its agent.
        bound: the name the fake session is bound to; a call naming another
            to is refused as the hub's caller gate refuses it.

    Returns:
        spend(message, text): what the hub answers the agent's own MCP call
        operator_message with purpose waive, while the session's door is
        served (door_of()) for a proxy whose fake hub answers operator_message
        as the real one does: a waive check matches once per agent, a waived
        check only after it, and spends nothing.
    """
    spent: dict[tuple[str, str], str] = {}

    def result(arguments: dict) -> dict:
        known = signed.get(arguments["id"])
        if known is None or known != (arguments["text"], arguments["to"]):
            return {"content": [{"type": "text", "text": "no match"}], "isError": True}
        key = (arguments["id"], arguments["to"])
        if arguments.get("purpose") == "waived":
            matched = key in spent
        else:
            matched = key not in spent
            spent.setdefault(key, f"2026-12-09T00:00:{len(spent):02d}+00:00")
        payload = {"match": matched, "id": arguments["id"], "to": arguments["to"], "class": "call", "text": arguments["text"], "confirmed": spent.get(key)}
        return {"content": [{"type": "text", "text": json.dumps(payload)}], "structuredContent": payload, "isError": False}

    def send(url: str, body: bytes, headers: dict) -> tuple[int, dict, bytes]:
        request = json.loads(body)
        arguments = request["params"]["arguments"]
        if arguments.get("to") != bound:
            answer = {"error": {"code": -32003, "message": f"to names {arguments.get('to')!r}, but this session is bound to {bound!r}"}}
        else:
            answer = {"result": result(arguments)}
        return 200, {}, json.dumps({"jsonrpc": "2.0", "id": request["id"], **answer}).encode()

    proxy = proxy_module().Proxy("http://127.0.0.1:1/mcp", send=send)
    with door_of(root, proxy):
        yield lambda message, text: result({"id": message, "text": text, "to": bound, "purpose": "waive"}).get("structuredContent", {"match": False})


def fixture(root: Path) -> Path:
    """Returns:
        A repository on master whose upstream origin/master holds the
        standards and src/app.py, with one unpushed commit that changes
        src/app.py and adds roles/web-app-x/tasks.yml.
    """
    remote, repo = root / "remote.git", root / "repo"
    subprocess.run(["git", "init", "--bare", "-b", "master", str(remote)], env={**os.environ, **GIT_ENV}, capture_output=True, check=True)
    repo.mkdir()
    git(repo, "init", "-b", "master")
    for name, text in {**STANDARDS, "src/app.py": "VALUE = 1\nNAME = 'app'\n"}.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "base")
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "push", "-u", "origin", "master")
    change(repo, {"src/app.py": "VALUE = 2\nNAME = 'app'\n", "roles/web-app-x/tasks.yml": "- name: x\n"}, "change")
    return repo


def change(repo: Path, files: dict[str, str], message: str) -> None:
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", message)


def asked(root: Path, env: dict[str, str], *args: str) -> subprocess.CompletedProcess:
    script = root / "skills" / "kvb-code-review" / "scripts" / "review.py"
    return subprocess.run(["/usr/bin/python3", "-I", str(script), *args], env=env, capture_output=True, text=True, timeout=120, check=False)


def review(root: Path, env: dict[str, str], *args: str) -> subprocess.CompletedProcess:
    """Returns:
        asked(), with the brief printed first for a lens whose answer is
        recorded, as an agent does.
    """
    if args and args[0] == "record" and not args[args.index("--lens") + 1].startswith("harness:"):
        at = args.index("--findings")
        asked(root, env, "brief", *args[1:at], *args[at + 2:])
    return asked(root, env, *args)


def starts(root: Path) -> list[list]:
    log = root / "lens.log"
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


def script(name: str):
    if str(SKILL / "scripts") not in sys.path:
        sys.path.insert(0, str(SKILL / "scripts"))
    spec = importlib.util.spec_from_file_location(f"{name}_under_test", SKILL / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


HIGH = {"rule": "AGENTS.md:5", "severity": "high", "path": "src/app.py", "line": 1, "message": "comment rule broken", "evidence": "line 1"}
MEDIUM = {**HIGH, "severity": "medium"}
TIERED = ("plan", "run", "brief", "record", "verdict", "stamp")


class ReviewCase(unittest.TestCase):
    with_quality = True
    tier = "full"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.env = install(self.root, self.with_quality)
        self.repo = fixture(self.root)
        self.base = git(self.repo, "rev-parse", "@{u}").strip()
        self.target = f"range {self.base}..HEAD"

    def call(self, *args: str):
        pinned = ("--tier", self.tier) if args and args[0] in TIERED and "--tier" not in args else ()
        tasked = ("--task", "work/review") if args and args[0] == "run" and "--task" not in args else ()
        return review(self.root, self.env, *args, *pinned, *tasked)

    def ok(self, *args: str) -> str:
        done = self.call(*args)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def plan(self) -> dict:
        return json.loads(self.ok("plan", "--names", "--repo", str(self.repo), "--target", self.target))

    def record(self, lens: str, findings: list[dict]) -> None:
        path = self.root / f"{lens}.json"
        path.write_text(json.dumps(findings), encoding="utf-8")
        self.ok("record", "--repo", str(self.repo), "--target", self.target, "--lens", lens, "--findings", str(path))

    def judge(self, verdicts: list[dict]) -> None:
        path = self.root / "verdicts.json"
        path.write_text(json.dumps(verdicts), encoding="utf-8")
        self.ok("judge", "--repo", str(self.repo), "--target", self.target, "--verdicts", str(path))

    def reviewed(self, findings: list[dict]) -> None:
        self.ok("run", "--repo", str(self.repo), "--target", self.target)
        self.record("standards", findings)
        self.record("legal", [])

    def lens(self, name: str) -> dict:
        return next(item for item in self.plan()["lenses"] if item["lens"] == name)


class TierCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.env = install(self.root, False)
        self.repo = fixture(self.root)
        self.target = f"range {git(self.repo, 'rev-parse', '@{u}').strip()}..HEAD"

    def plan(self, *extra: str) -> dict:
        done = review(self.root, self.env, "plan", "--repo", str(self.repo), "--target", self.target, *extra)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)
