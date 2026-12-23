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
from pathlib import Path

FILE = re.compile(r"^diff ", re.MULTILINE)
TARGET = re.compile(r"^\+\+\+ (.*)$", re.MULTILINE)
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", re.MULTILINE)
DIFF = (
    "diff", "--no-color", "--no-ext-diff", "--no-textconv", "--find-renames", "--unified=0", "--inter-hunk-context=0",
    "--src-prefix=a/", "--dst-prefix=b/", "--text",
)
BINARY = b"-\t-\t"
LARGEST = 16 * 1024 * 1024
BRANCH_DIFF = (*DIFF, "--ignore-submodules=all")
QUIET_CONFIG = {
    "core.splitIndex": "false", "core.hooksPath": os.devnull, "core.fsmonitor": "false", "core.quotePath": "true",
}
SUBMODULE = "160000 "


class ScanError(Exception):
    pass


@dataclass(frozen=True)
class Scope:
    """Args:
        staged: the index against HEAD.
        base: a ref: the work tree against the merge base of HEAD and this
            ref. With neither: the work tree against HEAD.
    """

    staged: bool
    base: str | None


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


def git_in(env: dict[str, str] | None, root: Path, *args: str) -> str:
    """Args:
        env: the whole environment of git; None passes this process's own.
    """
    result = run_git(root, args, env)
    if result.returncode != 0:
        raise ScanError(f"git {args[0]}: {result.stderr.decode('utf-8', 'replace').strip()}")
    return result.stdout.decode("utf-8", "replace")


def git(root: Path, *args: str) -> str:
    return git_in(None, root, *args)


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        raise ScanError(f"{path}: {error.strerror}") from error


def git_text(path: Path) -> str:
    """Returns:
        The text of the file, whose lines end where git ends them.
    """
    try:
        return path.read_bytes().decode("utf-8", "replace").replace("\r\n", "\n")
    except OSError as error:
        raise ScanError(f"{path}: {error.strerror}") from error


def branch_text(path: Path) -> str:
    """Raises:
        ScanError: the file cannot be read, or holds a lone carriage return,
            at which Python ends a line and git does not.
    """
    text = git_text(path)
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


def quiet_env() -> dict[str, str]:
    """Returns:
        This process's environment, in which git runs nothing a work tree
        brings along and rewrites no index of its own accord.
    """
    count = os.environ.get("GIT_CONFIG_COUNT")
    number = int(count) if count else 0
    return {
        **os.environ,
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
    entries = git_in(env, root, "ls-files", "--stage", "-z").split("\0")
    submodules = [entry.partition("\t")[2] for entry in entries if entry.startswith(SUBMODULE)]
    git_in(env, root, "add", "--all", *flags, *without(submodules))
    return env


def leave_out(large: list[str]) -> list[str]:
    for name in large:
        print(f"{name!r} has more than {LARGEST} bytes and is not read", file=sys.stderr)
    return without(large)


def local_diff(root: Path, staged: bool) -> str:
    """Returns:
        The diff from HEAD to the index or to the work tree, without the
        files above LARGEST bytes that git calls binary, which it names on
        stderr.
    """
    side = "--cached" if staged else "HEAD"
    found = run_git(root, ("diff", "--numstat", "-z", "--no-renames", "--diff-filter=d", side), None)
    binary = [os.fsdecode(row.removeprefix(BINARY)) for row in found.stdout.split(b"\0") if row.startswith(BINARY)]
    sizes = {name: int(git(root, "cat-file", "-s", f":{name}")) if staged else (root / name).stat().st_size for name in binary}
    return git(root, *DIFF, side, *leave_out([name for name, size in sizes.items() if size > LARGEST]))


def branch_diff(root: Path, base: str) -> str:
    """Returns:
        The diff from base to the work tree, untracked files as new files,
        without the files above LARGEST bytes, which it names on stderr.
    """
    with tempfile.TemporaryDirectory() as tmp:
        env = work_index(root, Path(tmp) / "index", Path(tmp) / "objects", "--intent-to-add")
        names = git_in(env, root, "diff", "--name-only", "-z", "--ignore-submodules=all", base).split("\0")[:-1]
        large = [name for name in names if (root / name).is_file() and (root / name).stat().st_size > LARGEST]
        return git_in(env, root, *BRANCH_DIFF, base, *leave_out(large))


def unquote(name: str) -> str:
    if name.startswith('"'):
        return ast.literal_eval(f"b{name}").decode("utf-8", "replace")
    return name


def parse_diff(diff: str) -> dict[str, set[int]]:
    """Args:
        diff: the output of git with DIFF, whose hunks hold no context, so a
            hunk's header alone names its added lines.
    """
    added: dict[str, set[int]] = {}
    for section in FILE.split(diff)[1:]:
        target = TARGET.search(section)
        path = unquote(target[1].removesuffix("\t")) if target else ""
        hunks = [(int(start), int(count) if count else 1) for start, count in HUNK.findall(section)]
        lines = {line for start, count in hunks for line in range(start, start + count)}
        if path.startswith("b/") and lines:
            added[path.removeprefix("b/")] = lines
    return added


def added_lines(root: Path, scope: Scope) -> dict[str, set[int]]:
    if scope.base is None:
        return parse_diff(local_diff(root, scope.staged))
    added = parse_diff(branch_diff(root, merge_base(root, scope.base)))
    for path in added:
        if not os.path.lexists(root / path):
            raise ScanError(
                f"the work tree lacks {path!r}; rename it if its name is not UTF-8, in a sparse checkout run: "
                "git sparse-checkout disable"
            )
    return {path: lines for path, lines in added.items() if (root / path).is_file() and not (root / path).is_symlink()}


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
            return git(root, "cat-file", "blob", f":{path}")
        return read(root / path) if args.base is None else branch_text(root / path)

    found: dict[str, tuple[str, set[int] | None]] = {}
    for path, lines in added_lines(root, Scope(args.staged, args.base)).items():
        if known(path):
            found[path] = (text(path), lines)
    for name in args.file:
        shown, file = named_file(args.repo, root, name)
        if known(shown):
            found[shown] = (read(file), None)
        else:
            print(unknown.format(shown), file=sys.stderr)
    return found


def parse_python(path: str, text: str) -> tuple[ast.Module, list[tokenize.TokenInfo]]:
    try:
        return ast.parse(text, filename=path), list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (SyntaxError, ValueError, tokenize.TokenError) as error:
        raise ScanError(f"{path}: unparseable Python: {error}") from error
