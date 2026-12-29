"""Args:
    cwd: the working directory whose repository the diff is taken of.
    tree: for tree_diff, the tree object (git write-tree) diffed against
        HEAD instead of the live index.
    rules: the MEDUSA rules directory, None when MEDUSA is not installed.
    pinned: for bound_diff, what binding returned for the same cwd.
    parents: for commit_tree_diff, the parent commits git commit-tree
        records; the tree is diffed against the first one's tree, against
        nothing without one.

Returns:
    tree_review, bound_review, commit_tree_review: (diff, sealed, files) of
        tree_diff, bound_diff and commit_tree_diff, files as collected()
        returns it.
    remerge_review: (diff, sealed, files) of the tree against remerged()
        of a merge's two parents instead of the first one: what git show
        --remerge-diff shows, only how the merge resolved them, conflict
        markers of the automatic merge on the old side.
    review_diff, tree_diff, bound_diff, commit_tree_diff: (diff, sealed).
        diff is the review
        diff of requirement 003 of the staged tree against HEAD (git diff
        --cached), one {path, status, mode, additions, deletions, patch, note}
        per changed path, sorted by path, status A, M, D, R or B (binary),
        an R or B one that renames.pairs() finds moved with from, its old
        path; path is the file name with bytes that are no UTF-8 written as backslash escapes; mode the git file mode, "old => new"
        when it changed. patch holds the unified hunks; a gitlink side reads
        "Subproject commit <id>" as git diff shows it, and every other side
        reads as escaped() text. patch is empty for an opaque file (status
        B): every side of it is opaque(), its path on the never-diff list
        (never_globs()), for an extension of hub_limits.OPAQUE with
        matching magic bytes in its first BINARY_PROBE bytes (read
        streamed over BLOB_LIMIT), a NUL or a byte that is no UTF-8 among
        them, mode 100644 and no "#!" prefix; its
        note is binary_note() of its new side, its old one when deleted,
        with its A, D or M. patch is empty with an UNSHOWN note for a side
        over BLOB_LIMIT bytes that is not opaque (counted 0/0), a path
        sandbox_paths denies (its FLOOR and the settings' deny lists) and
        every file with changed lines past DIFF_LIMIT bytes of JSON-encoded
        patch text, a masked one included (unshown_paths()). In
        a shown line every match of a MEDUSA secret rule for the file's name
        and every line from an ARMOUR line through its ARMOUR_END line reads
        mask_of() its clear text, MASK for a token-shaped one, else
        MASK_TEXT, and the file carries the note MASKED; when no secret rule
        pattern loads, every text file ships no patch, only its counts and
        the note WITHHELD. sealed maps the path of each MASKED or WITHHELD
        file to its clear patch, while their JSON-encoded text stays within
        SEALED_LIMIT bytes; diff never holds a masked span in clear. The
        diff fails when more
        than FILE_CAP paths changed or one is longer than PATH_LIMIT, a
        settings file sandbox_paths reads is unreadable, the working tree
        lies under a denied path, HEAD exists but its tree cannot be listed,
        HEAD is neither a commit nor unborn, for bound_diff, the index no
        longer matches pinned, or for commit_tree_diff, the tree is no tree
        or a parent no commit of the repository.
    unshown_paths: the files whose patch a diff does not ship.
    merge_preview: what the merge merge_of() found brings in;
        commit_tree_preview: what git diff <parent> <tree> shows for the
        command commit_tree_of() found.

Every git call runs as gitobjects.git() does, and every object is hashed again
before its bytes count, so each reads as the bytes a commit records. No git
diff, checkout or --textconv/--filters read runs: patches are computed here
from raw blobs, so no repository filter, textconv, diff driver or
.gitattributes entry changes what is shown. The permission hook and runner
path (binding, bound_diff, commit_tree_diff, merge_preview,
commit_tree_preview, head_of, commit_of, tree_of, commit_tree_of, merge_of)
runs only plumbing that writes nothing (rev-parse, symbolic-ref, rev-list,
pack-objects to its output, ls-files, cat-file, config); approval.py and the
permission hook's pinned_commit add git write-tree, which writes only tree
objects of the staged index. Trees, history and merges (git init, index-pack,
merge-base, ls-tree, merge-tree --write-tree) are read only in a
gitobjects.neutral_repo(), as staged_tree.reviewed_view() walks history.
Nothing in the working tree is read but a commit's -F message file
(commitwords.message_text()).
"""

