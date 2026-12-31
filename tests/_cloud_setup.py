from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from _cloud_hosts import (
    Hosts,
    core_tools,
    dead_address,
    nix_tools,
    node_tools,
    program,
    served,
)
from stubs import stub

REPO_ROOT = Path(__file__).resolve().parents[1]
REAL = json.loads((REPO_ROOT / "cloud" / "tools.json").read_text(encoding="utf-8"))
OLDER, NEWEST = "99.0.1", "99.0.2"
AUTHOR = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@localhost", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@localhost", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
WHO = ("account-2", "a-robot", "42")
LISTS = {
    "medusa": "skills/kvb-check-security/scripts/cloud/medusa.txt",
    "lint": "skills/kvb-code-clean/scripts/cloud_tools.txt",
}


def unlike_any(tools: dict) -> dict:
    """Returns:
        The list with versions no program of this machine has, so only what
        the setup loaded counts. The tests need the real git.
    """
    programs = {name: {**entry, **({"version": NEWEST} if "version" in entry else {})} for name, entry in tools["programs"].items() if name != "git"}
    return {**tools, "programs": programs, "quality": {**tools["quality"], "newest": NEWEST, "releases": {OLDER: "1" * 40, NEWEST: "2" * 40}}}


TOOLS = unlike_any(REAL)


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=repo, env={**os.environ, **AUTHOR}, capture_output=True, text=True, check=True, timeout=60)
    return done.stdout.strip()


def committed(repo: Path) -> str:
    git(repo, "add", "--all")
    git(repo, "commit", "--quiet", "--message", "x")
    return git(repo, "rev-parse", "HEAD")


def pinned(group: str) -> dict[str, str]:
    return {name: entry["version"] for name, entry in TOOLS["programs"].items() if entry["group"] == group and "version" in entry}


class HomeCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.home = self.base / "home"
        self.home.mkdir()
        self.enterContext(unittest.mock.patch.dict(os.environ, {"HOME": str(self.home)}))

    def held(self, files: dict[str, str]) -> Path:
        """Returns:
            A new folder beside the home that holds the files.
        """
        repo = Path(tempfile.mkdtemp(dir=self.base))
        for name, text in files.items():
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text(text, encoding="utf-8")
        return repo


class ServedCase(HomeCase):
    stay_free = 0

    @classmethod
    def setUpClass(cls) -> None:
        kept = tempfile.TemporaryDirectory()
        cls.addClassCleanup(kept.cleanup)
        cls.kept = Path(kept.name)
        cls.hosts = Hosts(cls.kept, TOOLS["hosts"])
        cls.addClassCleanup(cls.hosts.close)
        cls.repo = cls.kept / "repo"
        for name in ("cloud", "skills", "tools"):
            shutil.copytree(REPO_ROOT / name, cls.repo / name, symlinks=True, ignore=shutil.ignore_patterns("__pycache__", "node_modules"))
        cls.offered()
        git(cls.repo, "init", "--quiet")
        cls.commit = committed(cls.repo)
        cls.text = subprocess.run(["bash", str(cls.repo / "cloud" / "setup.sh"), cls.commit, *WHO], capture_output=True, text=True, check=True, timeout=60).stdout
        cls.archive = f"codeload.github.com/kevinveenbirkenbach/skills/tar.gz/{cls.commit}"
        cls.hosts.files[cls.archive] = cls.packed({})

    @classmethod
    def packed(cls, changed: dict[str, str]) -> bytes:
        """Returns:
            The archive GitHub hands out for the commit, with other content
            in the files of changed.
        """
        added = [f"--add-virtual-file=skills-{cls.commit}/{name}:{text}" for name, text in changed.items()]
        kept = [f":!{name}" for name in changed]
        command = ["git", "archive", "--format=tar.gz", f"--prefix=skills-{cls.commit}/", *added, cls.commit, "--", ".", *kept]
        return subprocess.run(command, cwd=cls.repo, capture_output=True, check=True, timeout=60).stdout

    @classmethod
    def offered(cls) -> None:
        for group, place in LISTS.items():
            lines = [served(cls.hosts, name, version, {name: program("py", f"{name} {version}")}) for name, version in pinned(group).items()]
            (cls.repo / place).write_text("".join(lines), encoding="utf-8")
        for name, text in node_tools(cls.hosts, pinned("node")).items():
            (cls.repo / "tools" / name).write_text(text, encoding="utf-8")
        nix_tools(cls.hosts, TOOLS, {**pinned("quality"), "ssh-keygen": "x"})
        cls.core = core_tools(cls.hosts, cls.kept, {**TOOLS["core"], "stay_free": cls.stay_free})
        (cls.repo / "cloud" / "tools.json").write_text(json.dumps({**TOOLS, "core": cls.core}), encoding="utf-8")
        cls.image = stub("cloud/nix.py", cls.kept / "image" / "nix").parent
        for name in ("docker", "dockerd"):
            stub(f"cloud-core/{name}.py", cls.image / name)

    def setUp(self) -> None:
        super().setUp()
        self.enterContext(unittest.mock.patch.dict(self.hosts.files))
        self.hosts.asked.clear()
        self.hosts.refused.clear()
        self.hosts.closed.clear()
        shutil.rmtree(self.kept / "venv", ignore_errors=True)

    def machine(self, argv: list[str], cwd: Path | None = None, **extra: str) -> subprocess.CompletedProcess:
        env = {"PATH": os.pathsep.join((str(self.home / ".local" / "bin"), str(self.image), os.environ["PATH"])), "HOME": str(self.home), "TMPDIR": str(self.base), "PIP_RETRIES": "0", "npm_config_fetch_retries": "0", "GIT_CONFIG_GLOBAL": os.devnull, **self.hosts.environment(), **extra}
        return subprocess.run(argv, cwd=cwd or self.base, env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, check=False, timeout=300)

    def set_up(self, cwd: Path | None = None, **extra: str) -> subprocess.CompletedProcess:
        return self.machine(["bash", "-c", self.text], cwd, **extra)

    def offline(self) -> dict[str, str]:
        return dict.fromkeys(("https_proxy", "HTTPS_PROXY"), dead_address())

    def marker(self) -> dict:
        return json.loads((self.home / ".cloud-ready.json").read_text(encoding="utf-8"))

    def checkout(self, files: dict[str, str]) -> Path:
        repo = self.held(files)
        git(repo, "init", "--quiet")
        return repo
