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
        --cached), one {path, status, mode, additions, deletions, patch,
        note} per changed path, sorted by path, status A, M, D or B
        (binary); path is the file name with bytes that are no UTF-8
        written as backslash escapes; mode the git file mode, "old => new"
        when it changed. patch holds the unified hunks; a gitlink side reads
        "Subproject commit <id>" as git diff shows it, and every other side
        reads as escaped() text. patch is empty for an opaque file (status
        B): every side of it is opaque(), its extension in
        hub_limits.OPAQUE with matching magic bytes in its first
        BINARY_PROBE bytes (read streamed over BLOB_LIMIT), a NUL or a byte
        that is no UTF-8 among them, mode 100644 and no "#!" prefix; its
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
    binding: what a commit records, for the permission hook to bind an
        allow to: the sha256 of staged() (the mode, object id and name of
        every index entry git write-tree records, so no intent-to-add one;
        an index with unmerged paths fails).
    commit_of: the directory of a single git commit that records exactly
        the staged index, None for any other command.
    tree_of: (directory, tree, parents) of a single git commit-tree whose
        tree and parents are full object ids, which no later write can
        change; None for any other command.
    commit_tree_of: (directory, tree, parent) of a tree_of command with at
        least one parent, the first one; None without -p.
    commit_tree_preview: what git diff <parent> <tree> shows for it.
    merge_of: (directory, target) of a single git merge of one full object
        id; merge_preview: what that merge brings in; head_of: the commit
        HEAD names.
    commit_parts: (directory, message paragraphs, trailers, signoff,
        whether the message comes from a file) of a commit_of command whose
        only message source is -m or one -F file message_text() reads;
        pinned_commit: the binding, tree, parent and branch the permission
        hook pins for it.