from __future__ import annotations

import dataclasses
import difflib
import functools
import hashlib
import json
import os
from pathlib import Path

import hub_limits
import renames
import sandbox_paths
from accounthome import ACCOUNT_HOME
from commitwords import (
    COMMIT_MESSAGE_LIMIT,
    commit_of,
    commit_parts,
    commit_tree_of,
    merge_of,
    message_text,
    tree_of,
)
from diffmask import hit_spans, masked, masked_patch, merged, text_lines
from fileforms import binary_note, escaped, external, never_globs, opaque
from gitobjects import (
    FIXED_ENV,
    GIT,
    GIT_TIMEOUT,
    GITLINK,
    OBJECT_ID,
    PASSED_ENV,
    SAFE,
    TRUSTED_PATH,
    DiffError,
    absent,
    commit_behind,
    commit_bytes,
    copied,
    git,
    git_env,
    listed,
    listed_tree,
    merge_base,
    neutral_repo,
    remerged,
    tree_paths,
    within,
)
from plumbing import Contents, Pair, Side, blob_sizes, blobs, gitlink, streamed, typed
from secretrules import (
    CACHE,
    RULES_HOME,
    Rules,
    any_pattern,
    cached_rules,
    fresh_rules,
    parsed_rules,
    rule_patterns,
    rules_digest,
    rules_root,
)
from wholefiles import masked_texts, whole
from worktrees import (
    TOPLEVELS,
    binding,
    denied_roots,
    flagged,
    head_of,
    head_tree,
    parent_tree,
    pinned_commit,
    staged,
    toplevel,
)

__all__ = [
    "ACCOUNT_HOME", "COMMIT_MESSAGE_LIMIT", "FIXED_ENV", "GIT", "GIT_TIMEOUT", "OBJECT_ID", "PASSED_ENV", "RULES_HOME", "SAFE", "TOPLEVELS", "TRUSTED_PATH",
    "binding", "commit_of", "commit_parts", "commit_tree_of", "flagged", "fresh_rules", "git_env", "masked", "masked_texts", "merge_of", "merged", "message_text",
    "pinned_commit", "rules_digest", "rules_root", "tree_of",
]

DIFF_LIMIT = hub_limits.DIFF_LIMIT
FILE_CAP = hub_limits.FILE_CAP
PATH_LIMIT = hub_limits.PATH_LIMIT
WITHHELD = hub_limits.WITHHELD
MASKED = hub_limits.MASKED
MASK = hub_limits.MASK
OVER_DIFF = hub_limits.OVER_DIFF
OVER_BLOB = hub_limits.OVER_BLOB
DENIED = hub_limits.DENIED
UNSHOWN = hub_limits.UNSHOWN
SEALED_LIMIT = hub_limits.SEALED_LIMIT
FILES_LIMIT = hub_limits.FILES_LIMIT
BLOB_LIMIT = 2 << 20
CONTEXT = 3
Sides = tuple[dict, dict, Contents]
Oversize = dict[str, tuple[bytes, int, str]]


@dataclasses.dataclass
class Shipment:
    """Attributes:
        spent, kept, filled: the bytes of JSON-encoded text diff, sealed and
            files hold of DIFF_LIMIT, SEALED_LIMIT and FILES_LIMIT.
        full: whether a patch ran past DIFF_LIMIT; none ships after it.
    """

    spent: int
    kept: int = 0
    filled: int = 0
    full: bool = False
    diff: list[dict] = dataclasses.field(default_factory=list)
    sealed: dict[str, str] = dataclasses.field(default_factory=dict)
    files: dict[str, dict] = dataclasses.field(default_factory=dict)

    def patch_of(self, lines: list[str]) -> str:
        patch = "\n".join(lines)
        size = encoded_size(patch) - encoded_size("")
        self.full = self.full or self.spent + size > DIFF_LIMIT
        if self.full:
            return ""
        self.spent += size
        return patch

    def seal(self, path: str, clear: list[str]) -> bool:
        patch = "\n".join(clear)
        size = encoded_size(patch)
        if self.kept + size > SEALED_LIMIT:
            return False
        self.sealed[path] = patch
        self.kept += size
        return True

    def add(self, found: dict, lines: list[str], clear: list[str] | None) -> None:
        """Args:
            found, lines, clear: what path_entry() gives of one path.
        """
        patch = self.patch_of(lines)
        if (lines and not patch) or (clear is not None and not self.seal(found["path"], clear)):
            found = {**found, "note": OVER_DIFF}
        self.diff.append({**found, "patch": patch})

    def add_files(self, path: str, texts: dict[str, str | None]) -> None:
        size = sum(encoded_size(text) for text in texts.values() if text is not None)
        if self.filled + size <= FILES_LIMIT:
            self.files[path] = texts
            self.filled += size


