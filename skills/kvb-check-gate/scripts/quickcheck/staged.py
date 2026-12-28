from __future__ import annotations

import io
import os
import re
import shlex
import sys
from collections.abc import Collection
from contextlib import redirect_stderr
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

CODE_CLEAN = Path(__file__).resolve().parents[3] / "kvb-code-clean" / "scripts"
if not CODE_CLEAN.is_dir():
    print(f"quickcheck: {CODE_CLEAN} is missing; install the kvb-code-clean skill next to kvb-check-gate", file=sys.stderr)
    sys.exit(2)
sys.path.append(str(CODE_CLEAN))

import changed_lines
import clean_cloud
import quality_check

GitError = changed_lines.ScanError
QUALITY_CHECK, QUALITY_MISSING = quality_check.__file__, quality_check.INSTALL
QUALITY_UNREAD, QUALITY_BY_DESIGN = clean_cloud.UNREAD, clean_cloud.BY_DESIGN
OWNED_INSTALL = {**clean_cloud.INSTALL, "quality": clean_cloud.INSTALL_QUALITY}
CLONE_TOKENS = clean_cloud.LIMITS[-2:]
NOCHECK_FILE, IGNORE_FILE = clean_cloud.WAIVERS
REGULAR = frozenset({"100644", "100755"})
LINK = "120000"
UNKNOWN = "\ufffd"
PATTERN_SIGNS = re.compile(r"^[:!#]|[*?+@|\\\[\]{}()]")
MARKDOWN = frozenset({".md", ".markdown"})
BINARY_PROBE = 8000
LFS_POINTER = b"version https://git-lfs.github.com/spec/"
LFS_LARGEST = 1024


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
        next_step: the command that installs it, or what else to do.
    """

    def __init__(self, tool: str, reason: str, next_step: str) -> None:
        super().__init__(tool, reason, next_step)
        self.tool, self.reason, self.next_step = tool, reason, next_step


@dataclass(frozen=True, order=True)
class Unchecked:
    tool: str
    reason: str
    next_step: str


def one_path(path: str, mark: str) -> str:
    """Args:
        mark: makes a program take the path behind it as it stands.

    Returns:
        The path as an argument in a shell, with the mark if the program
        could read a sign of it as a pattern.
    """
    return shlex.quote(f"{mark}{path}" if PATTERN_SIGNS.search(path) else path)


def is_lfs_pointer(raw: bytes) -> bool:
    return raw.startswith(LFS_POINTER) and len(raw) < LFS_LARGEST


@dataclass(frozen=True)
class Staged:
    """Args:
        root: top level of the work tree.
        scratch: a folder that is deleted after the run.
        tree: the folder in it that holds every file of the index as it is
            staged, under a name no setting of the repository can exclude.
        status: staged path to A (new), M, T or D, a rename being D and A.
        added: staged path to the line numbers the change adds; every line of
            a text file git calls binary and compared() finds too large.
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
        return [path for path in paths if not is_lfs_pointer(self.raw(path))]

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


def rev_parse(folder: Path, asked: str) -> Path:
    return Path(changed_lines.git(folder, "rev-parse", asked).removesuffix("\n")).resolve()


def exported_repository(repo: Path, exported: dict[str, str]) -> dict[str, str]:
    """Args:
        exported: GIT_DIR and GIT_WORK_TREE as the environment had them; they
            are out of it by now.

    Returns:
        Both as absolute paths when repo lies in that work tree and in no
        repository of its own inside it, else nothing: a .git decides. GIT_DIR
        alone counts for nothing, since git exports it to the hooks of a
        linked worktree, which has a .git as well.
    """
    if len(exported) < 2:
        return {}
    git_dir, theirs, asked = Path(exported["GIT_DIR"]).resolve(), Path(exported["GIT_WORK_TREE"]).resolve(), repo.resolve()
    holders = [folder for folder in (asked, *asked.parents) if folder.is_relative_to(theirs) and (folder / ".git").exists()]
    if not asked.is_relative_to(theirs) or holders[:1] not in ([], [theirs]):
        return {}
    if holders and not Path(exported["GIT_WORK_TREE"]).is_absolute() and rev_parse(theirs, "--absolute-git-dir") != git_dir:
        raise GitError(f"{theirs} has a .git of its own and GIT_DIR names {git_dir}: unset GIT_DIR to check the first, give GIT_WORK_TREE as an absolute path to check the second")
    return {"GIT_DIR": str(git_dir), "GIT_WORK_TREE": str(theirs)}


def exported_index(root: Path, git_dir: Path) -> dict[str, str]:
    """Returns:
        The GIT_INDEX_FILE of the environment as an absolute path, which git
        gives its hooks relative to the top folder; nothing when it is
        missing or another repository's.
    """
    if "GIT_INDEX_FILE" not in os.environ:
        return {}
    places = [(folder / os.environ["GIT_INDEX_FILE"]).resolve() for folder in (Path.cwd(), root)]
    place = next(filter(Path.is_file, places), None)
    if place is None or (place.parent != git_dir and (place.parent / "HEAD").is_file()):
        return {}
    return {"GIT_INDEX_FILE": str(place)}


