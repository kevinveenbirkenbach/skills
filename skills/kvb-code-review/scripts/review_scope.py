from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

DEFAULTS = ("main", "master")
ORIGIN = "origin"
STAGED = "staged"
PULL = "pr"
BRANCH = "branch"
RANGE = "range"
MERGE = "merge"
ROOT = "root"
GH_SECONDS = 30
GIT = ("git", "--no-pager", "--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-c", "log.showSignature=false")
OWN_DIFF = ("--no-ext-diff", "--no-textconv")
SHOWING = ("diff", "log", "show")
MAX_BYTES = 1024 * 1024
BINARY = "binary"
PLACES = re.compile(rb"^(?:index .*|@@ .*? @@)", re.MULTILINE)
CATALOG = re.compile(r"^(?P<root>(?:.*/)?)locale/[^/]+/LC_MESSAGES/(?P<name>[^/]+)\.pot?$")
ROOT_IDENTITY = {
    "GIT_AUTHOR_NAME": "kvb-code-review",
    "GIT_AUTHOR_EMAIL": "kvb-code-review@localhost",
    "GIT_AUTHOR_DATE": "@0 +0000",
    "GIT_COMMITTER_NAME": "kvb-code-review",
    "GIT_COMMITTER_EMAIL": "kvb-code-review@localhost",
    "GIT_COMMITTER_DATE": "@0 +0000",
}


class ScopeError(Exception):
    pass


@dataclass(frozen=True)
class Scope:
    """Args:
        kind: STAGED, PULL, BRANCH, RANGE or MERGE.
        base: the commit the change starts from; HEAD for STAGED, the
            re-merge of the merge's parents for MERGE (remerge.py).
        head: the last commit of the change; None for STAGED, whose change
            is the index.
        spec: the target as the operator picked it.
    """

    kind: str
    base: str
    head: str | None
    spec: str


def started(repo: Path, args: list[str], **how: object) -> subprocess.CompletedProcess:
    """Returns:
        One finished git command that started no program the repository
        names and fetched no missing object.
    """
    words = [args[0], *(OWN_DIFF if args[0] in SHOWING else ()), *args[1:]]
    return subprocess.run([*GIT, *words], cwd=repo, env={**os.environ, "GIT_NO_LAZY_FETCH": "1"}, capture_output=True, check=False, **how)


def git(repo: Path, *args: str) -> str:
    done = started(repo, list(args), text=True)
    if done.returncode != 0:
        raise ScopeError(f"git {' '.join(args)}: {done.stderr.strip() or done.returncode}")
    return done.stdout


def git_bytes(repo: Path, args: list[str], given: bytes | None) -> bytes:
    done = started(repo, args, input=given)
    if done.returncode != 0:
        raise ScopeError(f"git {' '.join(args)}: {done.stderr.decode(errors='replace').strip() or done.returncode}")
    return done.stdout


def succeeds(repo: Path, *args: str) -> bool:
    return started(repo, list(args)).returncode == 0


def commit(repo: Path, ref: str) -> str:
    return git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}").strip()


def root_base(repo: Path) -> str:
    """Returns:
        The empty commit a root range starts from: the empty tree under a
        fixed identity and date, unsigned, so every run in a repository
        writes the same object and a stamp's base matches the push's.
    """
    return fixed_commit(repo, git_bytes(repo, ["mktree"], b"").decode().strip(), [], "empty root")


def fixed_commit(repo: Path, tree: str, parents: list[str], message: str) -> str:
    """Returns:
        The unsigned commit of tree on parents under ROOT_IDENTITY, the same
        object on every run for the same arguments.
    """
    argv = ["git", "commit-tree", "--no-gpg-sign", *(item for parent in parents for item in ("-p", parent)), "-m", message, tree]
    done = subprocess.run(argv, cwd=repo, capture_output=True, text=True, check=False, env={**os.environ, **ROOT_IDENTITY})
    if done.returncode != 0:
        raise ScopeError(f"git commit-tree: {done.stderr.strip() or done.returncode}")
    return done.stdout.strip()


