#!/usr/bin/env python3
"""
Args:
    --repo: a worktree of the repository; default the current directory.
    --subject: the planned commit subject, compared with recent subjects.
    --offline: skip the open pull requests of origin and upstream and, in a
        cloud session, the look for branches that are not fetched; stderr
        says so.
    --json: print {"branch", "branch_match", "branch_ref", "branch_path",
        "history", "history_match", "history_sha", "history_why", "matches",
        "unread"}
        instead of two lines; ref, path, sha and why of the worst match feed
        kvb-quality-score's --branch-match "<ref>:<path>" and
        --history-match "<sha> <why>".

Returns:
    score prints 🌿 Branch and 📜 History, 0 to 100 each; below GATE the
    caller stops the commit (kvb-git-commit-next step 2). Exit 0, 2 on a
    repository without a staged change, when a `gh` call fails and, in a
    cloud session (CLAUDE_CODE_REMOTE=true), on a shallow clone, without a
    place for the index or when origin does not answer: what nobody read
    would score as 100. A pull request whose diff GitHub refuses is named on
    stderr and in "unread" and the search goes on with the others; it is a
    failed call only when not one diff came and the reason is not its size.
    --offline asks neither gh nor origin. A cloud session
    asks for the open pull requests over REST when `gh pr` is refused.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import aware_store as store
import cloudside

GATE = 80
NEAR_PRINT = 12
SAME_PRINT = 6
PR_TTL = 900
CHURN_DAYS = 30
SUBJECT_DAYS = 90
PENALTY = {"twin": 0, "near-file": 20, "similar-path": 35, "similar-content": 50, "pr-path": 35, "pr-diff": 20, "reverts": 40, "reapplies": 30, "readds": 60, "in-tree": 50, "churn": 70, "subject": 70, "sidetree": 35}
TOO_LARGE = re.compile(r"HTTP 406|too_large")
SLUG = re.compile(r"github\.com[:/]([^/\s]+/[^/\s]+?)(?:\.git)?$")


def distance(a: str, b: str) -> int:
    row = list(range(len(b) + 1))
    for i, left in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, right in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (left != right))
    return row[-1]


def akin(path: str, other: str) -> bool:
    same_dir = path.rsplit("/", 1)[0] == other.rsplit("/", 1)[0] if "/" in path or "/" in other else True
    mine, theirs = store.stem(path), store.stem(other)
    shortest = min(len(mine), len(theirs))
    allowed = 0 if shortest < 6 else 1 if shortest < 10 else 2
    return path != other and same_dir and distance(mine, theirs) <= allowed


def near(a: int, b: int, limit: int) -> bool:
    return bool(a and b) and (a ^ b).bit_count() <= limit


def diff_prints(diff: str) -> dict[str, int]:
    """Args:
        diff: a unified git diff of one or more files.

    Returns:
        {path: simhash of the lines the diff adds to that file}.
    """
    added: dict[str, list[str]] = {}
    path = None
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            path = line.rsplit(" b/", 1)[-1]
            added[path] = []
        elif path is not None and line.startswith("+") and not line.startswith("+++"):
            added[path].append(line[1:])
    return {name: store.simhash("\n".join(lines).encode()) for name, lines in added.items()}


def staged(repo: Path) -> dict:
    patch = store.git(repo, "diff", "--cached")
    added = [line.split("\t", 1)[1] for line in store.text(repo, "diff", "--cached", "--no-renames", "--name-status", "--diff-filter=A").splitlines() if "\t" in line]
    changed = store.text(repo, "diff", "--cached", "--name-only").split("\n")
    forward = store.text_lines(store.git(repo, "patch-id", "--stable", stdin=patch))
    backward = store.text_lines(store.git(repo, "patch-id", "--stable", stdin=store.git(repo, "diff", "--cached", "-R")))
    return {
        "patch": forward[0][0] if forward else "",
        "reverse": backward[0][0] if backward else "",
        "added": {path: store.simhash(store.git(repo, "show", f":{path}")[: store.FINGERPRINT_BYTES]) for path in added},
        "changed": [path for path in changed if path],
        "prints": diff_prints(store.text(repo, "diff", "--cached", "--no-renames")),
        "empty": not patch.strip(),
    }


def branch_matches(db, repo: Path, key: str, change: dict, inside: set[str]) -> list[dict]:
    found = []
    for (sha,) in db.execute("select sha from commits where repo = ? and patch = ? and patch != ''", (key, change["patch"])):
        if sha not in inside:
            found.append({"kind": "twin", "sha": sha, "path": ""})
    rows = db.execute("select sha, path, print from paths where repo = ? and status = 'A'", (key,)).fetchall()
    for path, mine in change["added"].items():
        for sha, other, other_print in rows:
            if sha in inside:
                continue
            if akin(path, other):
                found.append({"kind": "near-file" if near(mine, other_print, NEAR_PRINT) else "similar-path", "sha": sha, "path": other})
            elif other != path and near(mine, other_print, SAME_PRINT):
                found.append({"kind": "similar-content", "sha": sha, "path": other})
    return found


def sidetrees(db, repo: Path, key: str) -> list[Path]:
    """Returns:
        The other worktrees of repo and every clone that scored before and
        whose own settings store.quiet() finds harmless; repo itself is
        entered as a clone for the next score.
    """
    here = Path(store.text(repo, "rev-parse", "--show-toplevel").strip())
    trees = {Path(line.split(" ", 1)[1]) for line in store.text(repo, "worktree", "list", "--porcelain").splitlines() if line.startswith("worktree ")}
    db.execute("create table if not exists clones (repo text, path text, primary key (repo, path))")
    db.execute("insert or ignore into clones values (?, ?)", (key, str(here)))
    db.commit()
    trees |= {Path(path) for (path,) in db.execute("select path from clones where repo = ?", (key,)) if Path(path) not in trees and store.quiet(Path(path))}
    return sorted(trees - {here})


def sidetree_matches(db, repo: Path, key: str, change: dict) -> list[dict]:
    found = []
    for tree in sidetrees(db, repo, key):
        if not (tree / ".git").exists():
            continue
        status = store.text(tree, "status", "--porcelain=v1", "-uall", "--ignore-submodules=all", "--no-renames").splitlines()
        theirs = [line[3:] for line in status if line[:2] in ("A ", "AM", "??")]
        for path in change["added"]:
            for other in theirs:
                if other == path or akin(path, other):
                    found.append({"kind": "sidetree", "sha": "", "path": f"{tree}:{other}"})
        edited = {line[3:] for line in status if line[:2] not in ("A ", "AM", "??")} & set(change["prints"])
        prints = diff_prints(store.text(tree, "diff", *store.PLAIN, "--ignore-submodules=all", "HEAD", "--no-renames", "--", *sorted(edited))) if edited else {}
        found += [{"kind": "sidetree", "sha": "", "path": f"{tree}:{path}"} for path in sorted(edited) if near(change["prints"][path], prints.get(path, 0), SAME_PRINT)]
    return found


def slugs(repo: Path) -> list[str]:
    if cloudside.cloud():
        return cloudside.slugs(repo)
    urls = [store.text(repo, "remote", "get-url", name).strip() for name in ("origin", "upstream")]
    return sorted({match.group(1) for url in urls if (match := SLUG.search(url))})


def gh(command: list[str]) -> str | None:
    """Returns:
        What the command prints, None when it failed and a cloud session can
        still ask over REST.

    Raises:
        cloudside.Unanswered: the command failed or gh is not there.
    """
    asked = " ".join(command[:4])
    try:
        done = subprocess.run(command, capture_output=True, text=True, errors="replace", check=False)
    except OSError as error:
        raise cloudside.Unanswered(f"`{asked}` did not start: {error.strerror}") from error
    if done.returncode == 0:
        return done.stdout
    if cloudside.cloud():
        return None
    raise cloudside.Unanswered(f"`{asked}` failed with exit {done.returncode}: {cloudside.plain(done.stderr.strip()[-200:])}".rstrip(": "))


def open_pulls(slug: str, command: list[str]) -> list[dict]:
    said = gh(command)
    return cloudside.pulls(slug) if said is None else json.loads(said or "[]")


def added_lines(slug: str, number: int, command: list[str]) -> dict[str, int]:
    said = gh(command)
    return diff_prints(cloudside.diff(slug, number) if said is None else said)


def twin(path: str, others: list[str]) -> str | None:
    return next((other for other in others if other == path or akin(path, other)), None)


class Diffs:
    """Args:
        db: store.connect().
    """

    def __init__(self, db):
        self.db = db
        self.read = 0
        self.unread: dict[str, cloudside.Unanswered] = {}

    def prints(self, slug: str, pr: dict) -> dict[str, int]:
        """Returns:
            diff_prints() of the pull request, {} for one GitHub refuses,
            which unread then names with the reason.
        """
        command = ["gh", "pr", "diff", str(pr["number"]), "--repo", slug]
        try:
            found = store.remembered(self.db, f"{' '.join(command)} @{pr.get('headRefOid', '')}", PR_TTL, lambda: added_lines(slug, pr["number"], command))
        except cloudside.Unanswered as reason:
            self.unread[f"{slug}#{pr['number']}"] = reason
            return {}
        self.read += 1
        return found

    def left_out(self) -> dict[str, str]:
        """Returns:
            The pull requests nobody compared, each with its reason.

        Raises:
            cloudside.Unanswered: no diff came at all, and one was refused
                for something else than its size: GitHub answers nobody.
        """
        refused = [reason for reason in self.unread.values() if not TOO_LARGE.search(str(reason))]
        if refused and not self.read:
            raise refused[0]
        return {name: str(reason) for name, reason in self.unread.items()}


def pr_matches(db, repo: Path, change: dict, diffs: Diffs) -> Iterator[dict]:
    """Returns:
        pr-path for an open PR that adds a file of the same or a similar
        name, pr-diff for one whose diff adds near the same lines to a file
        the change touches.
    """
    for slug in slugs(repo):
        yield from slug_matches(db, slug, change, diffs)


def slug_matches(db, slug: str, change: dict, diffs: Diffs) -> Iterator[dict]:
    command = ["gh", "pr", "list", "--repo", slug, "--state", "open", "--limit", "200", "--json", "number,files,headRefOid"]
    for pr in store.remembered(db, " ".join(command), PR_TTL, lambda: open_pulls(slug, command)):
        paths = [entry.get("path", "") for entry in pr.get("files") or []]
        ref = f"{slug}#{pr['number']}"
        yield from ({"kind": "pr-path", "sha": ref, "path": hit} for hit in (twin(path, paths) for path in change["added"]) if hit)
        shared = sorted(set(paths) & set(change["prints"]))
        theirs = diffs.prints(slug, pr) if shared else {}
        yield from ({"kind": "pr-diff", "sha": ref, "path": path} for path in shared if near(change["prints"][path], theirs.get(path, 0), SAME_PRINT))


def history_matches(db, repo: Path, key: str, change: dict, inside: set[str], subject: str) -> list[dict]:
    found = []
    now = time.time()
    for sha, patch, ts in db.execute("select sha, patch, ts from commits where repo = ?", (key,)):
        if sha not in inside or not patch:
            continue
        if patch == change["reverse"]:
            found.append({"kind": "reverts", "sha": sha, "path": ""})
        elif patch == change["patch"]:
            found.append({"kind": "reapplies", "sha": sha, "path": ""})
    for sha, path in db.execute("select sha, path from paths where repo = ? and status = 'D'", (key,)):
        if sha in inside and path in change["added"]:
            found.append({"kind": "readds", "sha": sha, "path": path})
    tree = store.text(repo, "ls-files").splitlines()
    for path in change["added"]:
        twin = next((other for other in tree if akin(path, other)), None)
        if twin:
            found.append({"kind": "in-tree", "sha": "HEAD", "path": twin})
    for path in change["changed"]:
        recent = store.text(repo, "log", f"--since={CHURN_DAYS} days ago", "--format=%H %s", "--", path).splitlines()
        if len(recent) >= 3 and any(line.split(" ", 1)[-1].startswith("Revert") for line in recent):
            found.append({"kind": "churn", "sha": recent[0].split()[0], "path": path})
    if subject:
        wanted = " ".join(subject.lower().split())
        for sha, said, ts in db.execute("select sha, subject, ts from commits where repo = ?", (key,)):
            if sha in inside and now - ts <= SUBJECT_DAYS * 86400 and " ".join(said.lower().split()) == wanted:
                found.append({"kind": "subject", "sha": sha, "path": ""})
    return found


def scored(found: list[dict]) -> tuple[int, dict | None]:
    worst = min(found, key=lambda match: PENALTY[match["kind"]], default=None)
    return (100 if worst is None else PENALTY[worst["kind"]]), worst


def where(repo: Path, match: dict) -> str:
    found = match["sha"]
    if re.fullmatch(r"[0-9a-f]{40}", found):
        refs = store.text(repo, "branch", "-a", "--contains", found, "--format=%(refname:short)").split()
        return refs[0] if refs else found[:12]
    return found


def named(repo: Path, match: dict | None) -> str:
    return "" if match is None else cloudside.plain(f"{match['kind']}: {match['path'] or '-'} on {where(repo, match)}")


def complete(repo: Path, offline: bool) -> None:
    cloudside.refuse("aware", cloudside.shallow(repo))
    if not offline:
        cloudside.refuse("aware", cloudside.unfetched(repo))
    else:
        print(f"aware: --offline: {'branches that are not fetched and ' if cloudside.cloud() else ''}open pull requests are not compared; run it again without --offline to include them", file=sys.stderr)


def compared(repo: Path, change: dict, args: argparse.Namespace) -> tuple[list[dict], list[dict], dict[str, str]]:
    """Returns:
        The matches of the change on branches and open pull requests, those in the history, and each pull request
        nobody compared with its reason (Diffs.left_out()).
    """
    db = store.connect()
    key, _ = store.index(db, repo)
    inside = set(store.text(repo, "rev-list", f"--since={store.WINDOW_DAYS} days ago", "HEAD").split())
    diffs = Diffs(db)
    branch = branch_matches(db, repo, key, change, inside) + sidetree_matches(db, repo, key, change) + ([] if args.offline else list(pr_matches(db, repo, change, diffs)))
    unread = diffs.left_out()
    return branch, history_matches(db, repo, key, change, inside, args.subject), unread


def score(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    change = staged(repo)
    if change["empty"]:
        print("aware: nothing staged", file=sys.stderr)
        return 2
    complete(repo, args.offline)
    branch, history, unread = compared(repo, change, args)
    for name, reason in unread.items():
        print(f"aware: {name} is not compared, {reason}; open it and compare it by hand", file=sys.stderr)
    (branch_score, branch_worst), (history_score, history_worst) = scored(branch), scored(history)
    result = {
        "branch": branch_score, "branch_match": named(repo, branch_worst),
        "branch_ref": where(repo, branch_worst) if branch_worst else "", "branch_path": branch_worst["path"] if branch_worst else "",
        "history": history_score, "history_match": named(repo, history_worst),
        "history_sha": history_worst["sha"] if history_worst else "", "history_why": history_worst["kind"] if history_worst else "",
        "matches": branch + history,
        "unread": sorted(unread),
    }
    if args.json:
        print(json.dumps(result))
    else:
        print(f"🌿 Branch: {branch_score} %" + (f" ({result['branch_match']})" if branch_worst else ""))
        print(f"📜 History: {history_score} %" + (f" ({result['history_match']})" if history_worst else ""))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="aware")
    sub = parser.add_subparsers(dest="verb", required=True)
    for verb in ("index", "score"):
        one = sub.add_parser(verb)
        one.add_argument("--repo", default=".")
        if verb == "score":
            one.add_argument("--subject", default="")
            one.add_argument("--offline", action="store_true")
            one.add_argument("--json", action="store_true")
    args = parser.parse_args()
    cloudside.refuse("aware", store.homeless())
    if args.verb == "index":
        key, added = store.index(store.connect(), Path(args.repo).resolve())
        print(f"aware: indexed {added} commits of {key[:12]}")
        return 0
    try:
        return score(args)
    except cloudside.Unanswered as reason:
        print(f"aware: no score, {reason}; --offline leaves the open pull requests out", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
