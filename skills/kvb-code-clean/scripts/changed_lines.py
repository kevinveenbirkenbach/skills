"""Read the lines a change adds, for comments.py, defaults.py and principles.py."""

from __future__ import annotations

import argparse
import ast
import io
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import tokenize
from collections.abc import Callable
from dataclasses import dataclass
from itertools import chain
from pathlib import Path

FILE = re.compile(r"^diff ", re.MULTILINE)
TARGET = re.compile(r"^\+\+\+ (.*)$", re.MULTILINE)
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", re.MULTILINE)
DIFF = (
    "diff", "--no-color", "--no-ext-diff", "--no-textconv", "--find-renames", "--unified=0", "--inter-hunk-context=0",
    "--src-prefix=a/", "--dst-prefix=b/",
)
BINARY = b"-\t-\t"
NUL = re.compile(r"^\+.*\0", re.MULTILINE)
BYTES = "is binary and is not read"
LARGEST = 16 * 1024 * 1024
PATHS = 200
STEERING = ("GIT_DIFF_OPTS", "GIT_LITERAL_PATHSPECS", "GIT_GLOB_PATHSPECS", "GIT_NOGLOB_PATHSPECS", "GIT_ICASE_PATHSPECS")
QUIET_CONFIG = {
    "core.splitIndex": "false", "core.hooksPath": os.devnull, "core.fsmonitor": "false", "core.quotePath": "true",
}
SUBMODULE = "160000 "


class ScanError(Exception):
    pass


@dataclass(frozen=True)
class Sides:
    """Args:
        flags: tell git diff which two sides to compare.
        old: the commit of the old side.
        staged: whether the new side is the index instead of the work tree.
        env: the whole environment of git.
    """

    flags: tuple[str, ...]
    old: str
    staged: bool
    env: dict[str, str]

    def on_disk(self, root: Path, new: str) -> bool:
        return not self.staged and os.path.lexists(root / new)


@dataclass(frozen=True)
class Reader:
    """Args:
        known: whether the caller reads a file of this path. Of the files git
            calls binary only those count.
        nul: whether it reads such a file with a NUL byte too. Without it that
            file is named on stderr and left out.
    """

    known: Callable[[str], bool]
    nul: bool

    def text_only(self, path: str) -> bool:
        return self.known(path) and not self.nul


def scan_parser(description: str) -> argparse.ArgumentParser:
    """Returns:
        A parser holding the arguments all three scripts share.
    """
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--repo", required=True, type=Path, help="a directory inside the git work tree to scan")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--staged", action="store_true",
        help="scan only the staged changes, in the index version of each file; without a mode: every change against "
        "HEAD, staged and unstaged, in the working tree",
    )
    modes.add_argument(
        "--base", metavar="REF",
        help="scan every line added since the merge base of HEAD and this ref, committed or not, untracked files "
        "included, in the working tree",
    )
    parser.add_argument(
        "--file", action="append", default=[],
        help="scan this whole file, every line counted as added; repeatable, relative to --repo or absolute; the way "
        "for an untracked file, which only --base takes in by itself",
    )
    parser.add_argument("--json", action="store_true", help="print the hits as a JSON list instead of tab-separated lines")
    return parser


def run_git(root: Path, args: tuple[str, ...], env: dict[str, str] | None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=root, env=env, capture_output=True, check=False)


def git_bytes(root: Path, *args: str, env: dict[str, str] | None = None) -> bytes:
    """Args:
        env: the whole environment of git; None passes this process's own.
    """
    result = run_git(root, args, env)
    if result.returncode != 0:
        raise ScanError(f"git {args[0]}: {result.stderr.decode('utf-8', 'replace').strip()}")
    return result.stdout


def git(root: Path, *args: str, env: dict[str, str] | None = None) -> str:
    return git_bytes(root, *args, env=env).decode("utf-8", "replace")


