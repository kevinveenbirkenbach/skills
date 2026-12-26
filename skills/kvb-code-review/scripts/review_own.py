"""Which answers of the search for secrets speak of the change itself, not of what it brings along."""

from __future__ import annotations

import re
from pathlib import Path

import remerge
import review_scope

LENS = "secrets"
COMMIT = re.compile(r"@([0-9a-f]{12}):")
SHORT = 12


def names(repo: Path, commits: set[str]) -> set[str]:
    """Returns:
        Every path the commits write; of a merge the ones that differ from
        all its parents.
    """
    return set(review_scope.git(repo, "log", "--no-walk", "--no-show-signature", "-c", "--no-renames", "--name-only", "-z", "--format=", *sorted(commits)).split("\0")) if commits else set()


def staged(repo: Path, base: str) -> set[str]:
    return set(review_scope.git(repo, "diff", "--cached", "--name-only", "--no-renames", "-z", base).split("\0"))


def brought(repo: Path, scope: review_scope.Scope) -> tuple[set[str], set[str]]:
    """Returns:
        (short commits, paths) that come with the change and are not its
        own: what everybody's branch holds already, and for the merge target
        also what was pushed before. A stamp of a parent does not count, as it
        knows the tree and not what came before.
    """
    if scope.head is None:
        refs = remerge.everybodys(repo)
        merged = "MERGE_HEAD^{commit}"
        known = review_scope.succeeds(repo, "rev-parse", "--verify", "--quiet", merged) and any(review_scope.succeeds(repo, "merge-base", "--is-ancestor", merged, ref) for ref in refs)
        return set(), staged(repo, scope.base) - staged(repo, merged) if known else set()
    base, refs = (f"{scope.head}^1", remerge.covering(repo)) if scope.kind == review_scope.MERGE else (scope.base, remerge.everybodys(repo))
    every = set(review_scope.git(repo, "rev-list", f"{base}..{scope.head}").split())
    own = {scope.head, *review_scope.git(repo, "rev-list", f"{base}..{scope.head}", "--not", *refs).split()}
    return {commit[:SHORT] for commit in every - own}, names(repo, every - own) - names(repo, own)


def own(repo: Path, scope: review_scope.Scope, findings: list[dict]) -> list[dict]:
    """Returns:
        The findings without those of LENS on what the change only brings
        along; one whose commit or path nobody knows stays.
    """
    if not any(entry["lens"] == LENS for entry in findings):
        return findings
    commits, paths = brought(repo, scope)

    def foreign(entry: dict) -> bool:
        named = COMMIT.search(entry["rule"])
        return entry["lens"] == LENS and (named[1] in commits if named else entry["path"] in paths)

    return [entry for entry in findings if not foreign(entry)]