def secret_rules(root: Path | None) -> Rules | None:
    return cached_rules(root, CACHE, parsed_rules)


def bound_diff(cwd: Path, pinned: str, rules: Path | None) -> tuple[list[dict], dict[str, str]]:
    diff, sealed, _ = bound_review(cwd, pinned, rules)
    return diff, sealed


def bound_review(cwd: Path, pinned: str, rules: Path | None) -> tuple[list[dict], dict[str, str], dict[str, dict]]:
    index = staged(toplevel(cwd))
    if hashlib.sha256(index).hexdigest() != pinned:
        raise DiffError("the staged tree changed while its preview was read")
    return collected(cwd, sides(cwd, None, index), rules)


def sides(cwd: Path, tree: str | None, index: bytes | None, parents: list[str] | None = None) -> Sides:
    top = toplevel(cwd)
    roots = denied_roots(top)
    old = head_tree(top) if parents is None else parent_tree(top, parents)
    if tree is not None:
        new = tree_paths(top, tree)
    else:
        new = listed(index if index is not None else staged(top), 1)
    return old, new, denied_contents(top, roots, old, new)


def denied_contents(top: Path, roots: list[str], old: dict, new: dict) -> Contents:
    """Returns:
        None for the object of every side of a path under top that
        sandbox_paths denies, so collected() never reads it.
    """
    return dict.fromkeys(side[path][1] for side in (old, new) for path in side if sandbox_paths.denied(os.path.join(top, path), roots))


def entry(head: dict, before: bytes | None, after: bytes | None, rules: Rules | None, unread: str) -> tuple[dict, list[str], list[str] | None]:
    """Args:
        head: the entry's path, status and mode.
        unread: the UNSHOWN note the entry carries when a side is None.

    Returns:
        The diff entry without its patch, the patch lines to show, and the
        clear lines when they differ from those shown (masked or withheld),
        else None; none with the note unread for a side that was not read.
        Both sides read as escaped() text, whatever bytes they hold.
    """
    found = {**head, "additions": 0, "deletions": 0, "note": ""}
    if before is None or after is None:
        return {**found, "note": unread}, [], None
    texts = (escaped(before), escaped(after))
    lines = list(difflib.unified_diff(*map(text_lines, texts), lineterm="", n=CONTEXT))[2:]
    found.update(counts(lines))
    if not any_pattern(rules):
        return {**found, "note": WITHHELD}, [], lines or None
    patterns = rule_patterns(head["path"], rules)
    shown = masked_patch(lines, *(hit_spans(text, patterns) for text in texts))
    if shown == lines:
        return found, lines, None
    return {**found, "note": MASKED}, shown, lines


def counts(lines: list[str]) -> dict[str, int]:
    return {"additions": sum(1 for line in lines if line.startswith("+")), "deletions": sum(1 for line in lines if line.startswith("-"))}


def content_of(side: Side, contents: Contents) -> bytes | None:
    if side is None:
        return b""
    if side[0] == GITLINK:
        return f"Subproject commit {side[1]}\n".encode("ascii")
    return contents.get(side[1])


def review_diff(cwd: Path, rules: Path | None) -> tuple[list[dict], dict[str, str]]:
    return built(cwd, sides(cwd, None, None), rules)


def tree_diff(cwd: Path, tree: str, rules: Path | None) -> tuple[list[dict], dict[str, str]]:
    return built(cwd, sides(cwd, tree, None), rules)


def tree_review(cwd: Path, tree: str, rules: Path | None) -> tuple[list[dict], dict[str, str], dict[str, dict]]:
    return collected(cwd, sides(cwd, tree, None), rules)


def commit_tree_diff(cwd: Path, tree: str, parents: list[str], rules: Path | None) -> tuple[list[dict], dict[str, str]]:
    diff, sealed, _ = commit_tree_review(cwd, tree, parents, rules)
    return diff, sealed