def content(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as error:
        raise ScanError(f"{path}: {error.strerror}") from error


def read(path: Path) -> str:
    return io.TextIOWrapper(io.BytesIO(content(path)), encoding="utf-8", errors="replace").read()


def branch_text(path: Path) -> str:
    """Raises:
        ScanError: the file cannot be read, or holds a lone carriage return,
            at which Python ends a line and git does not.
    """
    text = content(path).decode("utf-8", "replace").replace("\r\n", "\n")
    if "\r" in text:
        raise ScanError(f"{path}: a carriage return inside a line, so no line number is sure; write it as an escape")
    return text


def is_shallow(root: Path) -> bool:
    return git(root, "rev-parse", "--is-shallow-repository").strip() == "true"


def fetch_advice(root: Path, ref: str, known: bool) -> str:
    """Args:
        known: whether ref names a commit here, so that only deeper history
            could still show a commit it shares with HEAD.

    Returns:
        The git command that fetches what is missing, or what to name instead
        when no fetch can help.
    """
    shallow = is_shallow(root)
    remote, _, branch = ref.partition("/")
    named = run_git(root, ("check-ref-format", "--branch", branch), None).returncode == 0
    tracked = named and remote in git(root, "remote").split()
    if not shallow and (known or not tracked):
        return "name the branch HEAD started from, such as origin/main"
    # Exception: a cloud clone tracks one branch only; fetching another by its name alone never creates its ref.
    refspec = [remote, f"+refs/heads/{branch}:refs/remotes/{remote}/{branch}"] if tracked else []
    return f"run: {shlex.join(['git', 'fetch', *(['--unshallow'] if shallow else []), *refspec])}"


def merge_base(root: Path, ref: str) -> str:
    """Returns:
        The commit id of the merge base of HEAD and ref.

    Raises:
        ScanError: ref is unknown or shares no commit with HEAD here; the
            message ends with the command that fetches the history.
    """
    commit = run_git(root, ("rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}"), None)
    known = commit.returncode == 0
    if known:
        found = run_git(root, ("merge-base", "HEAD", commit.stdout.decode().strip()), None)
        if found.returncode == 0:
            return found.stdout.decode().split()[0]
    problem = "shares no commit with HEAD here" if known else "names no commit here"
    raise ScanError(f"--base {ref} {problem}; {fetch_advice(root, ref, known)}")


def git_file(root: Path, name: str) -> Path:
    return (root / git(root, "rev-parse", "--git-path", name).strip()).resolve()


def own_env() -> dict[str, str]:
    """Returns:
        This process's environment without the variables that change what the
        arguments of git diff mean.
    """
    return {name: value for name, value in os.environ.items() if name not in STEERING}


def quiet_env() -> dict[str, str]:
    """Returns:
        The own_env(), in which git runs nothing a work tree
        brings along and rewrites no index of its own accord.
    """
    count = os.environ.get("GIT_CONFIG_COUNT")
    number = int(count) if count else 0
    return {
        **own_env(),
        "GIT_OPTIONAL_LOCKS": "0",
        "GIT_CONFIG_COUNT": str(number + len(QUIET_CONFIG)),
        **{f"GIT_CONFIG_KEY_{at}": key for at, key in enumerate(QUIET_CONFIG, number)},
        **{f"GIT_CONFIG_VALUE_{at}": value for at, value in enumerate(QUIET_CONFIG.values(), number)},
    }


def without(names: list[str]) -> list[str]:
    return ["--", ".", *(f":(exclude,literal){name}" for name in names)]


def work_index(root: Path, index: Path, objects: Path, *flags: str) -> dict[str, str]:
    """Args:
        index: takes a copy of the index into which git add --all then stages
            the whole work tree but its submodules.
        objects: takes every new git object.
        flags: more flags for git add.

    Returns:
        The quiet_env() in which git uses both, so the repository stays as it
        is.
    """
    own = git_file(root, "index")
    if own.exists():
        # Exception: git compares the content of a file changed within the second of the last git add only while the index keeps its own time.
        shutil.copy2(own, index)
    (objects / "info").mkdir(parents=True, exist_ok=True)
    (objects / "info" / "alternates").write_text(f"{git_file(root, 'objects')}\n", encoding="utf-8")
    env = {**quiet_env(), "GIT_INDEX_FILE": str(index), "GIT_OBJECT_DIRECTORY": str(objects)}
    entries = git(root, "ls-files", "--stage", "-z", env=env).split("\0")
    submodules = [entry.partition("\t")[2] for entry in entries if entry.startswith(SUBMODULE)]
    git(root, "add", "--all", *flags, *without(submodules), env=env)
    return env


def blob_size(root: Path, name: str, env: dict[str, str]) -> int:
    """Returns:
        The bytes of this git object, 0 when that side holds no such file.
    """
    found = run_git(root, ("cat-file", "-s", name), env)
    return int(found.stdout) if found.returncode == 0 else 0


def largest_side(root: Path, sides: Sides, old: str, new: str) -> int:
    size = (root / new).lstat().st_size if sides.on_disk(root, new) else blob_size(root, f":0:{new}", sides.env)
    return max(size, blob_size(root, f"{sides.old}:{old}", sides.env))


def new_bytes(root: Path, sides: Sides, new: str) -> bytes:
    file = root / new
    if not sides.on_disk(root, new):
        return run_git(root, ("cat-file", "blob", f":0:{new}"), sides.env).stdout
    return content(file) if file.is_file() and not file.is_symlink() else b""


def leave_out(path: str, reason: str) -> None:
    print(f"{path!r} {reason}", file=sys.stderr)


def nul_files(files: dict[str, Path]) -> set[str]:
    """Returns:
        The names of the files that hold a NUL byte, each also on stderr.
    """
    found = {name for name, file in files.items() if b"\0" in content(file)}
    for name in sorted(found):
        leave_out(name, BYTES)
    return found


def unread(root: Path, sides: Sides, reader: Reader, old: str, new: str) -> str:
    """Returns:
        Why no line of a file git calls binary is read, empty for a text that
        only an attribute hides.
    """
    if largest_side(root, sides, old, new) > LARGEST:
        return f"is binary, has or had more than {LARGEST} bytes and is not read"
    return BYTES if reader.text_only(new) and b"\0" in new_bytes(root, sides, new) else ""


def binaries(root: Path, sides: Sides) -> list[tuple[str, str]]:
    """Returns:
        The old and the new path of each changed file git calls binary, be it
        for a NUL byte or for an attribute.
    """
    found = []
    rows = iter(git_bytes(root, "diff", "--numstat", "-z", "--find-renames", "--diff-filter=d", *sides.flags, env=sides.env).split(b"\0")[:-1])
    for row in rows:
        name = row.split(b"\t", 2)[2]
        # Exception: with -z git leaves the name of a moved file empty and lets the old and the new one follow.
        old, new = (name, name) if name else (next(rows), next(rows))
        if row.startswith(BINARY):
            found.append((os.fsdecode(old), os.fsdecode(new)))
    return found


def unquote(name: str) -> str:
    if name.startswith('"'):
        return ast.literal_eval(f"b{name}").decode("utf-8", "replace")
    return name


def hunk_lines(section: str) -> set[int]:
    hunks = [(int(start), int(count) if count else 1) for start, count in HUNK.findall(section)]
    return {line for start, count in hunks for line in range(start, start + count)}


def parse_diff(diff: str, reader: Reader) -> dict[str, set[int]]:
    """Args:
        diff: the output of git with DIFF, whose hunks hold no context, so a
            hunk's header alone names its added lines.

    Returns:
        The added lines per path.
    """
    added: dict[str, set[int]] = {}
    for section in FILE.split(diff)[1:]:
        target = TARGET.search(section)
        path = unquote(target[1].removesuffix("\t")) if target else ""
        lines, name = hunk_lines(section), path.removeprefix("b/")
        if reader.text_only(name) and NUL.search(section):
            leave_out(name, BYTES)
        elif path.startswith("b/") and lines:
            added[name] = lines
    return added


def compared(root: Path, sides: Sides, reader: Reader) -> dict[str, set[int]]:
    """Returns:
        The added lines per path. A file git calls binary is in it when the
        reader knows it and unread() does not object; else that is named on
        stderr.
    """
    hidden = []
    for old, new in binaries(root, sides):
        if not reader.known(new):
            continue
        if objection := unread(root, sides, reader, old, new):
            leave_out(new, objection)
        else:
            hidden.append((old, new))
    added = parse_diff(git(root, *DIFF, *sides.flags, env=sides.env), reader)
    for at in range(0, len(hidden), PATHS):
        batch = hidden[at : at + PATHS]
        diff = git(root, *DIFF, "--text", *sides.flags, "--", *(f":(literal){path}" for path in chain(*batch)), env=sides.env)
        shown = {os.fsencode(new).decode("utf-8", "replace") for _, new in batch}
        found = parse_diff(diff, Reader(shown.__contains__, reader.nul))
        added.update({path: lines for path, lines in found.items() if path in shown})
    return added


def branch_added(root: Path, base: str, reader: Reader) -> dict[str, set[int]]:
    """Returns:
        The lines added from base to the work tree, untracked files as new files.
    """
    with tempfile.TemporaryDirectory() as tmp:
        env = work_index(root, Path(tmp) / "index", Path(tmp) / "objects", "--intent-to-add")
        return compared(root, Sides(("--ignore-submodules=all", base), base, False, env), reader)


def branch_lines(root: Path, base: str, reader: Reader) -> dict[str, set[int]]:
    """Args:
        base: a commit; every line of the work tree added since counts.

    Returns:
        The added lines per path.
    """
    added = branch_added(root, base, reader)
    for path in added:
        if not os.path.lexists(root / path):
            raise ScanError(
                f"the work tree lacks {path!r}; rename it if its name is not UTF-8, in a sparse checkout run: "
                "git sparse-checkout disable"
            )
    files = {path: lines for path, lines in added.items() if (root / path).is_file() and not (root / path).is_symlink()}
    data = nul_files({path: root / path for path in files if reader.text_only(path)})
    return {path: lines for path, lines in files.items() if path not in data}


def added_lines(root: Path, args: argparse.Namespace, known: Callable[[str], bool]) -> dict[str, set[int]]:
    """Args:
        args: what scan_parser() parsed.
        known: as in Reader.
    """
    reader = Reader(known, nul=False)
    if args.base is None:
        return compared(root, Sides(("--cached",) if args.staged else ("HEAD",), "HEAD", args.staged, own_env()), reader)
    return branch_lines(root, merge_base(root, args.base), reader)


def toplevel(repo: Path) -> Path:
    if not repo.is_dir():
        raise ScanError(f"{repo} is not a directory")
    return Path(git(repo, "rev-parse", "--show-toplevel").strip()).resolve()


def named_file(repo: Path, root: Path, name: str) -> tuple[str, Path]:
    """Returns:
        The path of a --file argument as a hit shows it, and the file.
    """
    file = (repo / name).resolve()
    if not file.is_file():
        raise ScanError(f"{name}: no such file")
    return file.relative_to(root).as_posix() if file.is_relative_to(root) else str(file), file


def sources(args: argparse.Namespace, known: Callable[[str], bool], unknown: str) -> dict[str, tuple[str, set[int] | None]]:
    """Args:
        args: what scan_parser() parsed.
        known: whether the script can read a file of this path.
        unknown: printed on stderr for a --file it cannot read, {} its path.

    Returns:
        Per path to scan its text and its added lines, None for all of them.
    """
    root = toplevel(args.repo)

    def text(path: str) -> str:
        if args.staged:
            return git(root, "cat-file", "blob", f":0:{path}")
        return read(root / path) if args.base is None else branch_text(root / path)

    found: dict[str, tuple[str, set[int] | None]] = {}
    for path, lines in added_lines(root, args, known).items():
        if known(path):
            found[path] = (text(path), lines)
    for name in args.file:
        shown, file = named_file(args.repo, root, name)
        if known(shown):
            found[shown] = (read(file), None)
        else:
            print(unknown.format(shown), file=sys.stderr)
    for path in [path for path, (content, _) in found.items() if "\0" in content]:
        leave_out(path, BYTES)
        del found[path]
    return found


def parse_python(path: str, text: str) -> tuple[ast.Module, list[tokenize.TokenInfo]]:
    try:
        return ast.parse(text, filename=path), list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (SyntaxError, ValueError, tokenize.TokenError) as error:
        raise ScanError(f"{path}: unparseable Python: {error}") from error