def remote_refs(repo: Path) -> bool:
    return bool(git(repo, "for-each-ref", "--count=1", "--format=%(refname)", "refs/remotes/").strip())


def upstream(repo: Path) -> str | None:
    done = subprocess.run(["git", "rev-parse", "--verify", "--quiet", "@{u}^{commit}"], cwd=repo, capture_output=True, text=True, check=False)
    return done.stdout.strip() if done.returncode == 0 else None


def remote(repo: Path) -> str:
    """Returns:
        The remote HEAD's branch is pushed to: the one its settings name,
        else origin, else the only one; "" when none of them exists.
    """
    name = branch(repo)
    told = git(repo, "for-each-ref", "--format=%(push:remotename)", f"refs/heads/{name}").strip() if name else ""
    names = git(repo, "remote").split()
    return told if told in names else ORIGIN if ORIGIN in names else names[0] if len(names) == 1 else ""


def push_url(repo: Path, name: str | None) -> str:
    """Args:
        name: a remote, None for the one the branch pushes to by itself.

    Returns:
        Where a push there goes; the name itself for a remote the repository
        does not know.
    """
    wanted = name if name else remote(repo)
    return git(repo, "remote", "get-url", "--push", wanted).strip() if wanted in git(repo, "remote").split() else wanted


def address(url: str) -> str:
    """Returns:
        host/path of the URL of a remote, the same for ssh and https.
    """
    return re.sub(r"^[^@/]*@", "", re.sub(r"^\w+://", "", url.strip())).replace(":", "/", 1).rstrip("/").removesuffix(".git").lower()


