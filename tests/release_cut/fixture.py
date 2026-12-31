"""Exercise cut.py of kvb-release-cut against a fake pinned audit, a fake pkgmgr and fixture repositories."""

from __future__ import annotations

import functools
import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from stubs import STUBS, stub

REPO_ROOT = Path(__file__).resolve().parents[2]
SKILL = REPO_ROOT / "skills" / "kvb-release-cut"
CUT = SKILL / "scripts" / "cut.py"
PINS = REPO_ROOT / "skills" / "kvb-org-operator" / "scripts" / "pins.py"
OPERATOR = PINS.with_name("operator.py")
UPSTREAM = "c" * 40
FOREIGN = "f" * 40
TAG = "v1.0.0"
GITHUB = "https://github.com/kvb/repo.git"
SLUG = "repos/kvb/repo"
AUDIT = "kvb-quality-audit/scripts/audit.py"
SCOPE = "kvb-quality-audit/scripts/scope.py"
SECURITY = "kvb-quality-security/scripts/security.py"
LOCK = "kvb-quality-audit/lock.json"
UPSTREAM_SKILL = "kvb-quality-audit/upstream/SKILL.md"
PACKAGE = "quality/__init__.py"
PLUGIN_FILES = (".claude-plugin/plugin.json", ".claude-plugin/marketplace.json")
SLOT = re.compile(r"<[A-Za-z][^<>@:/]*>")
FAKE_AUDIT = """import json, os, pathlib, shutil, sys
state = pathlib.Path(os.environ["HOME"]) / "state"
import quality
(state / "ran.json").write_text(json.dumps({
    "argv": sys.argv[1:],
    "file": str(pathlib.Path(__file__).resolve()),
    "quality": str(pathlib.Path(quality.__file__).resolve()),
    "flags": [sys.flags.ignore_environment, sys.flags.no_user_site, sys.flags.no_site],
    "executable": sys.executable,
    "node": shutil.which("node"),
    "medusa": shutil.which("medusa"),
    "path": os.environ["PATH"].split(os.pathsep),
    "env": sorted(os.environ),
}))
response = json.loads((state / "response.json").read_text())
if "refusal" in response:
    print(response["refusal"], file=sys.stderr)
else:
    print(json.dumps(response["document"]))
sys.exit(response["exit"])
"""
ROWS = [{"rule": "FAKE-HIGH", "path": "app.py", "line": 1, "sha1": "a" * 40}]
ZERO_SEVERITIES = dict.fromkeys(("critical", "high", "medium", "low", "informational"), 0)
NASTY = "Fixed:\n\n- CLI: it's a \\ back\\nslash, \"quoted\", $(touch {mark}) and `touch {mark}` !! ~ $HOME\ttab Vec<T> <b> <https://x.example>"


