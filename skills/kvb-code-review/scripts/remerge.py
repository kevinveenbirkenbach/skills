from __future__ import annotations

import re
import subprocess
from pathlib import Path

import review_scope
import review_stamp
from review_scope import Scope, ScopeError

PARENTS = 2
ORDINALS = ("first", "second")
NETWORK = re.compile(r"(https?|ssh|git)://|[^/:]+@[^/:]+:")


def scope(repo: Path, sha: str, spec: str) -> Scope:
    """Returns:
        The MERGE scope of the two-parent merge sha at HEAD: from the
        re-merge of its parents (remerged()) to sha, so every lens sees what
        `git show --remerge-diff <sha>` shows, the lines the merger wrote.
        ScopeError when sha is no two-parent merge, is not HEAD, or a parent
        is unreviewed (unreviewed()).
    """
    merge = review_scope.commit(repo, sha)
    parents = review_scope.git(repo, "rev-list", "--parents", "-n", "1", merge).split()[1:]
    if len(parents) != PARENTS:
        raise ScopeError(f"merge {sha}: {merge} has {len(parents)} parent(s); the merge target takes a two-parent merge, the only kind git show --remerge-diff re-merges")
    head = review_scope.commit(repo, "HEAD")
    if merge != head:
        raise ScopeError(f"merge {sha}: {merge} is not HEAD {head}; the merge target reviews HEAD only, as the commits after the merge are no part of its remerge diff: "
                         "review the merge with it checked out, or the whole push as a range")
    refused = unreviewed(repo, parents)
    if refused:
        raise ScopeError(f"merge {sha}: {'; '.join(refused)}")
    return Scope(review_scope.MERGE, remerged(repo, merge, parents), merge, spec)


def remerged(repo: Path, merge: str, parents: list[str]) -> str:
    """Returns:
        The commit, on the first parent, of the tree git merge-tree writes
        for the parents: the re-merge remerge-diff compares the merge with,
        conflict markers included, as merge-tree exits 1 on a conflict.
    """
    done = subprocess.run(["git", "merge-tree", "--write-tree", "--no-messages", "--name-only", *parents], cwd=repo, capture_output=True, text=True, check=False)
    if done.returncode not in (0, 1):
        raise ScopeError(f"git merge-tree {' '.join(parents)}: {done.stderr.strip() or done.returncode}")
    return review_scope.fixed_commit(repo, done.stdout.split("\n", 1)[0].strip(), parents[:1], f"remerge of {merge}")


def defaults(repo: Path, remote: str) -> list[str]:
    """Returns:
        The default branch of the remote: refs/remotes/<remote>/HEAD, else
        main and master there.
    """
    done = subprocess.run(["git", "symbolic-ref", "--quiet", f"refs/remotes/{remote}/HEAD"], cwd=repo, capture_output=True, text=True, check=False)
    return [done.stdout.strip()] if done.returncode == 0 else [f"refs/remotes/{remote}/{name}" for name in review_scope.DEFAULTS]


def tracked(repo: Path) -> tuple[list[str], list[str]]:
    """Returns:
        The branch's upstream and push destination, and the defaults() of the
        remote it pushes to; nothing for a detached HEAD.
    """
    name = review_scope.branch(repo)
    if name is None:
        return [], []
    upstream, pushed, remote = review_scope.git(repo, "for-each-ref", "--format=%(upstream)%00%(push)%00%(push:remotename)", f"refs/heads/{name}").rstrip("\n").split("\0")
    return [upstream, pushed], defaults(repo, remote) if remote else []


def resolved(repo: Path, refs: list[str]) -> list[str]:
    return [ref for ref in dict.fromkeys(refs) if ref.startswith("refs/remotes/") and review_scope.succeeds(repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")]


def covering(repo: Path) -> list[str]:
    """Returns:
        The remote-tracking refs whose history counts as reviewed, as the
        push hook let it out: all of tracked() that resolve.
    """
    own, everyone = tracked(repo)
    return resolved(repo, [*own, *everyone])


def everybodys(repo: Path) -> list[str]:
    """Returns:
        The default branch of the remote, whose history is published for
        everybody, whatever this branch sent before; none where the remote
        reads from or writes to a folder of this machine, which may hold what
        nobody pushed.
    """
    remote = review_scope.remote(repo)
    urls = [review_scope.git(repo, "remote", "get-url", *way, remote).strip() for way in ((), ("--push",))] if remote else [""]
    return resolved(repo, defaults(repo, remote)) if all(map(NETWORK.match, urls)) else []


def unreviewed(repo: Path, parents: list[str]) -> list[str]:
    """Returns:
        Per parent, the first included, that is neither an ancestor of a
        covering() ref nor holds a tree with a clean stamp in the review
        store, why it is refused and what would clear it.
    """
    refs = covering(repo)
    out = []
    for ordinal, parent in zip(ORDINALS, parents, strict=True):
        if any(review_scope.succeeds(repo, "merge-base", "--is-ancestor", parent, ref) for ref in refs):
            continue
        tree = review_scope.git(repo, "rev-parse", f"{parent}^{{tree}}").strip()
        entry = review_stamp.stamp_of(repo, tree)
        if entry is not None and entry["verdict"] == review_stamp.CLEAN:
            continue
        out.append(f"the {ordinal} parent {parent} is unreviewed: it is no ancestor of the covering refs {refs} of the push remote "
                   f"and its tree {tree} has no clean stamp; push it reviewed or stamp it clean where it is HEAD, then retry")
    return out