def commit_tree_review(cwd: Path, tree: str, parents: list[str], rules: Path | None) -> tuple[list[dict], dict[str, str], dict[str, dict]]:
    typed(toplevel(cwd), tree, parents)
    return collected(cwd, sides(cwd, tree, None, parents), rules)


def remerge_review(cwd: Path, tree: str, parents: list[str], rules: Path | None) -> tuple[list[dict], dict[str, str], dict[str, dict]]:
    """Args:
        parents: the two parents of the merge whose tree is tree.

    Returns:
        collected() of tree against remerged() of the parents, in
        a neutral_repo() of cwd's that is gone afterwards; paths
        sandbox_paths denies under cwd's worktree stay unread.
    """
    top = toplevel(cwd)
    if len(parents) != 2:
        raise DiffError("a resolution view takes a merge of exactly two parents")
    typed(top, tree, parents)
    roots = denied_roots(top)
    new = tree_paths(top, tree)
    with neutral_repo(top, parents) as bare:
        old = listed_tree(bare, remerged(top, bare, parents, sandbox_paths.closed(top, roots)))
        contents = denied_contents(top, roots, old, new)
        changed = {side[path] for path in old.keys() | new.keys() if old.get(path) != new.get(path) for side in (old, new) if path in side}
        copied(top, bare, set(absent(bare, {oid for mode, oid in changed if mode != GITLINK and oid not in contents})))
        return collected(bare, (old, new, contents), rules)


def commit_facts(top: Path, commit: str) -> tuple[str, str, str]:
    """Returns:
        (tree, parents space-joined, message) as the bytes of commit record
        them.
    """
    head, _, message = commit_bytes(top, commit).decode("utf-8", "surrogateescape").partition("\n\n")
    fields = [line.split(" ") for line in head.split("\n")]
    return fields[0][1], " ".join(field[1] for field in fields if field[0] == "parent"), message


def merge_preview(cwd: Path, target: str, rules: Path | None) -> dict:
    """Returns:
        {head, base, target, diff}: what git merge of the commit target, or
        of the annotated tag target, brings into HEAD, the tree of that
        commit (commit_behind()) against its merge base with HEAD, secrets
        masked; target is that commit, the sealed clear patches stay behind.
    """
    top = toplevel(cwd)
    head = head_of(top)
    commit = commit_behind(top, target)
    base = merge_base(top, head, commit)
    tree = commit_facts(top, commit)[0]
    return {"head": head, "base": base, "target": commit, "diff": commit_tree_diff(top, tree, [base], rules)[0]}


def commit_tree_preview(cwd: Path, tree: str, parent: str, rules: Path | None) -> dict:
    """Returns:
        {head, base, target, diff}: what git diff <parent> <tree> shows, the
        tree against the parent's tree, secrets masked; head and base are
        the parent, target the tree. A parent or tree the repository lacks
        fails with git's own error line; neither git diff nor commit-tree
        runs, so no repository config can start a diff driver.
    """
    top = toplevel(cwd)
    for oid in (parent, tree):
        git(top, ["cat-file", "-t", oid], None)
    return {"head": parent, "base": parent, "target": tree, "diff": commit_tree_diff(top, tree, [parent], rules)[0]}


def fetched(cwd: Path, old: dict, new: dict, changed: list[str], contents: Contents) -> Oversize:
    """Returns:
        streamed() of every changed blob over BLOB_LIMIT; contents gains
        every other one.
    """
    needed = {side[path][1] for side in (old, new) for path in changed if path in side and side[path][0] != GITLINK and side[path][1] not in contents}
    sizes = blob_sizes(cwd, needed)
    contents.update(blobs(cwd, {oid for oid in needed if sizes[oid] <= BLOB_LIMIT}))
    return {oid: streamed(cwd, oid, sizes[oid]) for oid in sorted(needed) if sizes[oid] > BLOB_LIMIT}


def shown_path(path: str) -> str:
    shown = path.encode("utf-8", "surrogateescape").decode("utf-8", "backslashreplace")
    within(len(shown), PATH_LIMIT, f"a changed path runs past {PATH_LIMIT} characters, the most a preview takes")
    return shown


