from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

CODE_CLEAN = Path(__file__).resolve().parents[3] / "kvb-code-clean" / "scripts"
if not CODE_CLEAN.is_dir():
    print(f"quickcheck: {CODE_CLEAN} is missing; install the kvb-code-clean skill next to kvb-check-gate", file=sys.stderr)
    sys.exit(2)
sys.path.append(str(CODE_CLEAN))

import defaults

GitError = defaults.ScanError
REGULAR = frozenset({"100644", "100755"})
BINARY_PROBE = 8000


@dataclass(frozen=True, order=True)
class Finding:
    file: str
    line: int
    check: str
    message: str
    repair: str


class NotChecked(Exception):
    """Args:
        tool: the tool that gave no answer.
        reason: why.
        install: the command that installs it.
    """

    def __init__(self, tool: str, reason: str, install: str) -> None:
        super().__init__(tool, reason, install)
        self.tool, self.reason, self.install = tool, reason, install


@dataclass(frozen=True)
class Staged:
    """Args:
        root: top level of the work tree.
        tree: a folder holding every file of the index as it is staged.
        status: staged path to A (new), M, T or D, a rename being D and A.
        added: staged path to the line numbers the change adds.
        tracked: every path of the index.
        regular: the paths of the index that are files, no link or submodule.
        unmerged: the paths a merge left without a staged version.
    """

    root: Path
    tree: Path
    status: dict[str, str]
    added: dict[str, set[int]]
    tracked: frozenset[str]
    regular: frozenset[str]
    unmerged: frozenset[str]

    def raw(self, path: str) -> bytes:
        return (self.tree / path).read_bytes()

    def text(self, path: str) -> str:
        return self.raw(path).decode("utf-8", "replace")

    def files(self) -> list[str]:
        return sorted(self.regular & self.status.keys())

    def suffixed(self, suffixes: Collection[str]) -> list[str]:
        return [path for path in self.files() if PurePosixPath(path).suffix.lower() in suffixes]

    def new(self) -> list[str]:
        return [path for path in self.files() if self.status[path] == "A"]

    def gone(self) -> list[str]:
        return sorted(path for path, state in self.status.items() if state == "D")

    def readable(self) -> list[str]:
        return [path for path in self.files() if b"\0" not in self.raw(path)[:BINARY_PROBE]]


def check_out(root: Path, tree: Path) -> None:
    result = subprocess.run(
        ["git", "checkout-index", "--all", f"--prefix={tree}/"],
        cwd=root, env={**os.environ, "GIT_LFS_SKIP_SMUDGE": "1"}, capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        raise GitError(f"git checkout-index: {result.stderr.strip()}")


def read(repo: Path, tree: Path) -> Staged:
    """Args:
        repo: a directory inside the git work tree.
        tree: an empty folder that receives the staged files.
    """
    root = Path(defaults.git(repo, "rev-parse", "--show-toplevel").removesuffix("\n"))
    changes = defaults.git(root, "diff", "--cached", "--name-status", "--no-renames", "-z").split("\0")
    modes: dict[str, str] = {}
    unmerged = set()
    for record in defaults.git(root, "ls-files", "--stage", "-z").split("\0")[:-1]:
        meta, _, path = record.partition("\t")
        mode, _, stage = meta.split()
        if stage != "0":
            unmerged.add(path)
        modes[path] = mode
    check_out(root, tree)
    return Staged(
        root=root,
        tree=tree,
        status=dict(zip(changes[1::2], changes[:-1:2], strict=True)),
        added=defaults.added_lines(root, True),
        tracked=frozenset(modes),
        regular=frozenset(path for path, mode in modes.items() if mode in REGULAR and path not in unmerged),
        unmerged=frozenset(unmerged),
    )