def own_path() -> str:
    """Returns:
        PATH without its relative entries: they would name a folder of the
        repository, where git and the tools start.
    """
    if "PATH" not in os.environ:
        raise GitError("PATH is unset, so no tool can be found: set it")
    return os.pathsep.join(entry for entry in os.environ["PATH"].split(os.pathsep) if os.path.isabs(entry))


def own_environment(repo: Path) -> Path:
    """Args:
        repo: the repository asked for. What the hook of another one exported
            to name itself is dropped from the environment.

    Returns:
        The top folder of its work tree.
    """
    os.environ.pop("GIT_DIFF_OPTS", None)
    exported = {name: os.environ.pop(name) for name in ("GIT_DIR", "GIT_WORK_TREE") if name in os.environ}
    os.environ.update(exported_repository(repo, exported))
    root = rev_parse(repo, "--show-toplevel")
    index = exported_index(root, rev_parse(repo, "--absolute-git-dir"))
    os.environ.pop("GIT_INDEX_FILE", None)
    os.environ.update(index)
    os.environ.update(changed_lines.quiet_env())
    return root


def names(output: str) -> list[str]:
    return output.split("\0")[:-1]


def hidden_lines(root: Path, tree: Path, sides: changed_lines.Sides) -> dict[str, set[int]]:
    """Returns:
        Every line of the staged text files that compared() leaves out: those
        git calls binary, because of .gitattributes or of their size alone,
        that have or had more than LARGEST bytes.
    """
    found = {}
    for old, path in changed_lines.binaries(root, sides):
        file = tree / path
        if file.is_file() and not file.is_symlink() and changed_lines.largest_side(root, sides, old, path) > changed_lines.LARGEST:
            raw = file.read_bytes()
            if b"\0" not in raw[:BINARY_PROBE]:
                found[path] = set(range(1, raw.count(b"\n") + 2))
    return found


def staged_lines(root: Path, tree: Path) -> dict[str, set[int]]:
    """Returns:
        Staged path to the line numbers the change adds. What compared()
        says on stderr about a file it leaves out is dropped: hidden_lines()
        reads that file, unless it is no text and so has no lines.
    """
    sides = changed_lines.Sides(("--cached",), "HEAD", True, changed_lines.own_env())
    with redirect_stderr(io.StringIO()):
        added = changed_lines.compared(root, sides, changed_lines.Reader(known=lambda _: True, nul=True))
    return {**added, **hidden_lines(root, tree, sides)}


def entries(root: Path) -> list[tuple[str, str, str, str]]:
    """Returns:
        The tag, mode, stage and path of every entry of the index.
    """
    found = []
    for record in names(changed_lines.git(root, "ls-files", "--stage", "-t", "-z")):
        meta, _, path = record.partition("\t")
        tag, mode, _, stage = meta.split()
        found.append((tag, mode, stage, path))
    return found


def check_out(root: Path, tree: Path, index: list[tuple[str, str, str, str]], announced: Collection[str]) -> None:
    """Args:
        tree: receives the files. A link that leaves it is taken out again,
            so no tool reads or writes behind it.
        index: its entries(), S being the tag of a file a sparse checkout
            leaves out.
        announced: the paths without content. git would write those that
            git add --intent-to-add left in the index as empty files. Any
            other may lie behind a link of the change by now, so it is not
            touched.
    """
    tree.mkdir(parents=True)
    os.environ["GIT_LFS_SKIP_SMUDGE"] = "1"
    flags = ["--ignore-skip-worktree-bits"] if any(tag == "S" for tag, *_ in index) else []
    changed_lines.git(root, "-c", "core.autocrlf=false", "-c", "core.eol=lf", f"--work-tree={tree}", "checkout-index", "--all", *flags)
    leaving = [path for _, mode, _, path in index if mode == LINK and not Path(os.path.realpath(tree / path)).is_relative_to(os.path.realpath(tree))]
    empty = [path for *_, path in index if path in announced]
    for path in (*empty, *leaving):
        (tree / path).unlink(missing_ok=True)


def changes(root: Path) -> tuple[dict[str, str], set[str]]:
    """Returns:
        The status of every staged path, and the paths the index has no
        content for: deleted ones and those only announced with git add
        --intent-to-add.

    Raises:
        NotChecked: a staged name is no UTF-8. git() writes UNKNOWN for its
            signs, so two files could get one name.
    """
    rows = names(changed_lines.git(root, "diff", "--cached", "--name-status", "--no-renames", "-z"))
    status = dict(zip(rows[1::2], rows[::2], strict=True))
    unread = [path for path in status if UNKNOWN in path]
    if unread:
        raise NotChecked("git", f"{unread[0]} is no name in UTF-8, so no staged file was read", "rename the file")
    new = names(changed_lines.git(root, "diff", "--cached", "--name-only", "--no-renames", "--ita-visible-in-index", "--diff-filter=A", "-z"))
    return status, set(new) - status.keys() | {path for path, state in status.items() if state == "D"}


def read(place: tuple[Path, Path]) -> Staged:
    """Args:
        place: the top folder of the work tree and an empty folder that
            receives the staged files.
    """
    root, scratch = place
    tree = scratch / "staged" / scratch.name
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
        added=staged_lines(root, tree),
        tracked=frozenset(path for *_, path in index) - announced,
        regular=regular,
        unmerged=frozenset(path for _, _, stage, path in index if stage != "0"),
    )