def path_entry(path: str, pair: Pair, contents: Contents, oversize: Oversize, policy: tuple[Rules | None, tuple[str, ...]]) -> tuple[dict, list[str], list[str] | None]:
    """Args:
        pair: the path's old and new side, None where it does not exist.
        oversize: streamed() of each blob over BLOB_LIMIT (fetched()).
        policy: (secret_rules(), never_globs()): the rules entry() masks
            with and the never-diff list opaque() reads.
    """
    rules, never = policy
    head = head_entry(path, pair)
    sides = [side for side in pair if side is not None]
    if any(side[1] in contents and contents[side[1]] is None for side in sides):
        return entry(head, None, None, rules, DENIED)
    heads = {side[1]: oversize[side[1]][0] if side[1] in oversize else content_of(side, contents) for side in sides}
    if all(opaque(head["path"], side, heads[side[1]], never) for side in sides):
        return opaque_entry(head, sides[-1][1], heads, oversize), [], None
    return entry(head, content_of(pair[0], contents), content_of(pair[1], contents), rules, OVER_BLOB)


def opaque_entry(head: dict[str, str], oid: str, heads: dict[str, bytes], oversize: Oversize) -> dict:
    """Args:
        oid: the blob of the new side, of the old one when deleted.
        heads: each side's whole content, only its first bytes in oversize.
    """
    size, digest = oversize[oid][1:] if oid in oversize else (len(heads[oid]), hashlib.sha256(heads[oid]).hexdigest())
    return {**head, "status": "B", "additions": 0, "deletions": 0, "note": binary_note(size, digest, head["status"])}


def head_entry(path: str, pair: Pair) -> dict[str, str]:
    before, after = pair
    status = "A" if before is None else "D" if after is None else "M"
    modes = list(dict.fromkeys(side[0] for side in pair if side is not None))
    return {"path": shown_path(path), "status": status, "mode": " => ".join(modes)}


def unshown_paths(diff: list[dict]) -> list[str]:
    """Returns:
        The paths of the text files of diff whose patch it does not ship:
        status other than B, an empty patch, and an UNSHOWN note or changed
        lines without a MASKED or WITHHELD note, whose sealed patch a
        reveal shows instead.
    """
    return [entry["path"] for entry in diff if entry["status"] != "B" and not entry["patch"] and (entry["note"] in UNSHOWN or (entry["note"] not in (MASKED, WITHHELD) and entry["additions"] + entry["deletions"] > 0))]


def encoded_size(text: str) -> int:
    return len(json.dumps(text, ensure_ascii=False).encode("utf-8"))


def built(cwd: Path, found_sides: Sides, rules: Path | None) -> tuple[list[dict], dict[str, str]]:
    diff, sealed, _ = collected(cwd, found_sides, rules)
    return diff, sealed


def collected(cwd: Path, found_sides: Sides, rules: Path | None) -> tuple[list[dict], dict[str, str], dict[str, dict]]:
    """Returns:
        (diff, sealed, files) as built() gives diff and sealed; files maps
        each path whose whole() is not None to it while their JSON-encoded
        text stays within FILES_LIMIT bytes.
    """
    old, new, contents = found_sides
    moved = renames.pairs(found_sides, (functools.partial(git, cwd), DiffError), FILE_CAP)
    changed = sorted(path for path in {*old, *new} - {*moved.values()} if old.get(path) != new.get(path))
    within(len(changed), FILE_CAP, f"{len(changed)} paths changed, a preview lists at most {FILE_CAP}")
    sources = {**dict(zip(changed, changed, strict=True)), **moved}
    shown_sources = {path: shown_path(source) for path, source in sources.items()}
    oversize = fetched(cwd, old, new, [*changed, *moved.values()], contents)
    policy = (secret_rules(rules), never_globs())
    shipment = Shipment(encoded_size("") * len(changed))
    for path in changed:
        pair = (old.get(sources[path]), new.get(path))
        found, lines, clear = path_entry(path, pair, contents, oversize, policy)
        found = renames.moved(found, shown_sources[path])
        if external(path, pair[1], contents, lines):
            found, lines, clear = {**found, "note": hub_limits.EXTERNAL}, [], None
        elif gitlink(pair[1]) and not found["note"]:
            found = {**found, "note": hub_limits.GITLINK_NOTE}
        texts = whole(found, pair, contents, policy[0])
        if texts is not None:
            shipment.add_files(found["path"], texts)
        shipment.add(found, lines, clear)
    return shipment.diff, shipment.sealed, shipment.files
