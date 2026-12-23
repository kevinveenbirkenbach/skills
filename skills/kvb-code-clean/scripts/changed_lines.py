"""Read the lines a change adds: the one reader behind comments.py, defaults.py and principles.py."""

from __future__ import annotations

import argparse
import ast
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
DIFF = (
    "diff", "--no-color", "--no-ext-diff", "--no-textconv", "--find-renames", "--unified=0", "--src-prefix=a/",
    "--dst-prefix=b/",
)


class ScanError(Exception):
    pass


@dataclass(frozen=True)
class Scope:
    """Args:
        staged: the index against HEAD.
        base: a ref: the work tree, untracked files included, against the
            merge base of HEAD and this ref. With neither: the work tree
            against HEAD, untracked files left out.
    """

    staged: bool
    base: str | None


def add_scope(parser: argparse.ArgumentParser) -> None:
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--staged", action="store_true")
    modes.add_argument("--base", metavar="REF")


def run_git(root: Path, args: tuple[str, ...], env: dict[str, str] | None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=root, env=env, capture_output=True, check=False)


def git(root: Path, *args: str, env: dict[str, str] | None = None) -> str:
    """Args:
        env: the whole environment of git; None passes this process's own.
    """
    result = run_git(root, args, env)
    if result.returncode != 0:
        raise ScanError(f"git {args[0]}: {result.stderr.decode('utf-8', 'replace').strip()}")
    return result.stdout.decode("utf-8", "replace")


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        raise ScanError(f"{path}: {error.strerror}") from error


def fetch_advice(root: Path, ref: str, known: bool) -> str:
    """Args:
        known: whether ref names a commit here, so that only deeper history
            could still show a commit it shares with HEAD.

    Returns:
        The git command that fetches what is missing, or what to name instead
        when no fetch can help.
    """
    shallow = git(root, "rev-parse", "--is-shallow-repository").strip() == "true"
    remote, _, branch = ref.partition("/")
    tracked = branch and remote in git(root, "remote").split()
    if not shallow and (known or not tracked):
        return "name the branch HEAD started from, such as origin/main"
    # A cloud clone tracks one branch only: fetching another by its name alone would never create its ref.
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


def branch_diff(root: Path, base: str) -> str:
    """Returns:
        The diff from base to the work tree, untracked files as new files. A
        copy of the index takes them in, so the repository's own stays as it is.
    """
    with tempfile.TemporaryDirectory() as tmp:
        index = Path(tmp) / "index"
        shutil.copyfile(root / git(root, "rev-parse", "--git-path", "index").strip(), index)
        env = {**os.environ, "GIT_INDEX_FILE": str(index)}
        git(root, "add", "--intent-to-add", "--all", env=env)
        return git(root, *DIFF, base, env=env)


def unquote(name: str) -> str:
    if name.startswith('"'):
        return ast.literal_eval(f"b{name}").decode("utf-8", "replace")
    return name


def parse_diff(diff: str) -> dict[str, set[int]]:
    added: dict[str, set[int]] = {}
    path, line, header = None, 0, False
    for row in diff.split("\n"):
        if row.startswith("diff "):
            path, header = None, True
        elif header and row.startswith("+++ "):
            target = unquote(row[4:].removesuffix("\t"))
            path = target[2:] if target.startswith("b/") else None
        elif row.startswith("@@"):
            header = False
            hunk = HUNK.match(row)
            if hunk:
                line = int(hunk.group(1))
            else:
                path = None
        elif path and not header and row.startswith("+"):
            added.setdefault(path, set()).add(line)
            line += 1
    return added


def added_lines(root: Path, scope: Scope) -> dict[str, set[int]]:
    if scope.base is None:
        return parse_diff(git(root, *DIFF, "--cached" if scope.staged else "HEAD"))
    added = parse_diff(branch_diff(root, merge_base(root, scope.base)))
    return {path: lines for path, lines in added.items() if (root / path).is_file() and not (root / path).is_symlink()}
