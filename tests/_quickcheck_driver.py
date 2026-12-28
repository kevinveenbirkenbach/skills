"""Args:
    argv[1]: the function of this module to call, for what a test cannot see
        from outside quickcheck.py.
    argv[2:]: its arguments.
"""

from __future__ import annotations

import importlib.util
import json
import multiprocessing
import runpy
import subprocess
import sys
import tempfile
import time
import types
from pathlib import Path
from unittest import mock

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "skills" / "kvb-check-gate" / "scripts"
QUICKCHECK = SCRIPTS / "quickcheck.py"
sys.path += [str(SCRIPTS), str(REPO_ROOT / "scripts"), str(REPO_ROOT / "skills" / "kvb-code-clean" / "scripts")]

import budget
from quickcheck import content, documents, runner, tools


def starts(folder: Path, tool: str) -> None:
    subprocess.run([str(folder / tool)], check=False)


def crashes(_: Path) -> None:
    raise RuntimeError("planted")


def marks(folder: Path) -> list:
    begin = time.monotonic()
    time.sleep(0.2)
    with (folder / "spans").open("a", encoding="utf-8") as spans:
        spans.write(f"{begin} {time.monotonic()}\n")
    return []


def hangs(folder: Path) -> None:
    starts(folder, "hangs")


def leads(folder: Path) -> None:
    starts(folder, "leads")


def limits(folder: str) -> None:
    """Args:
        folder: holds the stand-ins hangs and leads; gets the times of the
            other checks in spans.
    """
    named = (("hangs", hangs), ("leads", leads), ("crashes", crashes), *((f"m{number}", marks) for number in range(8)))
    checks = tuple(runner.Check(name, run, f"install {name}") for name, run in named)
    for rows, at_once, seconds in ((checks, 4, 6), ((checks[0], checks[3]), 1, 1)):
        found, unchecked = runner.run_all(rows, Path(folder), at_once, time.monotonic() + seconds)
        print(found, [(row.tool, row.next_step) for row in unchecked])


def index(repo: str, scratch: str) -> None:
    print(runner.read_index(Path(repo), Path(scratch), time.monotonic() + 1).tool)


def command() -> types.ModuleType:
    spec = importlib.util.spec_from_file_location("command", QUICKCHECK)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def refuses(_: Path) -> None:
    raise runner.GitError("git ls-files failed")


def refused(repo: str) -> None:
    sys.argv = [str(QUICKCHECK), "--repo", repo]
    with mock.patch.object(runner, "CHECKS", (runner.Check("package", refuses, "run git"),)):
        sys.exit(command().main())


def slow(repo: str) -> None:
    """Args:
        repo: judged with a limit of 3 seconds. Printed are whether
            several checks run at once, whether the real limit keeps the
            minute, the answer, and "deleted" once the temporary folder is gone.
    """
    loaded = command()
    print(loaded.AT_ONCE > 1, loaded.LIMIT_SECONDS + runner.GRACE_SECONDS < 60)
    sys.argv = [str(QUICKCHECK), "--repo", repo]
    delete = tempfile.TemporaryDirectory.cleanup
    with mock.patch.object(loaded, "LIMIT_SECONDS", 3), mock.patch.object(tempfile.TemporaryDirectory, "cleanup", lambda folder: (delete(folder), print("deleted"))):
        sys.exit(loaded.main())


def spawned(repo: str) -> None:
    multiprocessing.set_start_method("spawn")
    sys.argv = [str(QUICKCHECK), "--repo", repo]
    runpy.run_path(sys.argv[0], run_name="__main__")


def yaml_lines(path: str) -> None:
    """Args:
        path: a YAML file whose first fault is named, first by the reader in
            use, then by the one in pure Python.
    """
    staged = types.SimpleNamespace(suffixed=lambda _: [path], raw=lambda name: Path(name).read_bytes())
    for has_library in (yaml.__with_libyaml__, False):
        with mock.patch.object(yaml, "__with_libyaml__", has_library):
            print(content.yaml_syntax(staged)[0].line)


def owners() -> None:
    package = json.loads((REPO_ROOT / "tools" / "package.json").read_text(encoding="utf-8"))
    pinned = f"markdownlint-cli2@{package['devDependencies']['markdownlint-cli2']}"
    print(documents.SKILL_WORDS == budget.SKILL_WORDS, tools.CLONE_LIMITS[0], tools.INSTALL["markdownlint-cli2"].split()[-1] == pinned)


DRIVES = {function.__name__: function for function in (limits, index, refused, slow, spawned, yaml_lines, owners)}

if __name__ == "__main__":
    DRIVES[sys.argv[1]](*sys.argv[2:])