def load(path: Path):
    spec = importlib.util.spec_from_file_location("cut_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@functools.cache
def interpreter() -> Path | None:
    """Returns:
        The first of this Python and the system one that cut.py's owner and
        write rule accepts, or None.
    """
    cut = load(CUT)
    for candidate in (sys.executable, "/usr/bin/python3"):
        path = Path(os.path.realpath(candidate))
        if path.is_file() and path.stat().st_uid in cut.owners() and not path.stat().st_mode & cut.SHARED_WRITE:
            return path
    return None


class Fixture(unittest.TestCase):
    def setUp(self):
        if interpreter() is None:
            self.skipTest("no Python that cut.py would trust as its pinned interpreter")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.state = self.tmp / "state"
        self.state.mkdir()
        self.make_repo()
        self.install_quality()
        self.install_skill()
        self.make_inputs()

    def make_repo(self) -> None:
        self.env = {
            "PATH": f"{self.tmp / 'bin'}{os.pathsep}{os.environ['PATH']}",
            "HOME": str(self.tmp),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.invalid",
            "PYTHONPATH": str(self.tmp / "poison"),
            "NODE_OPTIONS": "--require=/poison.js",
            "NODE_PATH": str(self.tmp / "poison"),
        }
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.commit({"app.py": "print(1)\n"}, "first")
        self.git("tag", TAG)
        self.commit({"app.py": "print(2)\n", "README.md": "# app\n"}, "second")

    def install_quality(self) -> None:
        self.quality = self.tmp / "installed"
        self.install(self.quality, {AUDIT: FAKE_AUDIT, SCOPE: "", SECURITY: "", UPSTREAM_SKILL: "upstream\n"})
        lock = {"commit": UPSTREAM, "files": [{"name": "SKILL.md", "sha256": digest(self.quality / UPSTREAM_SKILL)}]}
        self.install(self.quality, {LOCK: json.dumps(lock)})
        self.site = self.tmp / "site"
        self.install(self.site, {PACKAGE: "COPIED = True\n"})
        self.node = stub("exit/0.sh", self.tmp / "node-bin" / "node")
        self.scanner = stub("exit/0.sh", self.tmp / "medusa-bin" / "medusa")

    def install_skill(self) -> None:
        skill = self.tmp / ".agents" / "skills" / "kvb-release-cut"
        (skill / "scripts").mkdir(parents=True)
        for script in (*CUT.parent.glob("*.py"), *CUT.parent.glob("*.sh")):
            shutil.copy(script, skill / "scripts" / script.name)
        self.cut = skill / "scripts" / "cut.py"
        self.pin_file = skill / "pin.json"
        self.pin = json.loads((SKILL / "pin.json").read_text(encoding="utf-8"))
        self.pin.update(
            upstream=UPSTREAM,
            medusa=str(self.scanner.parent),
            interpreter={"path": str(interpreter()), "sha256": digest(interpreter())},
            node={"path": str(self.node), "sha256": digest(self.node)},
            package={"root": str(self.site), "files": {PACKAGE: digest(self.site / PACKAGE)}},
            files={name: digest(self.quality / name) for name in (LOCK, AUDIT, SCOPE, SECURITY)},
        )
        self.write_pin()
        self.minimum = self.pin["pkgmgr"]["minimum"]

    def make_inputs(self) -> None:
        self.out = self.tmp / "out"
        self.out.mkdir()
        self.message = self.tmp / "message.md"
        self.message.write_text("Fixed:\n\n- App: prints two\n", encoding="utf-8")
        self.pkgmgr = self.tmp / "bin" / "pkgmgr"
        self.pkgmgr.parent.mkdir()
        fake = (STUBS / "release-cut" / "pkgmgr.py").read_text(encoding="utf-8")
        self.pkgmgr.write_text(f"#!{sys.executable}\n{fake.partition(chr(10))[2]}", encoding="utf-8")  # nocheck: clean.embedded-code -- the stand-in is a file, only its first line changes
        self.pkgmgr.chmod(0o755)
        self.pkgmgr_reports(self.minimum)
        self.pkgmgr_manages(self.repo)
        self.pkgmgr_commits("CHANGELOG.md")

    def add_github(self) -> None:
        self.github = self.tmp / "github.git"
        subprocess.run(["git", "init", "-q", "--bare", str(self.github)], env=self.env, check=True)
        self.git("config", "--global", f"url.{self.github}.insteadOf", GITHUB)
        self.git("remote", "add", "origin", GITHUB)
        stub("release-cut/gh.py", self.tmp / "bin" / "gh")
        self.github_says("main", False, ())

    def github_says(self, branch: str, protected: object, rules: object) -> None:
        """Args:
            branch: the one branch GitHub knows, as its API writes it.
            protected: what it answers for the protection of that branch.
            rules: the types of the rules that hold there; anything but a
                list or tuple is answered as it is.
        """
        listed = [{"type": rule} for rule in rules] if isinstance(rules, (list, tuple)) else rules
        answers = {f"{SLUG}/branches/{branch}": {"name": branch, "protected": protected}, f"{SLUG}/rules/branches/{branch}?per_page=100": listed}
        (self.tmp / "bin" / "answers.json").write_text(json.dumps(answers), encoding="utf-8")

    def hooked(self) -> Path:
        """Returns:
            The file every hook of the repository from now on writes its name
            into, whichever of them a git of a row starts.
        """
        ran = self.tmp / "ran"
        for name in ("post-checkout", "post-index-change", "pre-commit", "post-commit", "reference-transaction", "pre-push"):
            hook = self.repo / ".git" / "hooks" / name
            hook.parent.mkdir(exist_ok=True)
            hook.write_text(f"#!/bin/sh\necho {name} >>{shlex.quote(str(ran))}\n", encoding="utf-8")  # nocheck: clean.embedded-code -- a hook of two lines that writes its own name
            hook.chmod(0o755)
        return ran

    def install(self, root: Path, files: dict) -> None:
        for name, text in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def write_pin(self) -> None:
        self.pin_file.write_text(json.dumps(self.pin), encoding="utf-8")

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.repo, env=self.env, capture_output=True, text=True, check=True).stdout

    def commit(self, files: dict, message: str) -> None:
        self.install(self.repo, files)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def plugin(self, tags: dict[str, str]) -> None:
        """Args:
            tags: per file of PLUGIN_FILES the release it links; the other one links v1.1.0, the minor release after TAG.
        """
        homes = {name: f"https://git.example/kvb/repo/tree/{tag}" for name, tag in {**dict.fromkeys(PLUGIN_FILES, "v1.1.0"), **tags}.items()}
        self.install(self.repo, {name: json.dumps({"plugins": [{"homepage": home}]}) for name, home in homes.items()})
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "plugin")

    def tree(self) -> str:
        return self.git("rev-parse", "HEAD^{tree}").strip()

    def start(self) -> str:
        return self.git("rev-parse", f"{TAG}^{{commit}}").strip()

    def pkgmgr_reports(self, version: str) -> None:
        self.pkgmgr.with_name("version.txt").write_text(version, encoding="utf-8")

    def pkgmgr_manages(self, *roots: Path) -> None:
        self.pkgmgr.with_name("configured.txt").write_text("".join(f"{root}\n" for root in roots), encoding="utf-8")

    def pkgmgr_commits(self, *names: str) -> None:
        """Args:
            names: the files a release commits, one commit each, the last one tagged.
        """
        self.pkgmgr.with_name("commits.txt").write_text("".join(f"{name}\n" for name in names), encoding="utf-8")

    def attestation(self, **changes) -> dict:
        document = {
            "tree": self.tree(),
            "range": f"{self.start()}..HEAD",
            "upstream": UPSTREAM,
            "profile": "quick",
            "budget": 20,
            "invocations": 4,
            "verdicts": {"confirmed": 0, "needs_validation": 0, "rejected": 1},
            "severities": dict(ZERO_SEVERITIES),
            "coverage": {"covered": 3},
            "accepted": [],
            "medusa": {"sha256": "0" * 64, "seeds": 1, "not_covered": 0, "accepted": []},
            "sha256": {"findings.json": "0" * 64},
            "tokens": 120000,
            "minutes": 14,
            "verdict": "pass",
        }
        document.update(changes)
        return document

    def skipped(self) -> dict:
        verdicts = dict.fromkeys(("confirmed", "needs_validation", "rejected"), 0)
        return self.attestation(verdict="skipped: docs-only", verdicts=verdicts, coverage={}, sha256={}, invocations=0, tokens=0, minutes=0)

    def plan(self) -> dict:
        document = self.attestation()
        for key in ("sha256", "invocations", "verdicts", "severities", "coverage", "accepted", "tokens", "minutes", "verdict"):
            del document[key]
        return {**document, "files": ["README.md", "app.py"], "deleted": [], "seeds": [], "out": str(self.out), "skill": "SKILL.md", "pinned": [], "carry": None, "carried": [], "sources": {}, "git": {}}

    def respond(self, document: dict, code: int) -> None:
        (self.state / "response.json").write_text(json.dumps({"document": document, "exit": code}), encoding="utf-8")

    def refuse(self, words: str) -> None:
        """Args:
            words: what the fake audit writes to stderr, ending with exit 2 and no document.
        """
        (self.state / "response.json").write_text(json.dumps({"refusal": words, "exit": 2}), encoding="utf-8")

    def ran(self) -> dict | None:
        marker = self.state / "ran.json"
        return json.loads(marker.read_text(encoding="utf-8")) if marker.is_file() else None

    def cut_at(self, script: Path, command: str, *extra: str) -> tuple[int, dict]:
        argv = [sys.executable, str(script), command]
        if command not in ("verify", "pinned"):
            argv += ["--repo", str(self.repo), "--budget", "20", "--profile", "quick"]
        if command not in ("request", "verify", "pinned"):
            argv += ["--out", str(self.out), "--quality", str(self.quality)]
        result = subprocess.run([*argv, *extra], env=self.env, capture_output=True, text=True, check=False)
        return result.returncode, json.loads(result.stdout)

    def run_cut(self, command: str, *extra: str) -> tuple[int, dict]:
        return self.cut_at(self.cut, command, *extra)

    def verify(self) -> tuple[int, dict]:
        return self.run_cut("verify", "--repo", str(self.repo), "--tree", self.tree())

    def row(self, *extra: str) -> tuple[int, dict]:
        return self.run_cut("row", "--bump", "minor", "--message", str(self.message), "--pkgmgr", str(self.pkgmgr), *extra)

    def row_command(self) -> str:
        self.respond(self.attestation(), 0)
        code, document = self.row()
        self.assertEqual((code, document["state"]), (0, "green"), document)
        words = shlex.split(document["row"])
        return words[words.index("--command") + 1]

    def releases(self) -> list:
        path = self.pkgmgr.with_name("releases.jsonl")
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

    def run_row(self, command: str) -> int:
        """Returns the exit code of the row's command, run without pins and without an input."""
        return self.run_pinned(command, [], subprocess.DEVNULL)

    def run_pinned(self, command: str, pins: list[str], stdin: int) -> int:
        """Args:
            command: the row's command; its last word, the ANSI-C quoted
                message, is passed decoded as the message file holds it.
            pins: the row's --pin values; given, the command runs through
                pins.py run as operator.py add stores it.
            stdin: the descriptor the runner of the row hands on.

        Returns:
            Its exit code; self.printed holds what it printed.
        """
        argv = [*shlex.split(command)[:-1], self.message.read_text(encoding="utf-8").rstrip("\n")]
        pinned = [word for pin in pins for word in ("--pin", *pin.rsplit("=", 1))]
        if pins:
            argv = [sys.executable, "-I", str(PINS), "run", *pinned, "--", *argv]
        result = subprocess.run(argv, cwd=self.repo, env=self.env, stdin=stdin, capture_output=True, text=True, check=False)
        self.printed = result.stdout
        return result.returncode

    def row_pins(self) -> tuple[str, list[str]]:
        self.respond(self.attestation(), 0)
        words = shlex.split(self.row()[1]["row"])
        return words[words.index("--command") + 1], [words[at + 1] for at, word in enumerate(words) if word == "--pin"]
