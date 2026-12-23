from __future__ import annotations

import os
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
LFS_POINTER = b"version https://git-lfs.github.com/spec/"
READABLE = {"diff.interHunkContext": "0", "core.quotePath": "true", "core.fsmonitor": "false"}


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
        scratch: a folder that is deleted after the run.
        tree: the folder in it that holds every file of the index as it is
            staged, named like root, because settings can exclude a name.
        status: staged path to A (new), M, T or D, a rename being D and A.
        added: staged path to the line numbers the change adds; every line of
            a text file that .gitattributes keeps out of a diff.
        tracked: every path of the index but those only announced with
            git add --intent-to-add.
        regular: the paths of the index that are files, no link or submodule.
        unmerged: the paths a merge left without a staged version.
    """

    root: Path
    scratch: Path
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
        """Returns:
            The staged files with one of the suffixes, without those whose
            content git lfs holds.
        """
        paths = [path for path in self.files() if PurePosixPath(path).suffix.lower() in suffixes]
        return [path for path in paths if not self.raw(path).startswith(LFS_POINTER)]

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


def exported_index(repo: Path, git_dir: Path) -> Path | None:
    """Returns:
        The index GIT_INDEX_FILE names, which git gives its hooks relative to
        the top folder; None when it is missing or another repository's.
    """
    top = Path(defaults.git(repo, "rev-parse", "--show-toplevel").removesuffix("\n"))
    places = [(folder / os.environ["GIT_INDEX_FILE"]).resolve() for folder in (Path.cwd(), top)]
    place = next(filter(Path.is_file, places), None)
    if place is None or (place.parent != git_dir and (place.parent / "HEAD").is_file()):
        return None
    return place


def own_environment(repo: Path) -> Path:
    """Args:
        repo: the repository asked for. What the hook of another one exported
            to name itself is dropped from the environment.

    Returns:
        The top folder of its work tree.
    """
    exported = {name: os.environ.pop(name) for name in ("GIT_DIR", "GIT_WORK_TREE") if name in os.environ}
    try:
        git_dir = defaults.git(repo, "rev-parse", "--absolute-git-dir")
    except GitError:
        os.environ.update(exported)
        git_dir = defaults.git(repo, "rev-parse", "--absolute-git-dir")
    if "GIT_INDEX_FILE" in os.environ:
        index = exported_index(repo, Path(git_dir.removesuffix("\n")).resolve())
        del os.environ["GIT_INDEX_FILE"]
        if index is not None:
            os.environ["GIT_INDEX_FILE"] = str(index)
    os.environ.pop("GIT_DIFF_OPTS", None)
    first = int(os.environ["GIT_CONFIG_COUNT"]) if "GIT_CONFIG_COUNT" in os.environ else 0
    for number, (key, value) in enumerate(READABLE.items(), first):
        os.environ.update({f"GIT_CONFIG_KEY_{number}": key, f"GIT_CONFIG_VALUE_{number}": value})
    os.environ["GIT_CONFIG_COUNT"] = str(first + len(READABLE))
    return Path(defaults.git(repo, "rev-parse", "--show-toplevel").removesuffix("\n"))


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


def entries(root: Path) -> list[tuple[str, str, str, str]]:
    """Returns:
        The tag, mode, stage and path of every entry of the index.
    """
    found = []
    for record in names(defaults.git(root, "ls-files", "--stage", "-t", "-z")):
        meta, _, path = record.partition("\t")
        tag, mode, _, stage = meta.split()
        found.append((tag, mode, stage, path))
    return found


def check_out(root: Path, tree: Path, index: list[tuple[str, str, str, str]], announced: Collection[str]) -> None:
    """Args:
        index: its entries(), S being the tag of a file a sparse checkout
            leaves out.
        announced: the paths git would write as empty files, because
            git add --intent-to-add staged no content for them.
    """
    tree.mkdir(parents=True)
    os.environ["GIT_LFS_SKIP_SMUDGE"] = "1"
    flags = ["--ignore-skip-worktree-bits"] if any(tag == "S" for tag, *_ in index) else []
    defaults.git(root, "-c", "core.autocrlf=false", f"--work-tree={tree}", "checkout-index", "--all", *flags)
    for path in announced:
        (tree / path).unlink(missing_ok=True)


def changes(root: Path) -> tuple[dict[str, str], set[str]]:
    """Returns:
        The status of every staged path, and the paths only announced with
        git add --intent-to-add.
    """
    rows = names(defaults.git(root, "diff", "--cached", "--name-status", "--no-renames", "-z"))
    status = dict(zip(rows[1::2], rows[::2], strict=True))
    new = names(defaults.git(root, "diff", "--cached", "--name-only", "--no-renames", "--ita-visible-in-index", "--diff-filter=A", "-z"))
    return status, set(new) - status.keys()


def read(place: tuple[Path, Path]) -> Staged:
    """Args:
        place: the top folder of the work tree and an empty folder that
            receives the staged files.
    """
    root, scratch = place
    tree = scratch / "staged" / root.name
    status, announced = changes(root)
    index = entries(root)
    check_out(root, tree, index, announced)
    regular = frozenset(path for _, mode, stage, path in index if mode in REGULAR and stage == "0") - announced
    if regular and not any((tree / path).is_file() for path in regular):
        raise GitError(f"git checkout-index wrote none of the {len(regular)} staged files")
    return Staged(
        root=root,
        scratch=scratch,
        tree=tree,
        status=status,
        added={**defaults.added_lines(root, True), **hidden_lines(root, tree)},
        tracked=frozenset(path for *_, path in index) - announced,
        regular=regular,
        unmerged=frozenset(path for _, _, stage, path in index if stage != "0"),
    )