Every git call runs GIT with core.fsmonitor, core.hooksPath, the attributes
files, lazy fetching, replace refs, grafts, the system and the global config
off, and an environment of only PASSED_ENV and FIXED_ENV (PATH set to
TRUSTED_PATH), so every object reads as the bytes a commit records. No git
diff, checkout or --textconv/--filters read runs: patches are computed here
from raw blobs, so no repository filter, textconv, diff driver or
.gitattributes entry changes what is shown. The permission hook and runner path
(binding, bound_diff, commit_tree_diff, merge_preview, commit_tree_preview,
head_of, commit_of, tree_of, commit_tree_of, merge_of) runs only plumbing that writes nothing (rev-parse,
merge-base, symbolic-ref, ls-tree, ls-files, cat-file, config); approval.py
and the permission hook's pinned_commit add git write-tree, which writes
only tree objects of the staged index; remerge_review runs git init and git
merge-tree --write-tree only in a fresh bare repository under a temporary
directory that reads the repository's objects through an alternates file
(neutral()), so no repository config, attribute, merge driver or commit-graph
applies and nothing is written to the repository; staged_tree.reviewed_view()
walks history only in such a repository too. The diff itself is computed here:
the permission hook and the runner call this outside the sandbox in a directory the agent
chose, where a planted repository config, hook, filter, diff driver, promisor
remote or program on PATH must start nothing, and nothing in the working tree
is read but a commit's -F message file that lies under one of the roots
message_text() checks, never the working tree itself.
"""

from __future__ import annotations

import bisect
import codecs
import contextlib
import difflib
import fnmatch
import hashlib
import itertools
import json
import os
import pwd
import re
import stat
import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path

import hub_limits
import sandbox_paths
from shell_segments import git_words, index_only, long_option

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
BINARY_PROBE = 8000
CONTEXT = 3
VALUE_FLOOR = 6
VALUE_SEPARATOR = re.compile(r"[=:]")
VALUE_QUOTES = "\"'` \t"
VALUE_QUOTED = re.compile(r'"([^"]*)"|\'([^\']*)\'|`([^`]*)`')
GIT_TIMEOUT = 30
GITLINK = "160000"
LFS_POINTER = b"version https://git-lfs"
EXTERNAL_ATTRIBUTE = re.compile(r"(?<![\w-])(?:filter|working-tree-encoding)\b")
SECRET_CWE = re.compile(r"CWE-(?:259|321|540|798)\b")
ACCOUNT_HOME = Path(pwd.getpwuid(os.getuid()).pw_dir)
AGENTS_SHARED = ACCOUNT_HOME / ".local" / "state" / "agents-shared"
COMMIT_MESSAGE_LIMIT = hub_limits.COMMIT_MESSAGE_LIMIT
RULES_HOME = ACCOUNT_HOME / ".local" / "pipx" / "venvs" / "medusa-security" / "lib"
RULES_TAIL = "python3*/site-packages/medusa/rules"
CACHE = ACCOUNT_HOME / ".cache" / "kvb-orchestrator" / "secret-rules.json"
GIT = "/usr/bin/git"
TRUSTED_PATH = "/usr/bin:/bin"
SAFE = (GIT, "--no-pager", "--no-lazy-fetch", "--no-replace-objects", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-c", "core.attributesFile=/dev/null")
PASSED_ENV = ("HOME", "LANG", "LC_ALL", "LC_CTYPE")
FIXED_ENV = {"GIT_OPTIONAL_LOCKS": "0", "GIT_NO_LAZY_FETCH": "1", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_NO_REPLACE_OBJECTS": "1",
             "GIT_GRAFT_FILE": os.devnull, "GIT_ATTR_NOSYSTEM": "1", "PATH": TRUSTED_PATH}
INTENT_TO_ADD = 0x20000000
TOPLEVELS: dict[str, tuple[Path, tuple]] = {}
TOPLEVELS_KEPT = 64
DEBUG_LINES = 5
QUIET_FLAGS = frozenset({"quiet", "no-verify", "no-edit", "gpg-sign", "no-gpg-sign", "no-amend"})
SHORT_VALUED = {"m": "message", "F": "file", "S": ""}
LS_FILES = ["ls-files", "-s", "-z", "--debug"]
OBJECT_ID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
TREE_ARGS = ("-m", "-F", "-p")
SIGNING = ("--gpg-sign", "--no-gpg-sign")
MERGE_ARGS = ("-m", "-F")
MERGE_VALUED = ("-S", "--gpg-sign=", "--message=", "--file=")
MERGE_FLAGS = frozenset({
    "--ff-only", "--ff", "--no-ff", "--edit", "--no-edit", "--verify", "--no-verify", "--commit", "--no-commit", "--squash", "--no-squash", "-q", "--quiet",
    "-v", "--verbose", "--stat", "--no-stat", "-n", "--log", "--no-log", "--signoff", "--no-signoff", "--progress", "--no-progress", *SIGNING,
})
LAYOUT = "unexpected ls-files --debug layout"
RECORD = re.compile(rb"[0-7]{6} (?:[0-9a-f]{40}|[0-9a-f]{64}) [0-3]\t.+", re.DOTALL)
FLAGS_LINE = re.compile(rb"  size: [0-9]+\tflags: ([0-9a-f]+)")
ARMOUR =re.compile(r"-----BEGIN [A-Z0-9 ]+-----")
ARMOUR_END = re.compile(r"-----END [A-Z0-9 ]+-----")
HUNK = re.compile(r"@@ -([0-9]+)(?:,[0-9]+)? \+([0-9]+)(?:,[0-9]+)? @@")
CONTROL = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f⟨⟩\udc80-\udcff]")
Patterns = list[re.Pattern]
Rules = list[tuple[tuple[str, ...], Patterns]]
Spans = list[list[tuple[int, int]]]


class DiffError(Exception):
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


def git(cwd: Path, args: list[str], data: bytes | None) -> bytes:
    try:
        done = subprocess.run([*SAFE, *args], cwd=cwd, input=data, capture_output=True, timeout=GIT_TIMEOUT, check=False, env=git_env())
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DiffError(f"git {args[0]} failed to start: {error}") from error
    if done.returncode != 0:
        raise DiffError(f"git {' '.join(args)} failed: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout


def listed(raw: bytes, object_field: int) -> dict[str, tuple[str, str]]:
    found = {}
    for record in raw.split(b"\0"):
        head, _, path = record.partition(b"\t")
        if path:
            fields = head.decode("ascii").split()
            found[path.decode("utf-8", "surrogateescape")] = (fields[0], fields[object_field])
    return found


def blob_sizes(cwd: Path, oids: set[str]) -> dict[str, int]:
    order = sorted(oids)
    lines = git(cwd, ["cat-file", "--batch-check"], "".join(f"{oid}\n" for oid in order).encode()).decode("ascii").splitlines() if order else []
    fields = {oid: line.split() for oid, line in zip(order, lines, strict=True)}
    missing = sorted(oid for oid, found in fields.items() if len(found) != 3)
    if missing:
        raise DiffError(f"objects missing from the repository: {' '.join(missing)}")
    return {oid: int(found[2]) for oid, found in fields.items()}


def blobs(cwd: Path, oids: set[str]) -> dict[str, bytes]:
    order = sorted(oids)
    if not order:
        return {}
    out = git(cwd, ["cat-file", "--batch"], "".join(f"{oid}\n" for oid in order).encode())
    found, at = {}, 0
    for oid in order:
        end = out.index(b"\n", at)
        size = int(out[at:end].split()[2])
        found[oid] = out[end + 1 : end + 1 + size]
        at = end + 2 + size
    return found


def streamed(cwd: Path, oid: str) -> tuple[bytes, int, str]:
    """Returns:
        The first BINARY_PROBE bytes of blob oid, its size and its sha256,
        read in chunks so a blob over BLOB_LIMIT is never held whole.
    """
    digest, probe, size = hashlib.sha256(), b"", 0
    try:
        with subprocess.Popen([*SAFE, "cat-file", "blob", oid], cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=git_env()) as process:
            for chunk in iter(lambda: process.stdout.read(1 << 20), b""):
                probe = probe or chunk[:BINARY_PROBE]
                digest.update(chunk)
                size += len(chunk)
            code = process.wait(timeout=GIT_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DiffError(f"git cat-file failed to start: {error}") from error
    if code != 0:
        raise DiffError(f"git cat-file blob {oid} failed")
    return probe, size, digest.hexdigest()


def binary_note(size: int, digest: str, status: str) -> str:
    return f"binary {hub_limits.BINARY_CHANGES[status]}, {size} bytes, sha256 {digest}"


def escaped(data: bytes) -> str:
    """Returns:
        data as UTF-8 text, every control character but tab and newline
        written as <U+XXXX> and every byte that is no UTF-8 as <0xXX>, in
        angle brackets U+27E8 and U+27E9, so no byte hides in a shown patch.
    """
    return CONTROL.sub(lambda hit: f"⟨U+{ord(hit[0]):04X}⟩" if ord(hit[0]) < 0xDC00 else f"⟨0x{ord(hit[0]) - 0xDC00:02X}⟩", data.decode("utf-8", "surrogateescape"))


def opaque(path: str, side: tuple[str, str], head: bytes) -> bool:
    kinds = hub_limits.OPAQUE.get(hub_limits.extension(path), ())
    magic = any(all(head[at : at + len(magic)] == magic for at, magic in kind) for kind in kinds)
    return side[0] == hub_limits.OPAQUE_MODE and not head.startswith(b"#!") and magic and not textual(head)


def textual(head: bytes) -> bool:
    try:
        codecs.getincrementaldecoder("utf-8")().decode(head, final=False)
    except UnicodeDecodeError:
        return False
    return b"\0" not in head


def stat_mark(path: Path) -> tuple[int, int] | None:
    try:
        found = os.stat(path)
    except OSError:
        return None
    return found.st_ino, found.st_mtime_ns


def git_marks(top: Path) -> tuple:
    """Returns:
        The (inode, mtime) of top's .git, its HEAD, packed-refs and
        refs/heads, which change when the worktree, HEAD, a branch or
        packed-refs moves; () when the .git file cannot be read.
    """
    marker, gitdir = top / ".git", top / ".git"
    try:
        if marker.is_file():
            gitdir = Path(os.path.realpath(top / marker.read_text(encoding="utf-8").strip().removeprefix("gitdir:").strip()))
        common = Path(os.path.realpath(gitdir / (gitdir / "commondir").read_text(encoding="utf-8").strip())) if (gitdir / "commondir").is_file() else gitdir
    except OSError:
        return ()
    return tuple(stat_mark(path) for path in (marker, gitdir / "HEAD", common / "packed-refs", common / "refs" / "heads"))


def toplevel(cwd: Path) -> Path:
    """Returns:
        The real path of cwd's worktree root, from git once per directory
        until git_marks() of that root changes.
    """
    key = os.path.realpath(cwd)
    held = TOPLEVELS.get(key)
    if held is not None and held[1] and held[1] == git_marks(held[0]):
        return held[0]
    top = Path(os.path.realpath(git(cwd, ["rev-parse", "--show-toplevel"], None).decode("utf-8", "surrogateescape").strip()))
    if len(TOPLEVELS) >= TOPLEVELS_KEPT:
        TOPLEVELS.clear()
    TOPLEVELS[key] = (top, git_marks(top))
    return top


def flagged(raw: bytes) -> list[tuple[bytes, int]]:
    """Args:
        raw: what git ls-files -s -z --debug prints.

    Returns:
        Per index entry its -s -z record without the NUL and its flags.

    Raises:
        DiffError: with LAYOUT when a record is no RECORD or is not followed
            by DEBUG_LINES debug lines ending in a FLAGS_LINE.
    """
    chunks = raw.split(b"\0")
    found, record = [], chunks[0]
    for chunk in chunks[1:]:
        lines = chunk.split(b"\n", DEBUG_LINES)
        flags = FLAGS_LINE.fullmatch(lines[-2]) if len(lines) == DEBUG_LINES + 1 else None
        if flags is None or not RECORD.fullmatch(record):
            raise DiffError(LAYOUT)
        found.append((record, int(flags.group(1), 16)))
        record = lines[-1]
    if record:
        raise DiffError(LAYOUT)
    return found


def staged(top: Path) -> bytes:
    """Returns:
        The git ls-files -s -z records of the entries git write-tree and git
        commit record: every index entry but an intent-to-add one.

    Raises:
        DiffError: for an index with unmerged paths, as git write-tree.
    """
    return staged_of(git(top, LS_FILES, None))


def staged_of(raw: bytes) -> bytes:
    found = flagged(raw)
    if any(record.partition(b"\t")[0].split()[2:] != [b"0"] for record, _ in found):
        raise DiffError("the index holds unmerged paths")
    return b"".join(record + b"\0" for record, flags in found if not flags & INTENT_TO_ADD)


def binding(cwd: Path) -> str:
    return hashlib.sha256(staged(toplevel(cwd))).hexdigest()


def bound_diff(cwd: Path, pinned: str, rules: Path | None) -> tuple[list[dict], dict[str, str]]:
    diff, sealed, _ = bound_review(cwd, pinned, rules)
    return diff, sealed


def bound_review(cwd: Path, pinned: str, rules: Path | None) -> tuple[list[dict], dict[str, str], dict[str, dict]]:
    index = staged(toplevel(cwd))
    if hashlib.sha256(index).hexdigest() != pinned:
        raise DiffError("the staged tree changed while its preview was read")
    return collected(cwd, sides(cwd, None, index), rules)


def sides(cwd: Path, tree: str | None, index: bytes | None, parents: list[str] | None = None) -> tuple[dict, dict, dict[str, bytes | None]]:
    top = toplevel(cwd)
    roots = denied_roots(top)
    old = head_tree(top) if parents is None else parent_tree(top, parents)
    if tree is not None:
        new = listed(git(top, ["ls-tree", "-r", "-z", "--full-tree", tree], None), 2)
    else:
        new = listed(index if index is not None else staged(top), 1)
    return old, new, denied_contents(top, roots, old, new)


def denied_contents(top: Path, roots: list[str], old: dict, new: dict) -> dict[str, bytes | None]:
    """Returns:
        None for the object of every side of a path under top that
        sandbox_paths denies, so collected() never reads it.
    """
    return dict.fromkeys(side[path][1] for side in (old, new) for path in side if sandbox_paths.denied(os.path.join(top, path), roots))


def denied_roots(top: Path) -> list[str]:
    try:
        roots = sandbox_paths.denied_roots(top)
    except sandbox_paths.Unreadable as error:
        raise DiffError(str(error)) from error
    if sandbox_paths.denied(str(top), roots):
        raise DiffError(f"the working tree {top} lies under a path the sandbox denies reading")
    return roots


def head_tree(top: Path) -> dict[str, tuple[str, str]]:
    """Returns:
        The paths of HEAD's tree; none for an unborn HEAD, a symbolic ref
        to a branch that does not exist yet.

    Raises:
        DiffError: when HEAD resolves but its tree cannot be listed, or
            neither resolves nor is a symbolic ref.
    """
    try:
        git(top, ["rev-parse", "-q", "--verify", "HEAD"], None)
    except DiffError:
        git(top, ["symbolic-ref", "-q", "HEAD"], None)
        return {}
    return listed(git(top, ["ls-tree", "-r", "-z", "--full-tree", "HEAD"], None), 2)


def parent_tree(top: Path, parents: list[str]) -> dict[str, tuple[str, str]]:
    return listed(git(top, ["ls-tree", "-r", "-z", "--full-tree", parents[0]], None), 2) if parents else {}


def text_lines(text: str) -> list[str]:
    lines = text.split("\n")
    return lines[:-1] if lines[-1] == "" else lines


def rules_digest(root: Path | None) -> str:
    """Returns:
        The sha256 hex of the canonical [path, sha256 of its bytes] of every
        rule file under root, sorted: what the review digest binds of the
        rules its diff was masked with, and the key secret_rules() caches
        the parsed rules under in CACHE; "" without a rules directory.
    """
    if root is None or not root.is_dir():
        return ""
    found = [[str(file.relative_to(root)), hashlib.sha256(file.read_bytes()).hexdigest()] for file in sorted(root.rglob("*.yaml"))]
    return hashlib.sha256(json.dumps(found, separators=(",", ":")).encode()).hexdigest()


def secret_rules(root: Path | None) -> Rules | None:
    """Returns:
        Per MEDUSA rule whose cwe names hard-coded credentials, its file
        globs and compiled patterns (flags as MEDUSA compiles them); cached
        in CACHE under the rules_digest() of the rule files' content. None
        without rules or PyYAML, or when a rule file cannot be read or
        parsed.
    """
    if root is None or not root.is_dir():
        return None
    files = sorted(root.rglob("*.yaml"))
    try:
        signature = rules_digest(root)
    except OSError:
        return None
    try:
        cached = json.loads(CACHE.read_text(encoding="utf-8"))
        if cached.get("signature") == signature:
            return loaded(cached["rules"])
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        pass
    raw = parsed_rules(files)
    if raw is None:
        return None
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps({"signature": signature, "rules": raw}), encoding="utf-8")
    except OSError:
        pass
    return loaded(raw)


def fresh_rules(root: Path | None) -> Rules | None:
    """Returns:
        secret_rules() parsed from the rule files themselves, never read
        from or written to CACHE.
    """
    raw = None if root is None or not root.is_dir() else parsed_rules(sorted(root.rglob("*.yaml")))
    return None if raw is None else loaded(raw)


def loaded(raw: list) -> Rules:
    return [(tuple(map(str, globs)), compiled(list(map(str, patterns)))) for globs, patterns in raw]


def parsed_rules(files: list[Path]) -> list[list] | None:
    try:
        import yaml
    except ImportError:
        return None
    found = []
    for file in files:
        try:
            text = file.read_text(encoding="utf-8", errors="replace")
            data = (yaml.safe_load(text) or {}) if SECRET_CWE.search(text) else {}
        except (OSError, RecursionError, yaml.YAMLError):
            return None
        if not isinstance(data, list | dict):
            return None
        for rule in data if isinstance(data, list) else data.get("rules") or []:
            if isinstance(rule, dict) and SECRET_CWE.match(str(rule.get("cwe") or "")) and rule.get("patterns"):
                types = rule.get("file_types") or ["*"]
                globs = [str(kind) if "*" in str(kind) else f"*.{str(kind).lstrip('.')}" for kind in types]
                found.append([globs, [str(pattern) for pattern in rule["patterns"]]])
    return found


def compiled(patterns: list[str]) -> Patterns:
    found = []
    for pattern in patterns:
        try:
            found.append(re.compile(pattern, re.IGNORECASE | re.MULTILINE))
        except re.error:
            continue
    return found


def rules_root() -> Path | None:
    found = sorted(RULES_HOME.glob(RULES_TAIL))
    return found[-1] if found else None


def rule_patterns(path: str, rules: Rules) -> Patterns:
    name = Path(path).name.lower()
    return [pattern for globs, found in rules if any(fnmatch.fnmatchcase(name, glob.lower()) for glob in globs) for pattern in found]


def any_pattern(rules: Rules | None) -> bool:
    return bool(rules) and any(patterns for _, patterns in rules)


def armour_lines(lines: list[str]) -> set[int]:
    """Returns:
        The numbers (from 0) of every line from an ARMOUR line through its
        ARMOUR_END line, through the last line when no end follows.
    """
    found, inside = set(), False
    for number, line in enumerate(lines):
        inside = inside or ARMOUR.search(line) is not None
        if inside:
            found.add(number)
            inside = ARMOUR_END.search(line) is None
    return found


def hit_spans(text: str, patterns: Patterns) -> Spans:
    """Returns:
        Per line of text (text_lines), the [start, end) columns that a match
        of a pattern covers, the whole line inside an armour block.
    """
    lines = text_lines(text)
    spans: Spans = [[] for _ in lines]
    starts = list(itertools.accumulate((len(line) + 1 for line in lines), initial=0))
    for number in armour_lines(lines):
        spans[number].append((0, len(lines[number])))
    for pattern in patterns:
        for match in pattern.finditer(text):
            for number in range(bisect.bisect_right(starts, match.start()) - 1, len(lines)):
                if starts[number] >= match.end():
                    break
                begin, end = max(match.start(), starts[number]) - starts[number], min(match.end(), starts[number] + len(lines[number])) - starts[number]
                if end > begin:
                    spans[number].append((begin, end))
    return spans


def merged(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    found: list[tuple[int, int]] = []
    for begin, end in sorted(spans):
        if found and begin <= found[-1][1]:
            found[-1] = (found[-1][0], max(found[-1][1], end))
        else:
            found.append((begin, end))
    return found


def mask_of(clear: str) -> str:
    return MASK if hub_limits.TOKEN.fullmatch(clear) else hub_limits.MASK_TEXT


def masked(line: str, spans: list[tuple[int, int]]) -> str:
    parts, at = [], 0
    for begin, end in merged(spans):
        parts += [line[at:begin], mask_of(line[begin:end])]
        at = end
    return "".join([*parts, line[at:]])


def masked_patch(lines: list[str], old: Spans, new: Spans) -> list[str]:
    """Args:
        lines: unified diff lines from the first hunk header on.
        old, new: hit_spans() of the old and the new text.

    Returns:
        The lines with every span of their old or new line masked; a
        context line takes the spans of both sides.
    """
    found, before, after = [], 0, 0
    for line in lines:
        hunk = HUNK.match(line)
        if hunk:
            before, after = int(hunk.group(1)) - 1, int(hunk.group(2)) - 1
            found.append(line)
            continue
        sign, spans = line[:1], []
        if sign in " -":
            spans += old[before]
            before += 1
        if sign in " +":
            spans += new[after]
            after += 1
        found.append(sign + masked(line[1:], spans) if spans else line)
    return found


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
    found.update(additions=sum(1 for line in lines if line.startswith("+")), deletions=sum(1 for line in lines if line.startswith("-")))
    if not any_pattern(rules):
        return {**found, "note": WITHHELD}, [], lines or None
    patterns = rule_patterns(head["path"], rules)
    shown = masked_patch(lines, *(hit_spans(text, patterns) for text in texts))
    if shown == lines:
        return found, lines, None
    return {**found, "note": MASKED}, shown, lines


def content_of(side: tuple[str, str] | None, contents: dict[str, bytes | None]) -> bytes | None:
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


def typed(top: Path, tree: str, parents: list[str]) -> None:
    """Raises:
        DiffError unless tree is a tree and every parent a commit of top's
        repository.
    """
    ids = [tree, *parents]
    kinds = git(top, ["cat-file", "--batch-check=%(objecttype)"], "".join(f"{oid}\n" for oid in ids).encode()).decode("ascii").split("\n")[:-1]
    if kinds != ["tree", *["commit"] * len(parents)]:
        raise DiffError("git commit-tree names a tree that is no tree or a parent that is no commit here")


def neutral(bare: Path, top: Path) -> None:
    """Args:
        bare: an empty directory that becomes the bare repository.
        top: the worktree whose repository's objects it reads.

    Raises:
        DiffError unless bare becomes a bare repository of top's object
        format, without template, with core.commitGraph off as its only
        config of its own, whose alternates file names the objects folder
        of top's repository.
    """
    form = git(top, ["rev-parse", "--show-object-format"], None).decode("ascii").strip()
    common = git(top, ["rev-parse", "--path-format=absolute", "--git-common-dir"], None).decode("utf-8", "surrogateescape").strip()
    git(bare, ["init", "--bare", "-q", "--template=", f"--object-format={form}", "."], None)
    git(bare, ["config", "core.commitGraph", "false"], None)
    (bare / "objects" / "info").mkdir(parents=True, exist_ok=True)
    (bare / "objects" / "info" / "alternates").write_text(f"{Path(common).resolve() / 'objects'}\n", encoding="utf-8")


@contextlib.contextmanager
def neutral_repo(top: Path) -> Iterator[Path]:
    """Yields:
        A neutral() repository of top's in a temporary directory, removed
        when the block ends.
    """
    with tempfile.TemporaryDirectory(prefix="kvb-remerge-") as scratch:
        bare = Path(scratch)
        neutral(bare, top)
        yield bare


def remerged(bare: Path, parents: list[str]) -> str:
    """Args:
        bare: a neutral() repository.
        parents: a merge's two parents, full object ids.

    Returns:
        The tree git merge-tree --write-tree writes there of their automatic
        merge, every conflicted file holding its conflict markers labelled
        with the parent ids; the same tree for the same parents on the same
        git version, which approval.py request and verify both run on this
        host. DiffError when merge-tree fails, not when it conflicts.
    """
    try:
        done = subprocess.run([*SAFE, "merge-tree", "--write-tree", "--no-messages", *parents], cwd=bare, capture_output=True, timeout=GIT_TIMEOUT, check=False, env=git_env())
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DiffError(f"git merge-tree failed to start: {error}") from error
    tree = done.stdout.decode("ascii", "replace").split("\n", 1)[0]
    if done.returncode not in (0, 1) or not OBJECT_ID.fullmatch(tree):
        raise DiffError(f"git merge-tree of {' '.join(parents)} failed: {done.stderr.decode('utf-8', 'replace').strip()}")
    return tree


def remerge_review(cwd: Path, tree: str, parents: list[str], rules: Path | None) -> tuple[list[dict], dict[str, str], dict[str, dict]]:
    """Args:
        parents: the two parents of the merge whose tree is tree.

    Returns:
        collected() of tree against remerged() of the parents, in a
        neutral() repository of cwd's that is gone afterwards; paths
        sandbox_paths denies under cwd's worktree stay unread.
    """
    top = toplevel(cwd)
    if len(parents) != 2:
        raise DiffError("a resolution view takes a merge of exactly two parents")
    typed(top, tree, parents)
    roots = denied_roots(top)
    with neutral_repo(top) as bare:
        old = listed(git(bare, ["ls-tree", "-r", "-z", "--full-tree", remerged(bare, parents)], None), 2)
        new = listed(git(bare, ["ls-tree", "-r", "-z", "--full-tree", tree], None), 2)
        return collected(bare, (old, new, denied_contents(top, roots, old, new)), rules)


def head_of(cwd: Path) -> str:
    return git(toplevel(cwd), ["rev-parse", "--verify", "HEAD^{commit}"], None).decode("ascii").strip()


def merge_preview(cwd: Path, target: str, rules: Path | None) -> dict:
    """Returns:
        {head, base, target, diff}: what git merge of the commit target
        brings into HEAD, the tree of target against its merge base with
        HEAD, secrets masked; the sealed clear patches stay behind.
    """
    top = toplevel(cwd)
    head = head_of(top)
    base = git(top, ["merge-base", head, target], None).decode("ascii").strip()
    tree = git(top, ["rev-parse", "--verify", f"{target}^{{tree}}"], None).decode("ascii").strip()
    return {"head": head, "base": base, "target": target, "diff": commit_tree_diff(top, tree, [base], rules)[0]}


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


def fetched(cwd: Path, old: dict, new: dict, changed: list[str], contents: dict[str, bytes | None]) -> dict[str, tuple[bytes, int, str]]:
    """Returns:
        streamed() of every changed blob over BLOB_LIMIT; contents gains
        every other one.
    """
    needed = {side[path][1] for side in (old, new) for path in changed if path in side and side[path][0] != GITLINK and side[path][1] not in contents}
    sizes = blob_sizes(cwd, needed)
    contents.update(blobs(cwd, {oid for oid in needed if sizes[oid] <= BLOB_LIMIT}))
    return {oid: streamed(cwd, oid) for oid in sorted(needed) if sizes[oid] > BLOB_LIMIT}


def shown_path(path: str) -> str:
    shown = path.encode("utf-8", "surrogateescape").decode("utf-8", "backslashreplace")
    if len(shown) > PATH_LIMIT:
        raise DiffError(f"a changed path runs past {PATH_LIMIT} characters, the most a preview takes")
    return shown


def path_entry(path: str, pair: tuple[tuple[str, str] | None, tuple[str, str] | None], contents: dict[str, bytes | None], oversize: dict[str, tuple[bytes, int, str]], rules: Rules | None) -> tuple[dict, list[str], list[str] | None]:
    """Args:
        pair: the path's old and new side, None where it does not exist.
        oversize: streamed() of each blob over BLOB_LIMIT (fetched()).
    """
    before, after = pair
    status = "A" if before is None else "D" if after is None else "M"
    modes = list(dict.fromkeys(side[0] for side in pair if side is not None))
    head = {"path": shown_path(path), "status": status, "mode": " => ".join(modes)}
    if any(side is not None and side[1] in contents and contents[side[1]] is None for side in pair):
        return entry(head, None, None, rules, DENIED)
    heads = {side[1]: oversize[side[1]][0] if side[1] in oversize else content_of(side, contents) for side in pair if side is not None}
    if all(side is None or opaque(path, side, heads[side[1]]) for side in pair):
        oid = (before if status == "D" else after)[1]
        size, digest = oversize[oid][1:] if oid in oversize else (len(heads[oid]), hashlib.sha256(heads[oid]).hexdigest())
        return {**head, "status": "B", "additions": 0, "deletions": 0, "note": binary_note(size, digest, status)}, [], None
    return entry(head, content_of(before, contents), content_of(after, contents), rules, OVER_BLOB)


def external(path: str, side: tuple[str, str] | None, contents: dict[str, bytes | None], lines: list[str]) -> bool:
    """Args:
        side: the path's new side, None when the commit deletes it.
        lines: its patch lines as path_entry() shows them.

    Returns:
        Whether what the commit records for path is not what a checkout
        writes or runs: a Git LFS pointer, a .lfsconfig, or a
        .gitattributes whose patch adds a filter= or working-tree-encoding
        line.
    """
    name = path.rsplit("/", 1)[-1]
    pointer = side is not None and (contents.get(side[1]) or b"").startswith(LFS_POINTER)
    attributes = name == ".gitattributes" and any(line.startswith("+") and EXTERNAL_ATTRIBUTE.search(line) for line in lines)
    return pointer or name == ".lfsconfig" or attributes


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


def secret_values(line: str, spans: list[tuple[int, int]]) -> set[str]:
    """Returns:
        Per merged span of line: its text, the contents of every quoted
        string in it and, for a key=value or key: value match, the text
        after the first separator without quotes; each at least VALUE_FLOOR
        characters long, so a one-letter value never blanks a whole file.
    """
    found: set[str] = set()
    for piece in (line[begin:end] for begin, end in merged(spans)):
        found |= {piece.strip(), VALUE_SEPARATOR.split(piece, maxsplit=1)[-1].strip().strip(VALUE_QUOTES)}
        found |= {quoted for groups in VALUE_QUOTED.findall(piece) for quoted in groups}
    return {value for value in found if len(value) >= VALUE_FLOOR}


def values_index(values: set[str]) -> tuple[frozenset[str], dict[str, list[int]], frozenset[str]]:
    """Returns:
        (values, lengths, prefixes), built once for a whole file pair: the
        distinct value lengths, longest first, under each first VALUE_FLOOR
        characters, and those prefixes.

    A regex alternation or a startswith() per value is no index here: both
    try every value at each position, 10 s for 5000 values sharing a prefix
    over 175 KB; a set lookup per distinct length is not.
    """
    lengths: dict[str, set[int]] = {}
    for value in values:
        lengths.setdefault(value[:VALUE_FLOOR], set()).add(len(value))
    return frozenset(values), {prefix: sorted(found, reverse=True) for prefix, found in lengths.items()}, frozenset(lengths)


def value_spans(line: str, index: tuple[frozenset[str], dict[str, list[int]], frozenset[str]]) -> list[tuple[int, int]]:
    """Returns:
        The span of the longest value of values_index() starting at each
        position of line, overlapping ones included.
    """
    values, lengths, prefixes = index
    found: list[tuple[int, int]] = []
    for at in range(len(line) - VALUE_FLOOR + 1):
        prefix = line[at:at + VALUE_FLOOR]
        if prefix in prefixes:
            size = next((size for size in lengths[prefix] if line[at:at + size] in values), 0)
            if size:
                found.append((at, at + size))
    return found


def masked_texts(texts: list[str | None], patterns: Patterns) -> list[str | None]:
    """Args:
        texts: the old and the new whole text, None for a missing side.

    Returns:
        Each text with every line whose text some side covers by a secret
        span masked: partly by those spans when every occurrence of that
        line text on both sides carries the same spans, else whole; and
        every occurrence anywhere in either text of a secret_values() of
        either side masked, so no secret of one place or one side ships in
        clear at another.
    """
    sides = [None if text is None else list(zip(text_lines(text), hit_spans(text, patterns), strict=True)) for text in texts]
    pairs = [pair for side in sides if side is not None for pair in side]
    seen: dict[str, set[tuple[tuple[int, int], ...]]] = {}
    for line, spans in pairs:
        seen.setdefault(line, set()).add(tuple(merged(spans)))
    covered = {line: kinds for line, kinds in seen.items() if any(kinds)}
    values = values_index({value for line, spans in pairs if spans for value in secret_values(line, spans)})

    def shown(line: str) -> str:
        kinds = covered.get(line, set())
        if len(kinds) > 1:
            return mask_of(line)
        spans = [*(span for kind in kinds for span in kind), *value_spans(line, values)]
        return masked(line, spans) if spans else line

    return [None if side is None else "\n".join(shown(line) for line, _ in side) for side in sides]


def whole(found: dict, pair: tuple[tuple[str, str] | None, tuple[str, str] | None], contents: dict[str, bytes | None], rules: Rules | None) -> dict | None:
    """Args:
        found: the diff entry of the path, without its patch.
        pair: the path's old and new side, None where it does not exist.

    Returns:
        {"old", "new"}: the whole text of each side masked by
        masked_texts(), at least as far as its patch; None for a
        side that does not exist. None for a binary or withheld file, a
        gitlink, a side over BLOB_LIMIT or one sandbox_paths denies.
    """
    if found["status"] == "B" or found["note"] == WITHHELD or not any_pattern(rules) or any(side is not None and side[0] == GITLINK for side in pair):
        return None
    texts = [None if side is None else contents.get(side[1]) for side in pair]
    if any(side is not None and text is None for side, text in zip(pair, texts, strict=True)):
        return None
    patterns = rule_patterns(found["path"], rules)
    old, new = masked_texts([None if text is None else escaped(text) for text in texts], patterns)
    return {"old": old, "new": new}


def built(cwd: Path, found_sides: tuple[dict, dict, dict[str, bytes | None]], rules: Path | None) -> tuple[list[dict], dict[str, str]]:
    diff, sealed, _ = collected(cwd, found_sides, rules)
    return diff, sealed


def collected(cwd: Path, found_sides: tuple[dict, dict, dict[str, bytes | None]], rules: Path | None) -> tuple[list[dict], dict[str, str], dict[str, dict]]:
    """Returns:
        (diff, sealed, files) as built() gives diff and sealed; files maps
        each path whose whole() is not None to it while their JSON-encoded
        text stays within FILES_LIMIT bytes.
    """
    old, new, contents = found_sides
    changed = sorted(path for path in {*old, *new} if old.get(path) != new.get(path))
    if len(changed) > FILE_CAP:
        raise DiffError(f"{len(changed)} paths changed, a preview lists at most {FILE_CAP}")
    for path in changed:
        shown_path(path)
    oversize = fetched(cwd, old, new, changed, contents)
    secrets = secret_rules(rules)
    diff, sealed, spent, kept, full = [], {}, 0, 0, False
    files, filled = {}, 0
    for path in changed:
        found, lines, clear = path_entry(path, (old.get(path), new.get(path)), contents, oversize, secrets)
        if external(path, new.get(path), contents, lines):
            found, lines, clear = {**found, "note": hub_limits.EXTERNAL}, [], None
        elif new.get(path) is not None and new[path][0] == GITLINK and not found["note"]:
            found = {**found, "note": hub_limits.GITLINK_NOTE}
        texts = whole(found, (old.get(path), new.get(path)), contents, secrets)
        size = 0 if texts is None else sum(encoded_size(text) for text in texts.values() if text is not None)
        if texts is not None and filled + size <= FILES_LIMIT:
            files[found["path"]] = texts
            filled += size
        patch = "\n".join(lines)
        size = encoded_size(patch)
        full = full or spent + size > DIFF_LIMIT
        if full:
            patch = ""
        else:
            spent += size
        if lines and not patch:
            found = {**found, "note": OVER_DIFF}
        elif clear is not None and kept + encoded_size("\n".join(clear)) <= SEALED_LIMIT:
            sealed[found["path"]] = "\n".join(clear)
            kept += encoded_size(sealed[found["path"]])
        elif clear:
            found = {**found, "note": OVER_DIFF}
        diff.append({**found, "patch": patch})
    return diff, sealed, files


def commit_parts(command: str, cwd: str) -> tuple[Path, list[str], list[str], bool, bool] | None:
    """Returns:
        For a commit_of() command whose words are only -m/--message, one
        -F/--file never beside -m (git refuses that pair), --trailer,
        -s/--signoff and QUIET_FLAGS (-q, -n, -S): the directory, its
        message paragraphs (the -m ones, or for -F the one text
        message_text() reads, which git cleans up as one -m paragraph
        without an editor), its trailers, whether it signs off and whether
        the message comes from a file; from these committing.message_of()
        builds the message a reviewed commit records. None for any other
        command, one without a message, a second -F and a file
        message_text() refuses.
    """
    found = git_words(command, cwd)
    if not found or found[1][0] != "commit" or not index_only(found[1][1:]):
        return None
    read = message_words(found[1][1:])
    return None if read is None else message_parts(found[0], read)


def message_words(words: list[str]) -> tuple[list[str], list[str], list[str], bool] | None:
    """Args:
        words: the words of a git commit after its verb, as index_only()
            passes them.

    Returns:
        Its -m paragraphs, its -F files, its trailers and whether it signs
        off, every option word read by long_words() or short_words(), which
        take its argument from the words after it; the -S key id lands
        under "" and counts for nothing. None when one of them refuses its
        word.
    """
    read = {"message": [], "file": [], "trailer": [], "signoff": [], "": []}
    rest = iter(words)
    for word in rest:
        pairs = long_words(word, rest) if word.startswith("--") else short_words(word, rest)
        if pairs is None:
            return None
        for name, value in pairs:
            read[name].append(value)
    return read["message"], read["file"], read["trailer"], bool(read["signoff"])


def long_words(word: str, rest: Iterator[str]) -> list[tuple[str, str | bool]] | None:
    """Args:
        word: a long option word of git commit.
        rest: the words after it, the next of which is its argument when
            the word holds no =.

    Returns:
        [(name, argument)] for message, file and trailer, named in full or
        by a prefix long_option() expands, [("signoff", True)] for signoff
        and [] for QUIET_FLAGS; None for any other name and a missing
        argument.
    """
    name, equals, value = word[2:].partition("=")
    name = long_option(name)
    if name in ("message", "file", "trailer"):
        value = value if equals else next(rest, None)
        return None if value is None else [(name, value)]
    if name == "signoff":
        return [(name, True)]
    return [] if name in QUIET_FLAGS else None


def short_words(word: str, rest: Iterator[str]) -> list[tuple[str, str | bool]] | None:
    """Args:
        word: a short option cluster of git commit.
        rest: the words after it, the next of which is the argument of a
            -m or -F that ends the cluster.

    Returns:
        ("signoff", True) for each -s, nothing for -q and -n, and for the
        first of SHORT_VALUED, which takes the rest of the cluster as its
        argument, (its name, that argument); None for any other letter and
        a missing -m or -F argument.
    """
    found = []
    for at, flag in enumerate(word[1:]):
        if flag in SHORT_VALUED:
            value = word[at + 2 :] or (next(rest, None) if SHORT_VALUED[flag] else "")
            return None if value is None else [*found, (SHORT_VALUED[flag], value)]
        if flag == "s":
            found.append(("signoff", True))
        elif flag not in "qn":
            return None
    return found


def message_parts(place: Path, read: tuple[list[str], list[str], list[str], bool]) -> tuple[Path, list[str], list[str], bool, bool] | None:
    """Args:
        place: the directory git commit runs in.
        read: message_words() of its words.

    Returns:
        commit_parts() of them: the -m paragraphs as given, or the text
        message_text() reads of one -F file named without -m; None without
        a message, for -F beside -m, a second -F and a file message_text()
        refuses.
    """
    paragraphs, files, trailers, signoff = read
    if not files:
        return (place, paragraphs, trailers, signoff, False) if paragraphs else None
    text = None if paragraphs or len(files) > 1 else message_text(place, files[0])
    return None if text is None else (place, [text], trailers, signoff, True)


def message_text(place: Path, named: str) -> str | None:
    """Args:
        place: the directory git commit runs in, as git_words() gives it.
        named: the path the command's -F or --file names, which git reads
            against place.

    Returns:
        The file's text when named is neither "" nor "-" (standard input),
        its os.path.realpath() lies inside sandbox_paths.CLAUDE_TEMP or
        AGENTS_SHARED and under no path denied_roots() of toplevel() of
        place names, and the file opened there by opened_plain() is a
        regular file with a single link of at most COMMIT_MESSAGE_LIMIT
        bytes of strict UTF-8; None otherwise, without opening any file
        outside those roots.
    """
    if named in ("", "-") or not place.is_absolute():
        return None
    try:
        real = os.path.realpath(place / named)
        if not message_root(real, place):
            return None
        with os.fdopen(opened_plain(real), "rb") as file:
            found = os.fstat(file.fileno())
            data = file.read(COMMIT_MESSAGE_LIMIT + 1) if stat.S_ISREG(found.st_mode) and found.st_nlink == 1 else None
        return None if data is None or len(data) > COMMIT_MESSAGE_LIMIT else data.decode("utf-8")
    except (OSError, UnicodeDecodeError, DiffError):
        return None


def message_root(real: str, place: Path) -> bool:
    """Args:
        real: the os.path.realpath() of a -F file.
        place: the directory git commit runs in.

    Returns:
        Whether real lies inside sandbox_paths.CLAUDE_TEMP or AGENTS_SHARED
        and under no path denied_roots() of toplevel() of place names, which
        are read only for a file inside one of those roots.
    """
    return any(real.startswith(f"{root}/") for root in (sandbox_paths.CLAUDE_TEMP, AGENTS_SHARED)) and not sandbox_paths.denied(real, denied_roots(toplevel(place)))


def opened_plain(real: str) -> int:
    """Args:
        real: an absolute path os.path.realpath() returned.

    Returns:
        A read-only descriptor of the file at real, every folder on the way
        and the file itself opened without following a link; OSError when
        one of them is a link by then.
    """
    parts = Path(real).parts
    folder = os.open(parts[0], os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in parts[1:-1]:
            inner = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=folder)
            os.close(folder)
            folder = inner
        return os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY, dir_fd=folder)
    finally:
        os.close(folder)


def pinned_commit(cwd: Path) -> dict:
    """Returns:
        {binding, tree, parent, branch}: binding() of the staged index, the
        tree git write-tree writes of it, both read from one copy of the
        index file so the index itself is never written, the commit its
        branch names ("" for none yet) and that branch without refs/heads/;
        DiffError for a detached HEAD.
    """
    top = toplevel(cwd)
    ref = git(top, ["symbolic-ref", "-q", "HEAD"], None).decode("utf-8", "surrogateescape").strip()
    if not ref.startswith("refs/heads/"):
        raise DiffError("HEAD names no branch")
    parent = git(top, ["for-each-ref", "--format=%(objectname)", ref], None).decode("ascii").strip()
    index = Path(git(top, ["rev-parse", "--path-format=absolute", "--git-path", "index"], None).decode("utf-8", "surrogateescape").strip())
    with tempfile.TemporaryDirectory(prefix="kvb-pinned-index-") as scratch:
        copy = Path(scratch) / "index"
        try:
            copy.write_bytes(index.read_bytes())
        except OSError as error:
            raise DiffError(f"the index cannot be read: {error}") from error
        records = staged_of(indexed_git(top, LS_FILES, copy))
        tree = indexed_git(top, ["write-tree"], copy).decode("ascii").strip()
    return {"binding": hashlib.sha256(records).hexdigest(), "tree": tree, "parent": parent, "branch": ref.removeprefix("refs/heads/")}


def indexed_git(cwd: Path, args: list[str], index: Path) -> bytes:
    try:
        done = subprocess.run([*SAFE, *args], cwd=cwd, capture_output=True, timeout=GIT_TIMEOUT, check=False, env={**git_env(), "GIT_INDEX_FILE": str(index)})
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DiffError(f"git {args[0]} failed to start: {error}") from error
    if done.returncode != 0:
        raise DiffError(f"git {' '.join(args)} failed: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout


def commit_of(command: str, cwd: str) -> Path | None:
    """Returns:
        The directory git commit runs in, for a command that is one git
        commit of exactly the staged index, optionally behind variable
        assignments, env -C and git -C; None for any other command and for a
        commit that reads the working tree or that the preview would not
        match (-a, --all, --amend, a pathspec, -o, -i, -p, --no-all, an unknown or
        ambiguous long option, git -c, or a GIT_ variable outside
        shell_segments.KEPT_VARS), as shell_segments.git_words() and
        shell_segments.index_only() read it.
    """
    found = git_words(command, cwd)
    return found[0] if found and found[1][0] == "commit" and index_only(found[1][1:]) else None


def tree_of(command: str, cwd: str) -> tuple[Path, str, list[str]] | None:
    found = git_words(command, cwd)
    if not found or found[1][0] != "commit-tree":
        return None
    named = tree_words(found[1][1:])
    return None if named is None else (found[0], *named)


def commit_tree_of(command: str, cwd: str) -> tuple[Path, str, str] | None:
    found = tree_of(command, cwd)
    return None if found is None or not found[2] else (found[0], found[1], found[2][0])


def merge_of(command: str, cwd: str) -> tuple[Path, str] | None:
    """Returns:
        The directory and target of one git merge, behind what commit_of
        passes, of exactly one commit named by its full OBJECT_ID with no
        option outside MERGE_FLAGS, MERGE_ARGS and MERGE_VALUED; None for any
        other command.
    """
    found = git_words(command, cwd)
    if not found or found[1][0] != "merge":
        return None
    targets, rest = [], iter(found[1][1:])
    for word in rest:
        if word[:2] in MERGE_ARGS:
            if not word[2:] and next(rest, None) is None:
                return None
        elif word.startswith("-") and word not in MERGE_FLAGS and not word.startswith(MERGE_VALUED):
            return None
        elif not word.startswith("-"):
            targets.append(word)
    return (found[0], targets[0]) if len(targets) == 1 and OBJECT_ID.fullmatch(targets[0]) else None


def tree_words(words: list[str]) -> tuple[str, list[str]] | None:
    """Returns:
        The tree and the parents of git commit-tree with these words; None
        for an option outside TREE_ARGS, -S and SIGNING, a missing option
        argument, not exactly one tree, or a tree or parent that is no
        full OBJECT_ID.
    """
    trees, parents, rest = [], [], iter(words)
    for word in rest:
        if word[:2] in TREE_ARGS:
            value = word[2:] or next(rest, None)
            if value is None:
                return None
            if word[:2] == "-p":
                parents.append(value)
        elif word.startswith("-") and not (word.startswith(("-S", "--gpg-sign=")) or word in SIGNING):
            return None
        elif not word.startswith("-"):
            trees.append(word)
    if len(trees) != 1 or not all(OBJECT_ID.fullmatch(oid) for oid in [*trees, *parents]):
        return None
    return trees[0], parents