def default_branch(repo: Path) -> str | None:
    done = subprocess.run(["git", "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"], cwd=repo, capture_output=True, text=True, check=False)
    if done.returncode == 0 and done.stdout.strip():
        return done.stdout.strip().split("/", 1)[-1]
    return next((name for name in DEFAULTS if succeeds(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{name}")), None)


def default_ref(repo: Path) -> str | None:
    """Returns:
        The remote-tracking ref of the default branch of remote(), None
        without one.
    """
    return default_of(repo, remote(repo))


def default_of(repo: Path, name: str) -> str | None:
    """Returns:
        The same for the remote of that name.
    """
    where = f"refs/remotes/{name}"
    done = subprocess.run(["git", "symbolic-ref", "--quiet", f"{where}/HEAD"], cwd=repo, capture_output=True, text=True, check=False)
    refs = [done.stdout.strip()] if done.returncode == 0 else [f"{where}/{name}" for name in DEFAULTS]
    return next((ref for ref in refs if succeeds(repo, "rev-parse", "--verify", "--quiet", ref)), None)


def pull_request(repo: Path, number: str) -> dict | None:
    """Returns:
        number, state, baseRefName and headRefOid of the pull request gh
        names for the branch (number "") or for that number; None without
        gh, without one, or when gh fails.
    """
    gh = shutil.which("gh")
    if gh is None:
        return None
    argv = [gh, "pr", "view", *([number] if number else []), "--json", "number,state,baseRefName,headRefOid"]
    try:
        done = subprocess.run(argv, cwd=repo, capture_output=True, text=True, check=False, timeout=GH_SECONDS)
    except subprocess.TimeoutExpired:
        return None
    if done.returncode != 0:
        return None
    try:
        data = json.loads(done.stdout)
    except ValueError:
        return None
    return data if isinstance(data, dict) and isinstance(data.get("number"), int) else None


def detect(repo: Path) -> str:
    """Returns:
        The recommended target: STAGED with staged changes, else `pr <n>`
        for an open pull request of the branch, else `range root..HEAD`
        without any remote-tracking ref (a first push sends the whole
        history), else `branch <default>` with commits ahead of the default
        branch, else `range <upstream>..HEAD` with unpushed commits, else
        RANGE for the operator to name.
    """
    if not succeeds(repo, "diff", "--cached", "--quiet"):
        return STAGED
    found = pull_request(repo, "")
    if found is not None and found.get("state") == "OPEN":
        return f"{PULL} {found['number']}"
    if not remote_refs(repo):
        return f"{RANGE} {ROOT}..HEAD"
    default = default_branch(repo)
    if default is not None and int(git(repo, "rev-list", "--count", f"{default}..HEAD").strip()) > 0:
        return f"{BRANCH} {default}"
    pushed = upstream(repo)
    if pushed is not None and int(git(repo, "rev-list", "--count", f"{pushed}..HEAD").strip()) > 0:
        return f"{RANGE} {pushed}..HEAD"
    return RANGE


def unknown(spec: str) -> ScopeError:
    return ScopeError(f"target must be staged, pr <n>, branch <name>, range <a>..<b>, range root..<b> or merge <sha>, not {spec!r}")


def named(repo: Path, kind: str, value: str, spec: str) -> Scope:
    if kind == BRANCH:
        head = commit(repo, "HEAD")
        return Scope(BRANCH, git(repo, "merge-base", value, head).strip(), head, spec)
    if kind == RANGE and ".." in value:
        start, end = value.split("..", 1)
        last = commit(repo, end or "HEAD")
        if start == ROOT:
            return Scope(RANGE, root_base(repo), last, spec)
        return Scope(RANGE, git(repo, "merge-base", commit(repo, start), last).strip(), last, spec)
    if kind == PULL and value.isdigit():
        return pull_scope(repo, value, spec)
    raise unknown(spec)


def resolve(repo: Path, spec: str) -> Scope:
    parts = spec.split()
    if parts == [STAGED]:
        return Scope(STAGED, commit(repo, "HEAD"), None, spec)
    if len(parts) == 2 and parts[0] == MERGE:
        # Exception: imported here, as remerge needs review_stamp, which imports this module.
        import remerge

        return remerge.scope(repo, parts[1], spec)
    if len(parts) == 2:
        return named(repo, parts[0], parts[1], spec)
    raise unknown(spec)


def pull_scope(repo: Path, number: str, spec: str) -> Scope:
    found = pull_request(repo, number)
    if found is None:
        raise ScopeError(f"gh knows no pull request {number} here")
    head = commit(repo, "HEAD")
    if found.get("headRefOid") != head:
        raise ScopeError(f"HEAD is not the head of pull request {number}; check it out first: gh pr checkout {number}")
    base_ref = found.get("baseRefName") or ""
    remote = f"origin/{base_ref}"
    base_name = remote if succeeds(repo, "rev-parse", "--verify", "--quiet", remote) else base_ref
    return Scope(PULL, git(repo, "merge-base", base_name, head).strip(), head, spec)


def diff_args(scope: Scope) -> list[str]:
    return ["--cached", scope.base] if scope.head is None else [scope.base, scope.head]


def changed(repo: Path, scope: Scope) -> dict[str, str]:
    """Returns:
        Every path the change adds, copies, modifies, renames or turns into
        another type such as a link, with the blob it has after the change: the index entry for STAGED, else the
        entry in the head commit.
    """
    names = [name for name in git(repo, "diff", "--name-only", "-z", "--diff-filter=ACMRT", *diff_args(scope)).split("\0") if name]
    if not names:
        return {}
    listing = git(repo, "ls-files", "-s", "-z", "--", *names) if scope.head is None else git(repo, "ls-tree", "-r", "-z", scope.head, "--", *names)
    blobs = {}
    for entry in listing.split("\0"):
        if not entry:
            continue
        meta, path = entry.split("\t", 1)
        fields = meta.split()
        blobs[path] = fields[1] if scope.head is None else fields[2]
    return blobs


def gone(repo: Path, scope: Scope) -> list[str]:
    """Returns:
        Every path the change deletes, which changed() leaves out.
    """
    return [name for name in git(repo, "diff", "--name-only", "--no-renames", "-z", "--diff-filter=D", *diff_args(scope)).split("\0") if name]


def ends(repo: Path, scope: Scope) -> str:
    """Returns:
        The tree the change starts from and the one it leaves, for a lens
        that reads more than the patch; for STAGED a digest of the index, as
        one with an open conflict makes no tree.
    """
    after = hashlib.sha256(git_bytes(repo, ["ls-files", "-s", "-z"], None)).hexdigest() if scope.head is None else tree_of(repo, scope.head)
    return f"{tree_of(repo, scope.base)} {after}"


def left_out(repo: Path, scope: Scope, files: dict[str, str]) -> dict[str, str]:
    """Args:
        files: changed() of the scope.

    Returns:
        Per changed file a lens taking a file list leaves out the reason:
        BINARY where git's numstat counts no lines, but not for one that
        became a link, whose text a judge can read, or its size for a blob
        over MAX_BYTES; a submodule is no file, has no size and stays in.

    Raises:
        ScopeError: git names no size for a file, since its content is not
            here, as in a partial clone.
    """
    if not files:
        return {}
    out, rows = {}, git(repo, "diff", "--raw", "-z", "--no-renames", "--diff-filter=ACMRT", *diff_args(scope)).split("\0")
    kinds = {path: (meta.split()[1], meta.split()[-1]) for meta, path in zip(rows[::2], rows[1::2], strict=False)}
    links = {path for path, kind in kinds.items() if kind == ("120000", "T")}
    modules = {path for path, (mode, _) in kinds.items() if mode == "160000"}
    held = sizes(repo, files.values())
    gone = {path: blob for path, blob in files.items() if blob not in held and path not in modules}
    if gone:
        raise ScopeError(f"git holds no content here for {', '.join(sorted(gone))}, so nobody can read the change; `git cat-file -p {min(gone.values())}` fetches it in a partial clone")
    for row in git(repo, "diff", "--numstat", "-z", "--no-renames", *diff_args(scope)).split("\0"):
        parts = row.split("\t", 2)
        if parts[:2] == ["-", "-"] and parts[-1] in files.keys() - links:
            out[parts[-1]] = BINARY
    for path, blob in files.items():
        if path not in out and path not in modules and held[blob] > MAX_BYTES:
            out[path] = f"{held[blob]} bytes, over {MAX_BYTES}"
    return out


def sizes(repo: Path, blobs: Iterable[str]) -> dict[str, int]:
    """Returns:
        The bytes of each blob the repository holds.
    """
    listing = git_bytes(repo, ["cat-file", "--batch-check"], "".join(f"{blob}\n" for blob in blobs).encode()).decode()
    return {fields[0]: int(fields[2]) for fields in map(str.split, listing.splitlines()) if len(fields) == 3 and fields[1] == "blob"}


def domain(path: str) -> str | None:
    """Returns:
        The gettext domain of a generated catalog,
        <root>locale/<lang>/LC_MESSAGES/<name>.po or .pot, as <root><name>;
        None for any other path.
    """
    match = CATALOG.match(path)
    return None if match is None else f"{match.group('root')}{match.group('name')}"


def catalogs(paths: list[str]) -> list[str]:
    return sorted(path for path in paths if domain(path) is not None)


def excludes(paths: list[str]) -> list[str]:
    """Returns:
        The --exclude arguments that keep these paths, glob-escaped, and no
        other out of a lens scanning the whole range.
    """
    return [item for path in paths for item in ("--exclude", glob.escape(path))]


def counted(paths: list[str]) -> int:
    """Returns:
        The size of a review run: its files, all catalogs together as one.
    """
    found = len(catalogs(paths))
    return len(paths) - found + (1 if found else 0)


def changed_lines(repo: Path, scope: Scope) -> int:
    """Returns:
        The added plus removed lines of the change; a binary file counts 0.
    """
    total = 0
    for row in git(repo, "diff", "--numstat", *diff_args(scope)).splitlines():
        added, removed, _ = row.split("\t", 2)
        if added.isdigit() and removed.isdigit():
            total += int(added) + int(removed)
    return total


def branch(repo: Path) -> str | None:
    done = subprocess.run(["git", "symbolic-ref", "--quiet", "--short", "HEAD"], cwd=repo, capture_output=True, text=True, check=False)
    return done.stdout.strip() or None


def patch_id(repo: Path, scope: Scope) -> str:
    """Returns:
        A digest of the change without PLACES, so it stays the same when the
        change moves onto another base; "" for no change.
    """
    patch = git_bytes(repo, ["diff", "--binary", *diff_args(scope)], None)
    # Exception: git patch-id skips white space, so a line of Python moved into another block would keep its answers.
    return hashlib.sha256(PLACES.sub(b"", patch)).hexdigest() if patch.strip() else ""


def trees(repo: Path, base: str, head: str, published: list[str]) -> list[str]:
    """Args:
        published: refs whose commits do not count.

    Returns:
        The tree of every commit a push from base to head sends, once each;
        a new signature keeps them, one more commit adds its own.
    """
    return sorted(set(git(repo, "log", "--no-show-signature", "--format=%T", f"{base}..{head}", "--not", *published).split()))


def sent(repo: Path, scope: Scope) -> str:
    """Returns:
        What the change makes public, for the search for secrets: the tree
        it starts from and the trees() of every commit it sends that the
        default branch does not hold yet; of a merge only with files of its
        own or with commits nobody pushed, as a stamp of its parent knows
        the tree and not what came before; of a staged change and of a
        single commit the files it puts there, so the answer for the one
        holds for the other.
    """
    # Exception: imported here, as remerge imports this module.
    import remerge

    own = git(repo, "diff", "--raw", "--no-abbrev", "--no-renames", "--diff-filter=AMT", *diff_args(scope))
    base = f"{scope.head}^1" if scope.kind == MERGE else scope.base
    if scope.kind == MERGE and not own and git(repo, "rev-list", f"{base}..{scope.head}", "--not", *remerge.covering(repo)).split() in ([], [scope.head]):
        return ""
    found = [] if scope.head is None else trees(repo, base, scope.head, [] if scope.kind == MERGE else remerge.everybodys(repo))
    if scope.head is None or (scope.kind != MERGE and len(found) == 1):
        return own
    return " ".join([git(repo, "rev-parse", f"{base}^{{tree}}").strip(), *found]) if found else ""


def rows(repo: Path, blob: str) -> list[str]:
    """Returns:
        The lines of the blob without the blanks around them.
    """
    return [line.strip() for line in git_bytes(repo, ["cat-file", "blob", blob], None).decode("utf-8", "replace").splitlines()]


def line_text(repo: Path, blob: str, line: int | None) -> str:
    if line is None or line < 1 or not succeeds(repo, "cat-file", "-e", f"{blob}^{{blob}}"):
        return ""
    lines = rows(repo, blob)
    return lines[line - 1] if line <= len(lines) else ""


def tree(repo: Path) -> str:
    return git(repo, "rev-parse", "HEAD^{tree}").strip()


def tree_of(repo: Path, name: str) -> str:
    return git(repo, "rev-parse", "--verify", "--end-of-options", f"{name}^{{tree}}").strip()


def dirty(repo: Path) -> bool:
    return bool(git(repo, "status", "--porcelain", "--untracked-files=no").strip())


def common_dir(repo: Path) -> Path:
    return Path(git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip())


def push_base(repo: Path) -> str | None:
    """Returns:
        The commit a push starts from: the merge base with the upstream, else
        with origin/<branch>, origin/<default> or the local default, so what
        others pushed there meanwhile stays out; the later one with
        origin/<default> for a branch built again on a newer default;
        root_base() without any remote-tracking ref, as a first push sends
        the whole history; None when none exists.
    """
    pushed, default = upstream(repo), default_branch(repo)
    if pushed is None and not remote_refs(repo):
        return root_base(repo)
    remotes = [f"refs/remotes/origin/{name}" for name in (branch(repo), default) if name]
    refs = [ref for ref in (pushed, *remotes, f"refs/heads/{default}") if ref and succeeds(repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")]
    if not refs:
        return None
    base = git(repo, "merge-base", refs[0], "HEAD").strip()
    if f"refs/remotes/origin/{default}" not in refs or succeeds(repo, "merge-base", "--is-ancestor", refs[0], "HEAD"):
        return base
    later = git(repo, "merge-base", f"refs/remotes/origin/{default}", "HEAD").strip()
    return later if succeeds(repo, "merge-base", "--is-ancestor", base, later) else base
