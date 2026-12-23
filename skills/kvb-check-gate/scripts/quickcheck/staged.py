from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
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
REPOSITORY_NAMES = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")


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
        added: staged path to the line numbers the change adds; every line of
            a text file that .gitattributes keeps out of a diff.
        tracked: every path of the index but those only announced with
            git add --intent-to-add.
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

    def governed(self, path: str, settings: Collection[str]) -> bool:
        """Args:
            settings: settings files, each valid for its folder and below.
        """
        folders = {PurePosixPath(name).parent for name in settings}
        return not folders.isdisjoint(PurePosixPath(path).parents)

    def readable(self) -> list[str]:
        return [path for path in self.files() if b"\0" not in self.raw(path)[:BINARY_PROBE]]


def own_environment(repo: Path) -> None:
    """Args:
        repo: the repository asked for. What the hook of another one exported
            to name itself is dropped from the environment.
    """
    asked = defaults.git(repo, "rev-parse", "--absolute-git-dir")
    exported = {name: os.environ.pop(name) for name in REPOSITORY_NAMES if name in os.environ}
    if defaults.git(repo, "rev-parse", "--absolute-git-dir") == asked:
        os.environ.update(exported)
    # Exception: added_lines() of defaults.py numbers the lines wrong once the user sets diff.interHunkContext.
    count = int(os.environ["GIT_CONFIG_COUNT"]) if "GIT_CONFIG_COUNT" in os.environ else 0
    os.environ.update({f"GIT_CONFIG_KEY_{count}": "diff.interHunkContext", f"GIT_CONFIG_VALUE_{count}": "0", "GIT_CONFIG_COUNT": str(count + 1)})


def check_out(root: Path, tree: Path, flags: list[str], end: float) -> None:
    """Args:
        flags: further flags of git checkout-index.
        end: the time.monotonic() at which a slow filter or fetch is killed.
    """
    process = subprocess.Popen(
        ["git", "-c", "core.autocrlf=false", f"--work-tree={tree}", "checkout-index", "--all", *flags],
        cwd=root, env={**os.environ, "GIT_LFS_SKIP_SMUDGE": "1"}, start_new_session=True,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )
    try:
        said = process.communicate(timeout=max(0.0, end - time.monotonic()))[1]
    except subprocess.TimeoutExpired as error:
        raise NotChecked("git", "a filter or a fetch took too long to write out the staged files", "find it with GIT_TRACE=1 git checkout-index --all --prefix=<empty folder>/") from error
    finally:
        if process.returncode is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
    if process.returncode != 0:
        raise GitError(f"git checkout-index: {said.decode('utf-8', 'replace').strip()}")


def names(output: str) -> list[str]:
    return output.split("\0")[:-1]


def hidden_lines(root: Path, tree: Path) -> dict[str, set[int]]:
    """Returns:
        Every line of the staged text files whose lines git diff does not
        show, because .gitattributes calls them binary.
    """
    found = {}
    for record in names(defaults.git(root, "diff", "--cached", "--numstat", "--no-renames", "--diff-filter=d", "-z")):
        added, _, path = record.split("\t", 2)
        file = tree / path
        if added == "-" and file.is_file() and not file.is_symlink():
            raw = file.read_bytes()
            if b"\0" not in raw[:BINARY_PROBE]:
                found[path] = set(range(1, raw.count(b"\n") + 2))
    return found


def read(repo: Path, tree: Path, end: float) -> Staged:
    """Args:
        repo: a directory inside the git work tree.
        tree: an empty folder that receives the staged files.
        end: the time.monotonic() at which writing them out is given up.
    """
    own_environment(repo)
    root = Path(defaults.git(repo, "rev-parse", "--show-toplevel").removesuffix("\n"))
    changes = names(defaults.git(root, "diff", "--cached", "--name-status", "--no-renames", "-z"))
    status = dict(zip(changes[1::2], changes[::2], strict=True))
    announced = set(names(defaults.git(root, "diff", "--cached", "--name-only", "--no-renames", "--ita-visible-in-index", "--diff-filter=A", "-z"))) - status.keys()
    modes: dict[str, str] = {}
    tags, unmerged = set(), set()
    for record in names(defaults.git(root, "ls-files", "--stage", "-t", "-z")):
        meta, _, path = record.partition("\t")
        tag, mode, _, stage = meta.split()
        tags.add(tag)
        if stage != "0":
            unmerged.add(path)
        if path not in announced:
            modes[path] = mode
    check_out(root, tree, ["--ignore-skip-worktree-bits"] if "S" in tags else [], end)
    return Staged(
        root=root,
        tree=tree,
        status=status,
        added={**defaults.added_lines(root, True), **hidden_lines(root, tree)},
        tracked=frozenset(modes),
        regular=frozenset(path for path, mode in modes.items() if mode in REGULAR and path not in unmerged),
        unmerged=frozenset(unmerged),
    )
