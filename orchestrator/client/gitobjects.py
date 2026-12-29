"""Returns:
    git(): the output of one git command run with no config, hook or program
        the repository names.
    neutral_repo(): a repository that holds only objects hashed again on
        their way in, so one kept under another object's name is missing
        there and every read of it fails.
    tree_paths(), commit_bytes(), remerged(): a tree, a commit and the
        automatic merge of two commits, read that way.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import signal
import stat
import subprocess
import tempfile
import time
from collections.abc import Callable, Iterator
from itertools import combinations
from pathlib import Path

from signing import scratch_root

GIT_TIMEOUT = 30
GITLINK = "160000"
FOLDER = "040000"
GIT = "/usr/bin/git"
TRUSTED_PATH = "/usr/bin:/bin"
SAFE = (GIT, "--no-pager", "--no-lazy-fetch", "--no-replace-objects", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null",
        "-c", "hook.reference-transaction.enabled=false", "-c", "hook.post-index-change.enabled=false", "-c", "core.attributesFile=/dev/null")
PASSED_ENV = ("HOME", "LANG", "LC_ALL", "LC_CTYPE")
FIXED_ENV = {"GIT_OPTIONAL_LOCKS": "0", "GIT_NO_LAZY_FETCH": "1", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_NO_REPLACE_OBJECTS": "1",
             "GIT_GRAFT_FILE": os.devnull, "GIT_ATTR_NOSYSTEM": "1", "PATH": TRUSTED_PATH}
OBJECT_ID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
SHA1_DIGITS = 40
FOREIGN = "the repository keeps other bytes under the name of object {}; run git fsck there"
TAG_HOPS = 10
MISTAGGED = "the tag {} points to a {}, not to a commit, so git merge refuses it and there is no change to show"
UNTAGGED = "{} is a {}, not a commit, so git merge refuses it and there is no change to show"
ENDLESS = f"the tag {{}} leads through more than {TAG_HOPS} tags; name the commit behind it"
REPEATED = "the tree or index names {!r} more than once; run git fsck there"
CUT = "the history of this checkout is cut off before commit {}; run git fetch --unshallow there and ask again"
APART = "{} and {} have no common commit in the part of the history this shallow checkout holds; run git fetch --unshallow there and ask again"
CLOSED = "the automatic merge needs {!r}, which the sandbox denies reading, so it is not shown"
UNREAD = re.compile(rb"[Cc]ould not read ([0-9a-f]{64}|[0-9a-f]{40})")
UNSORTED = "the folders of tree {} are not in git's order; run git fsck there"


class DiffError(Exception):
    pass


class TooLarge(DiffError):
    pass


def private_tmpdir() -> dict[str, str]:
    """Returns:
        {"TMPDIR": path} when the environment's TMPDIR is a real directory of
        this user that no group or other user can enter, else {}.
    """
    value = os.environ.get("TMPDIR", "")
    try:
        info = os.lstat(value) if os.path.isabs(value) else None
    except OSError:
        return {}
    private = info is not None and stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077
    return {"TMPDIR": value} if private else {}


def git_env() -> dict[str, str]:
    return {**{key: os.environ[key] for key in PASSED_ENV if key in os.environ}, **private_tmpdir(), **FIXED_ENV}


def run_git(cwd: Path, args: list[str], data: bytes | None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run([*SAFE, *args], cwd=cwd, input=data, capture_output=True, timeout=GIT_TIMEOUT, check=False, env=git_env())
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DiffError(f"git {args[0]} failed to start: {error}") from error


def failed(args: list[str], done: subprocess.CompletedProcess) -> DiffError:
    return DiffError(f"git {' '.join(args)} failed: {done.stderr.decode('utf-8', 'replace').strip()}")


def git(cwd: Path, args: list[str], data: bytes | None) -> bytes:
    done = run_git(cwd, args, data)
    if done.returncode != 0:
        raise failed(args, done)
    return done.stdout


def listed(raw: bytes, object_field: int) -> dict[str, tuple[str, str]]:
    """Raises:
        DiffError for a path named twice, since git reads the first and a
        checkout writes the last.
    """
    found = {}
    for record in raw.split(b"\0"):
        head, _, path = record.partition(b"\t")
        if path:
            fields, name = head.decode("ascii").split(), path.decode("utf-8", "surrogateescape")
            if name in found:
                raise DiffError(REPEATED.format(name))
            found[name] = (fields[0], fields[object_field])
    return found


def naming(oid: str, kind: str, size: int) -> hashlib._Hash:
    """Returns:
        The running hash git names an object of kind and size bytes with, in
        the format of oid; its hexdigest is oid once those bytes went through.
    """
    running = hashlib.new("sha1" if len(oid) == SHA1_DIGITS else "sha256", usedforsecurity=False)
    running.update(f"{kind} {size}\0".encode("ascii"))
    return running


def proven(oid: str, kind: str, body: bytes) -> bytes:
    """Raises:
        DiffError unless body is what git names oid.
    """
    running = naming(oid, kind, len(body))
    running.update(body)
    if running.hexdigest() != oid:
        raise DiffError(FOREIGN.format(oid))
    return body


def commit_bytes(top: Path, commit: str) -> bytes:
    return proven(commit, "commit", git(top, ["cat-file", "commit", commit], None))


def piped(source: Path, args: list[str], data: bytes, target: Path, sink: list[str]) -> None:
    """Args:
        source, args, data: a git command run there on data.
        target, sink: the git command run there that reads its output,
            straight from one process to the other.

    Raises:
        DiffError naming each of the two that failed, or did not end within
        GIT_TIMEOUT together.
    """
    end = time.monotonic() + GIT_TIMEOUT
    with tempfile.TemporaryFile(dir=target) as given, tempfile.TemporaryFile(dir=target) as said:
        given.write(data)
        given.seek(0)
        try:
            with subprocess.Popen([*SAFE, *args], cwd=source, stdin=given, stdout=subprocess.PIPE, stderr=said, env=git_env()) as first:
                try:
                    last = subprocess.run([*SAFE, *sink], cwd=target, stdin=first.stdout, capture_output=True, timeout=GIT_TIMEOUT, check=False, env=git_env())
                    first.stdout.close()
                    first.wait(max(0.0, end - time.monotonic()))
                finally:
                    first.kill()
        except (OSError, subprocess.TimeoutExpired) as error:
            raise DiffError(f"git {args[0]} into git {sink[0]} failed: {error}") from error
        said.seek(0)
        broken = [failed(sink, last)] if last.returncode else []
        if first.returncode and not (broken and first.returncode == -signal.SIGPIPE):
            broken.insert(0, failed(args, subprocess.CompletedProcess(args, first.returncode, b"", said.read())))
    if broken:
        raise DiffError("; ".join(map(str, broken)))


def commit_behind(top: Path, oid: str) -> str:
    """Args:
        oid: the full object id a git merge names.

    Returns:
        The commit that merge takes: oid itself, or the one behind the
        annotated tag oid names, each tag on the way hashed again.

    Raises:
        DiffError for a tag of a tree or a blob, for a tree or a blob, and
        past TAG_HOPS tags.
    """
    at = oid
    for _ in range(TAG_HOPS + 1):
        if not OBJECT_ID.fullmatch(at):
            raise DiffError(f"{at!r} is no full object id")
        kind = git(top, ["cat-file", "-t", at], None).decode("ascii").strip()
        if kind == "commit":
            return at
        if kind != "tag":
            raise DiffError((UNTAGGED if at == oid else MISTAGGED).format(oid, kind))
        at = proven(at, kind, git(top, ["cat-file", kind, at], None)).split(b"\n", 1)[0].removeprefix(b"object ").decode("utf-8", "replace")
    raise DiffError(ENDLESS.format(oid))


def lines_of(oids: list[str]) -> bytes:
    return "".join(f"{oid}\n" for oid in oids).encode("ascii")


def absent(bare: Path, oids: set[str]) -> list[str]:
    """Returns:
        Those of oids that bare does not hold, sorted.
    """
    wanted = sorted(oids)
    if not wanted:
        return []
    found = git(bare, ["cat-file", "--batch-check=%(objectname)"], lines_of(wanted)).decode("ascii").splitlines()
    return [oid for oid, line in zip(wanted, found, strict=True) if line != oid]


def copied(top: Path, bare: Path, oids: set[str]) -> None:
    """Args:
        bare: a neutral_repo(), where git index-pack names every object by
            its bytes and never by the name top keeps it under.

    Raises:
        DiffError unless bare holds each of oids afterwards.
    """
    if not oids:
        return
    piped(top, ["pack-objects", "--stdout", "-q", "--window=0"], lines_of(sorted(oids)), bare, ["index-pack", "--stdin"])
    foreign = absent(bare, oids)
    if foreign:
        raise DiffError(FOREIGN.format(foreign[0]))


def snapshot(top: Path, bare: Path, sources: list[str]) -> None:
    """Args:
        sources: full ids of commits or trees; bare gets them and every tree
            below them, no file.
    """
    listing = ["rev-list", "--objects", "--no-walk", "--filter=blob:none", "--no-object-names", *sources, "--"]
    copied(top, bare, set(git(top, listing, None).decode("ascii").split()))


@contextlib.contextmanager
def neutral_repo(top: Path, commits: list[str]) -> Iterator[Path]:
    """Args:
        top: the worktree whose repository the objects come from.
        commits: full commit ids.

    Yields:
        A bare repository of top's object format, without template, alternates
        or commit-graph, removed when the block ends; it holds commits and
        their whole history as copied() names them, no tree and no file.
    """
    form = git(top, ["rev-parse", "--show-object-format"], None).decode("ascii").strip()
    with tempfile.TemporaryDirectory(prefix="kvb-neutral-", dir=scratch_root()) as scratch:
        bare = Path(scratch)
        git(bare, ["init", "--bare", "-q", "--template=", f"--object-format={form}", "."], None)
        git(bare, ["config", "core.commitGraph", "false"], None)
        if commits:
            copied(top, bare, set(git(top, ["rev-list", *commits, "--"], None).decode("ascii").split()))
        yield bare


def listed_tree(cwd: Path, tree: str) -> dict[str, tuple[str, str]]:
    """Raises:
        DiffError for a tree that git itself never writes: a name twice in
        one folder, or folders git's own search would miss an entry of.
    """
    found = listed(git(cwd, ["ls-tree", "-r", "-t", "-z", "--full-tree", tree], None), 2)
    order = [path.encode("utf-8", "surrogateescape") + b"/" * (mode == FOLDER) for path, (mode, _) in found.items()]
    if order != sorted(order):
        raise DiffError(UNSORTED.format(tree))
    return {path: side for path, side in found.items() if side[0] != FOLDER}


def tree_paths(top: Path, tree: str) -> dict[str, tuple[str, str]]:
    """Args:
        tree: a full tree or commit id.

    Returns:
        (mode, object id) of every path of tree, each folder's bytes hashed
        again on the way.
    """
    if not OBJECT_ID.fullmatch(tree):
        raise DiffError(f"{tree!r} is no full object id")
    with neutral_repo(top, []) as bare:
        snapshot(top, bare, [tree])
        return listed_tree(bare, tree)


def walk(bare: Path, args: list[str], answers: tuple[int, ...]) -> subprocess.CompletedProcess:
    """Args:
        bare: a neutral_repo(), which holds the whole history of its commits
            unless the checkout they come from is a shallow one.
        answers: the exit codes args answers with.

    Raises:
        DiffError for any other code, and for a walk that needs a commit
        beyond the end of a shallow history, whatever its code: git
        merge-base ends with 1 then, as for histories that never met.
    """
    done = run_git(bare, args, None)
    beyond = UNREAD.search(done.stderr)
    if beyond:
        raise DiffError(CUT.format(beyond[1].decode("ascii")))
    if done.returncode not in answers:
        raise failed(args, done)
    return done


def pair_bases(bare: Path, first: str, second: str) -> list[str]:
    """Returns:
        git merge-base --all of the two, none for histories that never met.
    """
    return walk(bare, ["merge-base", "--all", first, second], (0, 1)).stdout.decode("ascii").split()


def merge_base(top: Path, first: str, second: str) -> str:
    """Args:
        first, second: full commit ids.

    Returns:
        The commit git merge starts from, in a history that ends where
        top's repository says it does, so a shallow clone has one too.
    """
    with neutral_repo(top, [first, second]) as bare:
        (bare / "shallow").write_bytes(git(top, ["rev-list", "--max-parents=0", first, second, "--"], None))
        args = ["merge-base", first, second]
        done = run_git(bare, args, None)
        if done.returncode == 1 and git(top, ["rev-parse", "--is-shallow-repository"], None).strip() == b"true":
            raise DiffError(APART.format(first, second))
        if done.returncode:
            raise failed(args, done)
        return done.stdout.decode("ascii").strip()


def merge_inputs(bare: Path, parents: list[str]) -> list[str]:
    """Returns:
        parents, their merge bases, and the merge bases of those in turn,
        which git merges first when there is more than one.
    """
    found, level = list(parents), list(parents)
    while len(level) > 1:
        bases = sorted({base for pair in combinations(level, 2) for base in pair_bases(bare, *pair)})
        level = [base for base in bases if base not in found]
        found += level
    return found


def within(size: int, most: int, refusal: str) -> None:
    """Raises:
        TooLarge: size is over most, with refusal as its words.
    """
    if size > most:
        raise TooLarge(refusal)


def differing(trees: list[dict]) -> dict[str, set[str]]:
    """Args:
        trees: the listed_tree() of each commit.

    Returns:
        The object ids of the files at every path the trees do not all hold
        the same way.
    """
    sides = {path: {tree.get(path) for tree in trees} for path in sorted(set().union(*trees))}
    return {path: {side[1] for side in found if side and side[0] != GITLINK} for path, found in sides.items() if len(found) > 1}


def merge_sources(top: Path, bare: Path, parents: list[str], closed: Callable[[str], bool]) -> dict[str, str]:
    """Args:
        bare: a neutral_repo() of parents; it gets what git merge-tree reads
            of them: their trees, those of merge_inputs() and every file that
            is not the same in all of them.
        closed: whether the sandbox denies reading a path of the trees; no
            file they hold only under such paths is copied.

    Returns:
        The path of each file left out, by its object id.
    """
    commits = merge_inputs(bare, parents)
    snapshot(top, bare, commits)
    files = differing([listed_tree(bare, commit) for commit in commits])
    hidden = [path for path in files if closed(path)]
    shown = set().union(*(oids for path, oids in files.items() if path not in hidden))
    kept = {oid: path for path in hidden for oid in files[path] - shown}
    copied(top, bare, shown)
    return kept


def remerged(top: Path, bare: Path, parents: list[str], closed: Callable[[str], bool]) -> str:
    """Args:
        bare: a neutral_repo() of parents.
        parents: a merge's two parents, full object ids.
        closed: as in merge_sources().

    Returns:
        The tree git merge-tree --write-tree writes there of their automatic
        merge, every conflicted file holding its conflict markers labelled
        with the parent ids; the same tree for the same parents on the same
        git version, which approval.py request and verify both run on this
        host. DiffError when merge-tree fails, not when it conflicts, and
        with the path when it needs a file closed() names.
    """
    kept = merge_sources(top, bare, parents, closed)
    args = ["merge-tree", "--write-tree", "--no-messages", *parents]
    done = run_git(bare, args, None)
    needed = next((path for oid, path in kept.items() if oid.encode("ascii") in done.stderr), None)
    if needed is not None:
        raise DiffError(CLOSED.format(needed))
    tree = done.stdout.decode("ascii", "replace").split("\n", 1)[0]
    if done.returncode not in (0, 1) or not OBJECT_ID.fullmatch(tree):
        raise failed(args, done)
    return tree
