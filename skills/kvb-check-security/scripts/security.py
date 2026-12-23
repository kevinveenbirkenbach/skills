#!/usr/bin/env python3
"""Scan the files a change touches with MEDUSA and fold the findings into one security percentage.

Args:
    --repo: git repository whose working tree holds the change.
    --base: git commit or tree the change starts from; the empty tree scans
        every tracked file, as for a first release. Without it a cloud session
        (CLAUDE_CODE_REMOTE=true) runs security_cloud.py instead; there no list
        of accepted findings exists and accept is refused.
    --json: print the figures as JSON instead of the line.
    --exclude: repeatable fnmatch glob; a changed repository path matching
        one is never copied or scanned.
    --timeout: whole seconds, 1 to CEILING, each medusa scanner may spend on
        one file, handed to medusa as KNOB in place of any the caller set;
        default TIMEOUT.
    --deadline: whole seconds, 1 to CEILING, the whole medusa run may take;
        past it its process group is killed and the run is incomplete;
        default DEADLINE. A STOPS signal the caller does not ignore kills
        that group too, then this process by the same signal.

    accept --repo <root> --rule <rule_id> [--rule ...] --path <repo path> --sha1 <40 hex> [--line <n>] --reason <one line>:
        record reviewed false positives of one line instead, a row per rule; --json
        of a scan prints rule, path, line and sha1 of every finding. --line binds
        the row to that line's neighbourhood and is required when the line's text
        occurs more than once in the file.

Scan:
    The regular files `git diff <ref>` names plus untracked ones, symlinks left
    out and every rename at its new path, copied to a temporary tree and scanned once with
    `medusa scan <tree> --format json -o <dir> --no-cache --workers <w>`, w
    host_workers() also for fewer files, pinned with every process it forks
    to shared_cpus() (confined()), HOME pointing into the temporary
    directory because medusa creates ~/.medusa on start and KNOB set to
    --timeout (a medusa that ignores KNOB keeps its own cap), read from
    `<dir>/medusa-scan-*.json`: a `findings` list whose entries carry
    `severity` (critical, high, medium, low or info), `rule_id`, `file` and `line`.
    medusa skips the SKIPPED suffixes (.mjs, .cjs, any case), so such a file is
    copied under its name with ALIAS (.js) appended, again while a path or
    folder of the change holds that name, or under the sha1 of its path with
    ALIAS when that file name would pass NAME_MAX bytes; its findings are
    fingerprinted from that copy and reported and accepted at its repository
    path. Rules, coverage and not covered judge the tree path medusa scans and
    name the repository path.
    Rules: medusa's own RULES, read without running medusa from the medusa
    package that the interpreter of medusa's shebang (an `env` program looked
    up on PATH) imports with medusa's environment: from core/parallel.py the
    extensions of FILE_SCANNERS, the exact names, the name prefixes and
    suffix, the top-level folders whose markdown it takes up and
    MAX_SCAN_FILE_SIZE; from scanners/base.py MAX_RULE_SCAN_LINES; from
    config.py the default exclude_paths and exclude_files. Without all of
    them no file can be proven covered and a diff with files gets no score.
    Path exclusions: medusa drops a path whose part equals or matches a path
    pattern, or that holds a path pattern anywhere inside (env drops
    utils/env/ and environ.py alike), so a copied file they drop moves to
    NEUTRAL/<sha1 of its repository path>/<its name>, or to
    NEUTRAL/<that sha1><its suffix> when its name alone holds a pattern, and
    is reported and accepted at its repository path.
    Not covered: a copied file of a type medusa never scans, one a file
    pattern drops, one no NEUTRAL path makes medusa take up, or one medusa
    has no scanner for here but IDLE ones, is named as such and left out of
    the score and its proof; a diff of such files only gets no score.
    Coverage, checked before medusa runs: no scanned file over medusa's
    MAX_SCAN_FILE_SIZE bytes (skipped) or MAX_RULE_SCAN_LINES lines, with CR,
    CRLF and LF as breaks as its scanners read text (regex scan cut). Such a
    file is never covered, on any run, so the scan stops there. After the run
    its report must prove it: its `scan_summary` counts every scanned file in
    `files_scanned` and, as medusa counts each file's LF bytes plus one and a
    skipped file as 0, their sum in `lines_scanned`. The run is complete only when medusa also exits 0 and its
    output names no FAULT (a scanner error or a timeout: a scanner over its
    per-file timeout, as on a long file or under a fully loaded CPU, adds
    nothing to the report;
    a directory left unread, both printed by medusa's main process) and no
    SKIP. A SKIP line is a second signal only: medusa runs with `python -E`,
    so its pool workers print it into a buffer that dies with them. A TIMED
    FAULT names RERUN, unless core/parallel.py assigns PER_SCANNER_TIMEOUT
    a plain number: medusa then ignores KNOB, and the problem names CAPPED
    with that number when the run lasted at least as long, else ERRED.

Cache:
    The findings of a complete scan, keyed by the sha256 of this script, the
    resolved medusa binary with its mtime and size, PATH, the files not covered,
    the scanners medusa has for each other file, every MEDUSA_* variable handed to medusa and the tree path, repository path, mode and
    content sha256 of every copied file, in the section scans of the review
    store (kvb-code-review/scripts/review_store.py, <council root>/
    review.sqlite3) for CACHE_SECONDS. A later scan with the same key reads
    them instead of running medusa; any edit of a scanned file, of medusa or
    of this script misses. A store that cannot be loaded or opened, or an
    entry of another shape, counts as a miss.

Accepted:
    One JSON row per reviewed false positive (id, rule, path, sha1 of the stripped
    source line, or of the whole file for a finding without a line, context: the
    sha1 of the stripped lines up to REACH above and below it when accept got
    --line, reason, repo, date), appended by accept to
    <council root>/security-accepted.jsonl of the kvb-org-organize watch.py, whose
    hook keeps the rows in its KEPT_ACCEPTED; a scan reads both. A finding with
    that rule, path, text and context is accepted and leaves the score; a row
    without context accepts it only while no other finding of the scan shares
    its rule, path and text, so one acceptance
    never hides an identical line elsewhere. A row on the old path of an exact
    rename covers the same finding on its new path and is listed as carried:
    a file `git diff -M <ref>` pairs as the new path of a rename that keeps
    its file name, its top folder and its exclude result, whose raw bytes
    hash, without any .gitattributes filter, to the old path's blob id, both
    regular files of the same mode. An edited move, a changed mode, name or
    top folder, and a file of the same content the diff does not pair as that
    rename need their own row. An edit of the line, its neighbourhood or the
    file brings it back. A row
    without rule, path and sha1 is a usage error.

Waived:
    A finding of a WAIVED rule whose line holds the rule's word only inside
    longer words (PLA in replace, ELS in else), never as a whole word, is
    dropped before scoring and caching; a line holding the whole word, or
    not the word at all (another pattern of the rule hit), still counts.

Output:
    `🛡️ security <n> % critical <c> (medusa: <k> findings, <a> accepted in <m> files: <severity> <path>:<line>, ...; not covered: <path>, ...; accepts carried: <old> -> <new>, ...)`,
    c the critical findings, the --critical of score.py,
    `, <a> accepted` only when a is above 0, m the files scanned, the first 5
    locations by severity and `+<rest> more`, the first 5 files not covered
    and the first 5 exact renames whose old path's row covers a finding, each
    with `+<rest> more`, only when there are any.
    n = 100 - 50 * critical - 25 * high - 10 * medium - 2 * low, at least 0. Matched
    values are never printed. --json adds the counts per severity, every location
    with its rule and sha1, the accepted ones, every file not covered and each
    such rename as `<old> -> <new>` in carried_accepts.

Exit codes:
    0 security 100, 1 a critical finding, 2 usage error, 3 under 100 without a
    critical finding, 4 medusa missing, its report or RULES unreadable, its
    run incomplete (RERUN, CAPPED, ERRED or past --deadline), a scanned file it never
    covers or a diff of files not covered only: review the diff by hand.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import ctypes
import datetime
import fcntl
import functools
import hashlib
import importlib.util
import json
import os
import re
import shutil
import signal
import site
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Collection, Iterable
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
from types import ModuleType
from typing import NamedTuple

WEIGHTS = {"critical": 50, "high": 25, "medium": 10, "low": 2, "info": 0}
SAFE = 100
SHOWN = 5
REACH = 2
CORE_SHARE = 0.85
SCAN_NICE = 10
BAND_WAIT = 600
CPUINFO = Path("/proc/cpuinfo")
KEPT = ("LANG", "LC_ALL", "TMPDIR")
KNOB = "MEDUSA_SCANNER_TIMEOUT"
TIMEOUT = 900
DEADLINE = 3600
CEILING = 86400
SKIPPED = (".mjs", ".cjs")
ALIAS = ".js"
NAME_MAX = 255
NEUTRAL = "kvb-scan"
SCANS = "scans"
STORE = Path(__file__).resolve().parents[2] / "kvb-code-review" / "scripts" / "review_store.py"
CACHE_SECONDS = 24 * 3600
NOTHING = type(None)
SHAPE = {
    "severity": (str,), "rule": (str, NOTHING), "path": (str,), "line": (int, NOTHING),
    "sha1": (str, NOTHING), "context": (str, NOTHING),
}
WAIVED = {"MEDUSA-MM-SCAN-058": "PLA", "MEDUSA-WM-SCAN-354": "ELS"}
SHA1 = re.compile(r"[0-9a-f]{40}")
TIMED = re.compile(r"scanner error\(s\)/timeout\(s\) during scan")
FAULT = re.compile(rf"{TIMED.pattern}|could not be read and were skipped")
RERUN = "rerun once the host is idle"
CAPPED = (
    "a scanner crashed or hit medusa's fixed {cap} s cap (medusa counts both together): rerun when idle; "
    f"if it repeats, give medusa the {KNOB} knob"
)
ERRED = "scanner error (no scanner reached the {cap} s cap): rerun when idle"
STOPS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
PR_SET_PDEATHSIG = 1
SKIP = re.compile(r"Skipped .+ exceeds .+ limit")
RULES = {
    "core/parallel.py": {
        "FILE_SCANNERS": dict, "special_exact_names": set, "special_prefixes": tuple, "env_suffix": str,
        "ai_context_dir_names": set, "MAX_SCAN_FILE_SIZE": int,
    },
    "scanners/base.py": {"MAX_RULE_SCAN_LINES": int},
    "config.py": {"exclude_paths": list, "exclude_files": list},
}
WILD = re.compile(r"[*?\[]")
LOCATE = (
    "import importlib.util\n"
    "spec = importlib.util.find_spec('medusa')\n"
    "print(*(spec.submodule_search_locations or []) if spec else [], sep='\\n')\n"
)
READERS = (
    "import json, sys\n"
    "from pathlib import Path\n"
    "try:\n"
    "    from medusa.scanners import registry\n"
    "except ImportError:\n"
    "    sys.exit(print('null'))\n"
    "found = {}\n"
    "for name in json.load(sys.stdin):\n"
    "    path = Path(sys.argv[1], name)\n"
    "    with path.open(encoding='utf-8', errors='replace') as text:\n"
    "        head = text.read(8192)\n"
    "    found[name] = [scanner.name for scanner in registry.get_scanners_for_file(path, content_head=head)]\n"
    "print(json.dumps(found))\n"
)
IDLE = {"SemgrepScanner"}
WATCH = Path(__file__).resolve().parents[2] / "kvb-org-organize" / "scripts" / "watch.py"
CLOUD = Path(__file__).resolve().with_name("security_cloud.py")
HAND = (
    "review trust boundaries, secrets and injection in the diff by hand, "
    "then pass --security '~<n>' to kvb-check-score"
)


class Unreadable(Exception):
    pass


class Incomplete(Exception):
    pass


class Uncovered(Exception):
    pass


class Stopped(BaseException):
    pass


class Rules(NamedTuple):
    extensions: frozenset
    names: frozenset
    prefixes: tuple
    suffix: str
    folders: frozenset
    file_limit: int
    line_limit: int
    paths: tuple
    files: tuple


def physical_cores(cpuinfo: str) -> int:
    """Returns:
        The distinct physical id and core id pairs cpuinfo lists, else the
        logical CPU count.
    """
    pairs, socket = set(), ""
    for line in cpuinfo.splitlines():
        key, _, value = line.partition(":")
        if key.strip() == "physical id":
            socket = value.strip()
        elif key.strip() == "core id":
            pairs.add((socket, value.strip()))
    return len(pairs) or os.cpu_count() or 1


def scan_workers(cores: int) -> int:
    """Returns:
        CORE_SHARE of the cores rounded down, at least one core left free and
        at least one worker.
    """
    return max(1, min(int(cores * CORE_SHARE), cores - 1))


def host_workers() -> int:
    try:
        cpuinfo = CPUINFO.read_text(encoding="utf-8", errors="replace")
    except OSError:
        cpuinfo = ""
    return scan_workers(physical_cores(cpuinfo))


def fail(message: str) -> None:
    print(f"security: {message}", file=sys.stderr)
    sys.exit(2)


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=repo, capture_output=True, check=False)
    if result.returncode != 0:
        fail(result.stderr.decode(errors="replace").strip() or f"git {args[0]} failed in {repo}")
    return result.stdout.decode(errors="replace")


def changed(root: Path, base: str, exclude: list[str]) -> list[str]:
    """Args:
        exclude: fnmatch globs; a repository path matching one is left out.
    """
    # Trip-wire: with rename detection a moved file lists only its new path.
    listed = git(root, "diff", "--no-renames", "-z", "--name-only", base, "--")
    listed += git(root, "ls-files", "-z", "--others", "--exclude-standard")
    return sorted({p for p in listed.split("\0") if p and not any(fnmatchcase(p, glob) for glob in exclude)})


def alike(old: str, new: str, exclude: list[str]) -> bool:
    """Returns:
        whether an accept may follow a rename: the same file name, the same
        top folder and the same result under exclude.
    """
    before, after = PurePosixPath(old), PurePosixPath(new)
    excluded = [any(fnmatchcase(path, glob) for glob in exclude) for path in (old, new)]
    return before.name == after.name and before.parts[0] == after.parts[0] and excluded[0] == excluded[1]


def raw_blob(path: Path) -> str:
    """Returns:
        the SHA-1 blob id of the file's bytes as they lie on disk, without the
        clean, ident or eol filters `git hash-object` would apply.
    """
    data = path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def renamed(root: Path, base: str, exclude: list[str]) -> dict[str, str]:
    """Args:
        exclude: fnmatch globs as changed() takes them.

    Returns:
        the new path of every exact rename `git diff -M <base>` detects that
        alike() admits, mapped to its old path: old and new a regular file of
        the same mode and the new file's raw_blob() the old file's blob id.
    """
    fields = iter(git(root, "diff", "-z", "--raw", "--no-abbrev", "-M", base, "--").split("\0"))
    moved = {}
    for head in fields:
        if not head.startswith(":"):
            continue
        old_mode, new_mode, old_blob, _, status = head[1:].split()
        paths = (next(fields), next(fields)) if status[0] in "RC" else (next(fields),)
        if status[0] == "R" and alike(paths[0], paths[1], exclude) and unchanged(root / paths[1], (old_mode, new_mode), old_blob):
            moved[paths[1]] = paths[0]
    return moved


def unchanged(target: Path, modes: tuple[str, str], old_blob: str) -> bool:
    """Returns:
        whether target is a regular file of the old regular file's mode whose
        raw_blob() is old_blob.
    """
    regular = modes[0] == modes[1] and modes[0].startswith("100")
    return regular and target.is_file() and not target.is_symlink() and raw_blob(target) == old_blob


def alias(name: str, taken: set[str]) -> str:
    """Returns:
        the tree path of name, whose suffix medusa skips: its file name with
        ALIAS appended, again while taken holds that path, or the sha1 of name
        treated the same way when that file name would pass NAME_MAX bytes.
    """
    folder = Path(name).parent
    for stem in (Path(name).name, digest(name)):
        scratch = stem + ALIAS
        while (folder / scratch).as_posix() in taken:
            scratch += ALIAS
        if len(os.fsencode(scratch)) <= NAME_MAX:
            break
    return (folder / scratch).as_posix()


def copy(root: Path, paths: list[str], tree: Path) -> dict[str, str]:
    """Returns:
        the tree path of every copied file mapped to its repository path.
    """
    names = {}
    top = root.resolve()
    taken = set(paths) | {parent.as_posix() for name in paths for parent in Path(name).parents}
    for name in paths:
        source = root / name
        # Trip-wire: a symlink's target may lie outside the repository, also through a linked parent folder; even a copied link lets the scan read it.
        if source.is_symlink() or not source.resolve().is_relative_to(top) or not source.is_file():
            continue
        scratch = name
        if Path(name).suffix.lower() in SKIPPED:
            scratch = alias(name, taken)
            taken.add(scratch)
        target = tree / scratch
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        names[scratch] = name
    return names


def located(name: str, tree: Path) -> str:
    path = Path(name)
    if not path.is_absolute():
        path = tree / path if (tree / path).exists() else tree.parent / path
    try:
        return path.resolve().relative_to(tree.resolve()).as_posix()
    except ValueError:
        return name


def digest(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()


def fingerprint(tree: Path, path: str, line: int | None) -> tuple[str | None, str | None]:
    """Returns:
        (sha1 of the stripped line or of the whole file without a line, sha1 of
        the stripped lines up to REACH around the line or None), (None, None) for
        an unreadable file or a line outside it.
    """
    try:
        text = (tree / path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None, None
    if line is None:
        return digest(text), None
    rows = text.splitlines()
    if not 1 <= line <= len(rows):
        return None, None
    around = rows[max(0, line - 1 - REACH):line + REACH]
    return digest(rows[line - 1].strip()), digest("\n".join(row.strip() for row in around))


def waived(rule: str | None, text: str | None) -> bool:
    """Returns:
        whether a finding of rule on a line of this text is a WAIVED false hit:
        the rule's word occurs in it, matched without case as medusa matches
        it, but never as a whole word.
    """
    word = WAIVED.get(rule)
    if word is None or text is None:
        return False
    bare = re.search(re.escape(word), text, re.IGNORECASE)
    return bool(bare) and not re.search(rf"\b{re.escape(word)}\b", text, re.IGNORECASE)


def source_line(tree: Path, path: str, line: int | None) -> str | None:
    try:
        rows = (tree / path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    return rows[line - 1] if line is not None and 1 <= line <= len(rows) else None


def in_cloud() -> bool:
    return os.environ.get("CLAUDE_CODE_REMOTE") == "true"


def imported(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def watch():
    if in_cloud():
        return imported("kvb_security_cloud", CLOUD).NO_LAPTOP
    if not WATCH.is_file():
        fail(f"{WATCH} is missing; its council paths hold the accepted findings")
    return imported("kvb_security_watch", WATCH)


def accepted(listings: tuple[Path, ...]) -> set[tuple[str, str, str, str | None]]:
    entries = set()
    for listing in listings:
        if not listing.is_file():
            continue
        for number, line in enumerate(listing.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                entries.add((row["rule"], row["path"], row["sha1"], row.get("context")))
            except (ValueError, KeyError, TypeError, AttributeError):
                fail(f"{listing}:{number}: want a JSON row with rule, path and sha1")
    return entries


def covered(
    finding: dict, reviewed: set[tuple[str, str, str, str | None]], shared: Counter, moved: dict[str, str],
) -> bool:
    """Args:
        moved: renamed() new path to old path; a row on the old path covers the new one.
    """
    key = (finding["rule"], finding["path"], finding["sha1"])
    paths = {key[1], moved[key[1]]} if key[1] in moved else {key[1]}
    return any(
        (key[0], path, key[2], finding["context"]) in reviewed or (shared[key] == 1 and (key[0], path, key[2], None) in reviewed)
        for path in paths
    )


def carries(passed: list[dict], reviewed: set[tuple[str, str, str, str | None]], shared: Counter, moved: dict[str, str]) -> list[str]:
    """Returns:
        each rename of moved, as `<old> -> <new>`, whose old path's row alone
        covers a finding of passed.
    """
    return sorted({f"{moved[f['path']]} -> {f['path']}" for f in passed if not covered(f, reviewed, shared, {})})


def accept(argv: list[str]) -> int:
    if in_cloud():
        fail("accepting is the owner's decision; list what you judged with `security.py false-alarm`, see cloud.md")
    parser = argparse.ArgumentParser(prog="security.py accept", description="Record a reviewed false positive.")
    for flag in ("--repo", "--path", "--sha1", "--reason"):
        parser.add_argument(flag, required=True)
    parser.add_argument("--rule", action="append", required=True)
    parser.add_argument("--line", type=int)
    args = parser.parse_args(argv)
    if not SHA1.fullmatch(args.sha1):
        parser.error("--sha1 must be 40 lowercase hex digits")
    if not args.reason.strip() or "\n" in args.reason:
        parser.error("--reason must be one non-empty line")
    root = git(Path(args.repo), "rev-parse", "--show-toplevel").strip()
    context = None
    if args.line is not None:
        sha1, context = fingerprint(Path(root), args.path, args.line)
        if sha1 != args.sha1:
            parser.error(f"--sha1 is not the sha1 of line {args.line} of {args.path}")
    else:
        try:
            rows = (Path(root) / args.path).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            rows = []
        twins = sum(digest(row.strip()) == args.sha1 for row in rows)
        if twins > 1:
            parser.error(f"the line occurs {twins} times in {args.path}; name the reviewed one with --line")
    date = datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")
    rows = [
        {
            "id": digest("\t".join([rule, args.path, args.sha1, *([context] if context else [])])), "rule": rule,
            "path": args.path, "sha1": args.sha1, **({"context": context} if context else {}),
            "reason": args.reason, "repo": root, "date": date,
        }
        for rule in args.rule
    ]
    target = watch().ACCEPTED
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as listing:
        fcntl.flock(listing, fcntl.LOCK_EX)
        listing.write("".join(json.dumps(row) + "\n" for row in rows))
    print(f"accepted {', '.join(args.rule)} {args.path} ({args.sha1[:12]}) in {target}")
    return 0


def findings(reports: Path, tree: Path, names: dict[str, str]) -> tuple[list[dict], dict]:
    """Returns:
        the findings of medusa's report at their repository paths and its `scan_summary`.
    """
    files = sorted(reports.glob("medusa-scan-*.json")) if reports.is_dir() else []
    if not files:
        raise Unreadable(f"no medusa-scan-*.json in {reports}")
    try:
        report = json.loads(files[-1].read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise Unreadable(f"{files[-1].name}: {error}") from None
    entries = report.get("findings") if isinstance(report, dict) else None
    if not isinstance(entries, list):
        raise Unreadable(f"{files[-1].name} holds no findings list")
    summary = report.get("scan_summary")
    if not isinstance(summary, dict) or any(type(summary.get(k)) is not int for k in ("files_scanned", "lines_scanned")):
        raise Unreadable(f"{files[-1].name} holds no files_scanned and lines_scanned counts")
    found = []
    for entry in entries:
        severity = str(entry.get("severity", "")).lower() if isinstance(entry, dict) else ""
        if severity not in WEIGHTS:
            raise Unreadable(f"{files[-1].name}: a finding without a known severity")
        line = entry.get("line") if isinstance(entry.get("line"), int) else None
        scratch = located(str(entry.get("file") or "?"), tree)
        rule = entry.get("rule_id") if isinstance(entry.get("rule_id"), str) else None
        if rule in WAIVED and waived(rule, source_line(tree, scratch, line)):
            continue
        sha1, context = fingerprint(tree, scratch, line)
        found.append({
            "severity": severity,
            "rule": rule,
            "path": names.get(scratch, scratch),
            "line": line,
            "sha1": sha1,
            "context": context,
        })
    rank = list(WEIGHTS)
    return sorted(found, key=lambda f: (rank.index(f["severity"]), f["path"], f["line"] or 0)), summary


def interpreter(medusa: str) -> list[str] | None:
    """Returns:
        the interpreter command of the medusa script's shebang, its `env`
        program looked up on PATH, else None.
    """
    try:
        head = Path(medusa).resolve().read_bytes().split(b"\n", 1)[0].decode()
    except (OSError, UnicodeDecodeError):
        return None
    words = head[2:].split() if head.startswith("#!") else []
    if words and Path(words[0]).name == "env":
        named = [word for word in words[1:] if not word.startswith("-") and "=" not in word]
        program = shutil.which(named[0]) if named else None
        words = [program, *words[words.index(named[0]) + 1:]] if program else []
    return words or None


def surroundings(home: Path) -> dict[str, str]:
    """Returns:
        the environment medusa runs with: KEPT and what holds MEDUSA_ in its
        name of this one, home as HOME, no program on PATH and the Python
        packages of the user, among which medusa may lie. It still finds
        linters in its own Python environment.
    """
    kept = {name: value for name, value in os.environ.items() if name in KEPT or "MEDUSA_" in name}
    return {**kept, "HOME": str(home), "PATH": os.devnull, "PYTHONUSERBASE": site.getuserbase()}


def package(medusa: str, work: Path, env: dict[str, str]) -> Path | None:
    """Returns:
        the folder of the medusa package that medusa's own interpreter imports
        with medusa's environment, else None.
    """
    command = interpreter(medusa)
    if command is None:
        return None
    try:
        result = subprocess.run(
            [*command, "-c", LOCATE], cwd=work, stdin=subprocess.DEVNULL, capture_output=True, check=False,
            env=env, timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    folders = result.stdout.decode(errors="replace").splitlines() if result.returncode == 0 else []
    return Path(folders[0]) if folders and folders[0] else None


def readers(medusa: str, tree: Path, names: list[str], env: dict[str, str], deadline: int) -> dict[str, list[str]] | None:
    """Args:
        tree: lies in a folder without a Python file, for medusa's interpreter
            imports from that folder.
        names: tree paths; medusa counts each as scanned, with a scanner or not.

    Returns:
        the scanners medusa has here by tree path, None for a medusa without a
        list of its scanners; raises Unreadable when it does not answer.
    """
    try:
        result = subprocess.run(
            [*interpreter(medusa), "-c", READERS, str(tree)], cwd=tree.parent, input=json.dumps(names), capture_output=True,
            text=True, check=True, env=env, timeout=deadline,
        )
        return json.loads(result.stdout.splitlines()[-1])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError) as error:
        raise Unreadable(f"medusa does not name the scanners of a file: {type(error).__name__}") from None


def unread(names: dict[str, str], taken_up: Collection[str], read: dict[str, list[str]] | None) -> list[str]:
    """Args:
        names: tree path to repository path.
        taken_up: the repository paths medusa takes up.
        read: what readers() returns for names.

    Returns:
        the repository paths medusa does not take up or has no scanner for but
        IDLE ones, which find nothing without the programs of PATH.
    """
    if read is None:
        print("security: this medusa does not name its scanners, so a file without one counts as covered", file=sys.stderr)
    return sorted(name for scratch, name in names.items() if name not in taken_up or read is not None and IDLE.issuperset(read[scratch]))


def literal(node: ast.expr | None) -> object:
    """Returns:
        the value of a literal, of an integer product, sum or difference, or of
        a field's default_factory lambda; raises ValueError for anything else.
    """
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Mult, ast.Add, ast.Sub)):
        left, right = literal(node.left), literal(node.right)
        if type(left) is not int or type(right) is not int:
            raise ValueError("not an integer")
        return left * right if isinstance(node.op, ast.Mult) else left + right if isinstance(node.op, ast.Add) else left - right
    factory = [k.value for k in node.keywords if k.arg == "default_factory"] if isinstance(node, ast.Call) else []
    if factory and isinstance(factory[0], ast.Lambda):
        return literal(factory[0].body)
    if node is None:
        raise ValueError("assigned more than once or not at all")
    return ast.literal_eval(node)


def assigned(path: Path, names: dict[str, type]) -> dict[str, object]:
    """Returns:
        the value of each name assigned exactly once in the module at path,
        checked against its type; raises ValueError for any other.
    """
    found = {}
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        target = node.targets[0] if isinstance(node, ast.Assign) and len(node.targets) == 1 else None
        target = node.target if isinstance(node, ast.AnnAssign) and node.value else target
        if isinstance(target, ast.Name) and target.id in names:
            found[target.id] = None if target.id in found else node.value
    values = {name: literal(found.get(name)) for name in names}
    if any(type(values[name]) is not kind or kind in (str, int) and not values[name] for name, kind in names.items()):
        raise ValueError("a rule of an unexpected shape")
    return values


def rules(folder: Path | None) -> Rules | None:
    """Returns:
        medusa's RULES from its package folder, else None when one is missing.
    """
    try:
        values = {name: value for file, names in RULES.items() for name, value in assigned(folder / file, names).items()}
    except (OSError, SyntaxError, ValueError, TypeError):
        return None
    strings = (*values["FILE_SCANNERS"], *values["special_exact_names"], *values["special_prefixes"],
               *values["ai_context_dir_names"], *values["exclude_paths"], *values["exclude_files"])
    if not all(isinstance(item, str) and item for item in strings):
        return None
    return Rules(
        frozenset(values["FILE_SCANNERS"]), frozenset(values["special_exact_names"]), values["special_prefixes"],
        values["env_suffix"], frozenset(values["ai_context_dir_names"]), values["MAX_SCAN_FILE_SIZE"],
        values["MAX_RULE_SCAN_LINES"], tuple(path.rstrip("/") for path in values["exclude_paths"]),
        tuple(values["exclude_files"]),
    )


def capped(folder: Path) -> int | None:
    """Returns:
        the plain number medusa's core/parallel.py assigns PER_SCANNER_TIMEOUT, its
        fixed cap that ignores KNOB, else None.
    """
    try:
        return assigned(folder / "core" / "parallel.py", {"PER_SCANNER_TIMEOUT": int})["PER_SCANNER_TIMEOUT"]
    except (OSError, SyntaxError, ValueError, TypeError):
        return None


def advice(short: str, cap: int | None, lasted: float) -> str:
    """Returns:
        what to do about the FAULT or shortfall short of a run that lasted these
        seconds under medusa's fixed cap: CAPPED, ERRED or RERUN.
    """
    if cap is None or not TIMED.search(short):
        return RERUN
    return (CAPPED if lasted >= cap else ERRED).format(cap=cap)


def halt(group: list[int], handled: Iterable[int]) -> None:
    """Args:
        group: process group ids to kill with SIGKILL.
        handled: signals set to SIG_IGN before the kill.
    """
    for number in handled:
        signal.signal(number, signal.SIG_IGN)
    for pid in group:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(pid, signal.SIGKILL)


def deathsig() -> functools.partial | None:
    """Returns:
        the preexec_fn that kills medusa when this process dies, None for a libc without prctl.
    """
    prctl = getattr(ctypes.CDLL(None), "prctl", None)
    return functools.partial(prctl, PR_SET_PDEATHSIG, int(signal.SIGKILL)) if prctl else None


def shared_cpus() -> set[int]:
    """Returns:
        The CPUs medusa and every process it forks may use: scan_workers() of
        this process's CPUs, the lowest ones, so the scan's scanners, which fork
        their own pools, stay inside the queue's 85 % share (17 of 20 threads).
    """
    allowed = sorted(os.sched_getaffinity(0))
    return set(allowed[:scan_workers(len(allowed))])


def confined() -> Callable[[], None]:
    """Returns:
        the preexec_fn that pins medusa to shared_cpus(), inherited by every
        child, and kills it when this process dies (deathsig()).
    """
    cpus, killed = shared_cpus(), deathsig()

    def start() -> None:
        os.sched_setaffinity(0, cpus)
        os.nice(SCAN_NICE)
        if killed:
            killed()

    return start


def await_band() -> None:
    if len(os.sched_getaffinity(0)) < (os.cpu_count() or 1):
        return
    loaded = watch()
    cfg = loaded.load_config()
    if not cfg:
        return
    deadline = time.monotonic() + BAND_WAIT
    told = False
    while time.monotonic() < deadline and loaded.load(cfg)[0] >= cfg["load_limits"]["cpu_percent"]:
        if not told:
            print(f"security: host CPU at or above {cfg['load_limits']['cpu_percent']} %, medusa waits up to {BAND_WAIT} s", file=sys.stderr)
            told = True


def medusa_run(command: list[str], work: Path, env: dict[str, str], deadline: int) -> tuple[int, str, float]:
    """Returns:
        medusa's exit code, stdout and seconds. medusa runs in its own process
        group, dies with this process (deathsig) and its group is killed past
        deadline seconds (Incomplete), on a STOPS signal the caller does not
        ignore (Stopped) or on any other exception.
    """
    group: list[int] = []
    previous = {number: signal.getsignal(number) for number in STOPS}
    previous = {number: handler for number, handler in previous.items() if handler not in (signal.SIG_IGN, None)}

    def stop(number: int, frame: object) -> None:
        halt(group, previous)
        raise Stopped(number)

    for number in previous:
        signal.signal(number, stop)
    start = time.monotonic()
    try:
        with subprocess.Popen(
            command, cwd=work, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env,
            start_new_session=True, preexec_fn=confined(),  # noqa: PLW1509
        ) as process:
            group.append(process.pid)
            try:
                out, _ = process.communicate(timeout=deadline)
            except BaseException:
                halt(group, previous)
                raise
    except subprocess.TimeoutExpired:
        raise Incomplete(
            f"medusa ran past its {deadline} s --deadline: rerun it in the background with --deadline raised, up to {CEILING}"
        ) from None
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)
    return process.returncode, out.decode(errors="replace"), time.monotonic() - start


def typed(path: PurePosixPath, found: Rules) -> bool:
    extension = os.path.splitext(path.name)[1].lower()
    return (
        extension in found.extensions or path.name in found.names or path.name.startswith(found.prefixes)
        or path.name.endswith(found.suffix)
        or (len(path.parts) == 2 and path.parts[0] in found.folders and extension == ".md")
    )


def path_dropped(name: str, found: Rules) -> bool:
    """Returns:
        whether a path exclusion of medusa drops this tree path: a part equal to
        or matching a path pattern, or a path pattern anywhere inside it, as
        medusa's find_scannable_files matches them.
    """
    return any(
        part == pattern or WILD.search(pattern) and fnmatchcase(part, pattern)
        for part in PurePosixPath(name).parts for pattern in found.paths
    ) or any(pattern in name or WILD.search(pattern) and fnmatchcase(name, f"*{pattern}*") for pattern in found.paths)


def file_dropped(path: PurePosixPath, found: Rules) -> bool:
    return any(fnmatchcase(path.name, pattern) for pattern in found.files)


def taken(name: str, found: Rules) -> bool:
    """Returns:
        whether medusa's find_scannable_files takes up a file of this tree path:
        a type it scans, and no exclusion that drops it.
    """
    path = PurePosixPath(name)
    return typed(path, found) and not path_dropped(name, found) and not file_dropped(path, found)


def relocated(names: dict[str, str], tree: Path, found: Rules) -> dict[str, str]:
    """Args:
        names: copy() of the change, tree path to repository path.
        tree: the temporary tree medusa scans.
        found: medusa's rules.

    Returns:
        names after each file a path exclusion drops moved in tree to
        NEUTRAL/<sha1 of its repository path>/<its name>, or to
        NEUTRAL/<that sha1><its suffix> where medusa takes up only that; a file
        neither path makes taken, as one a file pattern drops, stays put.
    """
    moved = {}
    for scratch, name in names.items():
        target, path = scratch, PurePosixPath(scratch)
        if path_dropped(scratch, found) and not file_dropped(path, found):
            key = digest(name)
            candidates = (f"{NEUTRAL}/{key}/{path.name}", f"{NEUTRAL}/{key}{path.suffix}")
            target = next((candidate for candidate in candidates if taken(candidate, found)), scratch)
        if target != scratch:
            (tree / target).parent.mkdir(parents=True, exist_ok=True)
            (tree / scratch).rename(tree / target)
        moved[target] = name
    return moved


def sized(tree: Path) -> dict[str, tuple[int, int, int]]:
    """Returns:
        of every file in the tree by its tree path: its bytes, its LF bytes
        plus one as medusa's `lines_scanned` counts them, and its lines with
        CR, CRLF and LF as breaks, as medusa's scanners read them in text mode.
    """
    sizes = {}
    for path in sorted(p for p in tree.rglob("*") if p.is_file()):
        data = path.read_bytes()
        breaks = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n").count(b"\n")
        sizes[path.relative_to(tree).as_posix()] = (len(data), data.count(b"\n") + 1, breaks + 1)
    return sizes


def oversized(sizes: dict[str, tuple[int, int, int]], found: Rules) -> str | None:
    """Returns:
        the first file over medusa's file or line limit with the limit it breaks, else None.
    """
    for name, (size, _, lines) in sizes.items():
        if size > found.file_limit:
            return f"{name} has {size} bytes, over medusa's {found.file_limit} byte file limit"
        if lines > found.line_limit:
            return f"{name} has {lines} lines, over medusa's {found.line_limit} line regex limit"
    return None


def uncovered(said: list[str], summary: dict, sizes: dict[str, tuple[int, int, int]]) -> str | None:
    """Returns:
        why medusa never covers the scanned files: its SKIP line, or the count
        it took up when it is not every scanned one, else None.
    """
    for line in said:
        if SKIP.search(line):
            return line
    if summary["files_scanned"] != len(sizes):
        return f"medusa took up {summary['files_scanned']} of {plural(len(sizes), 'file')} its rules take up"
    return None


def cut(code: int, said: list[str], summary: dict, sizes: dict[str, tuple[int, int, int]]) -> str | None:
    """Returns:
        why this run fell short: a non-zero exit, its FAULT line or fewer
        `lines_scanned` than the scanned files hold, else None.
    """
    if code:
        return f"medusa exit {code}"
    for line in said:
        if FAULT.search(line):
            return line
    expected = sum(counted for _, counted, _ in sizes.values())
    if summary["lines_scanned"] != expected:
        return f"medusa counted {summary['lines_scanned']} of {expected} lines"
    return None


def keyed(medusa: str, tree: Path, names: dict[str, str], coverage: list, env: dict[str, str]) -> str:
    binary = Path(medusa).resolve()
    info = binary.stat()
    key = hashlib.sha256(Path(__file__).read_bytes())
    key.update(f"\0{binary}\0{info.st_mtime_ns}\0{info.st_size}\0{os.environ.get('PATH', '')}\0".encode())
    key.update(json.dumps(coverage, sort_keys=True).encode() + b"\0")
    key.update("".join(f"{k}={v}\0" for k, v in sorted(env.items()) if k.startswith("MEDUSA_")).encode())
    for scratch, name in sorted(names.items()):
        path = tree / scratch
        key.update(f"{scratch}\0{name}\0{path.stat().st_mode & 0o777:o}\0".encode())
        key.update(hashlib.sha256(path.read_bytes()).digest())
    return key.hexdigest()


def shelf() -> ModuleType | None:
    """Returns:
        The review store module, None when it is missing or does not load.
    """
    try:
        spec = importlib.util.spec_from_file_location("kvb_security_store", STORE)
        loaded = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(loaded)
    except (OSError, ImportError, AttributeError, SyntaxError):
        return None
    return loaded


def recalled(store: ModuleType, key: str) -> list[dict] | None:
    try:
        with store.opened() as connection:
            record = store.fetched(connection, SCANS, [key]).get(key)
    except (OSError, ValueError, sqlite3.Error):
        return None
    if record is None or time.time() - record["at"] > CACHE_SECONDS:
        return None
    found = record["value"]
    if not isinstance(found, list) or not all(
        isinstance(f, dict) and f.keys() == SHAPE.keys() and all(isinstance(f[k], t) for k, t in SHAPE.items())
        and f["severity"] in WEIGHTS
        for f in found
    ):
        return None
    return found


def remember(store: ModuleType, key: str, found: list[dict]) -> None:
    try:
        with store.opened() as connection:
            store.dropped(connection, SCANS, time.time() - CACHE_SECONDS)
            store.written(connection, SCANS, [(key, found, None)])
    except (OSError, ValueError, sqlite3.Error):
        return


def scan(
    medusa: str, root: Path, paths: list[str], cache: ModuleType | None, timeout: int, deadline: int,
) -> tuple[int, list[dict], list[str]]:
    """Args:
        paths: the repository paths changed() lists.

    Returns:
        the count of scanned files, their findings and the repository paths
        of the copied files no scanner reads.
    """
    with tempfile.TemporaryDirectory(prefix="kvb-security-") as scratch:
        work = Path(scratch)
        tree, reports, home = work / "tree", work / "reports", work / "home"
        tree.mkdir()
        home.mkdir()
        names = copy(root, paths, tree)
        if not names:
            return 0, [], []
        env = {**surroundings(home), KNOB: str(timeout)}
        folder = package(medusa, work, env)
        known = rules(folder)
        if known is None:
            raise Uncovered("medusa's own types, exclusions and limits are unreadable from its source")
        names = relocated(names, tree, known)
        sizes = {names[scratch]: size for scratch, size in sized(tree).items() if taken(scratch, known)}
        read = readers(medusa, tree, list(names), env, deadline)
        missed = unread(names, sizes.keys(), read)
        scanned = len(names) - len(missed)
        if not scanned:
            raise Uncovered(f"medusa scans none of its files, not covered: {shown(missed)}")
        over = oversized(sizes, known)
        if over:
            raise Uncovered(over)
        key = keyed(medusa, tree, names, [missed, read], env)
        hit = recalled(cache, key) if cache else None
        if hit is not None:
            return scanned, hit, missed
        await_band()
        code, out, lasted = medusa_run(
            [*interpreter(medusa), medusa, "scan", str(tree), "--format", "json", "-o", str(reports), "--no-cache",
             "--workers", str(host_workers())],
            work, env, deadline,
        )
        try:
            found, summary = findings(reports, tree, names)
        except Unreadable as error:
            raise Unreadable(f"{error} (medusa exit {code})") from None
        said = [line.replace(f"{tree}/", "").strip(" \t!⚠️") for line in out.splitlines()]
        never = uncovered(said, summary, sizes)
        if never:
            raise Uncovered(never)
        short = cut(code, said, summary, sizes)
        if short:
            raise Incomplete(f"{advice(short, capped(folder), lasted)}: {short}")
        if cache:
            remember(cache, key, found)
        return scanned, found, missed


def plural(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def shown(items: list[str]) -> str:
    return ", ".join(items[:SHOWN]) + (f", +{len(items) - SHOWN} more" if len(items) > SHOWN else "")


def seconds(text: str) -> int:
    if not text.isdecimal() or not 1 <= int(text) <= CEILING:
        raise argparse.ArgumentTypeError(f"want whole seconds from 1 to {CEILING}, got {text!r}")
    return int(text)


def main() -> int:
    if in_cloud() and (sys.argv[1:2] == ["false-alarm"] or not any(word.startswith("--base") for word in sys.argv[1:])):
        return imported("kvb_security_cloud", CLOUD).main(sys.argv[1:])
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--timeout", type=seconds, default=TIMEOUT)
    parser.add_argument("--deadline", type=seconds, default=DEADLINE)
    args = parser.parse_args()

    repo = Path(args.repo)
    if not repo.is_dir():
        fail(f"{repo} is not a directory")
    root = Path(git(repo, "rev-parse", "--show-toplevel").strip())
    if subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", "--end-of-options", f"{args.base}^{{tree}}"], cwd=root, capture_output=True, check=False
    ).returncode != 0:
        fail(f"unknown ref {args.base!r}")

    council = watch()
    reviewed = accepted((council.ACCEPTED, council.KEPT_ACCEPTED))
    moved, paths = renamed(root, args.base, args.exclude), changed(root, args.base, args.exclude)
    medusa = shutil.which("medusa")
    problem = None if medusa else "medusa missing"
    if medusa:
        try:
            scanned, every, missed = scan(medusa, root, paths, shelf(), args.timeout, args.deadline)
        except Unreadable as error:
            problem = f"medusa report unreadable: {error}"
        except Incomplete as error:
            problem = f"medusa run incomplete, nothing cached, {error}"
        except Uncovered as error:
            problem = f"medusa never covers this diff, nothing cached: {error}"
    if problem:
        if args.json:
            print(json.dumps({"security": None, "problem": problem}))
        else:
            print(f"🛡️ security – ({problem}: {HAND})")
        return 4

    shared = Counter((f["rule"], f["path"], f["sha1"]) for f in every)
    passed = [f for f in every if covered(f, reviewed, shared, moved)]
    found = [f for f in every if f not in passed]
    carried = carries(passed, reviewed, shared, moved)
    counts = {severity: sum(f["severity"] == severity for f in found) for severity in WEIGHTS}
    value = max(0, SAFE - sum(WEIGHTS[s] * n for s, n in counts.items()))
    if args.json:
        print(json.dumps({
            "security": value, "files": scanned, **counts, "findings": found, "accepted": passed, "not_covered": missed,
            "carried_accepts": carried,
        }))
    else:
        places = [f"{f['severity']} {f['path']}:{f['line'] if f['line'] is not None else '?'}" for f in found]
        detail = f": {shown(places)}" if places else ""
        waived = f", {len(passed)} accepted" if passed else ""
        rest = "".join(f"; {label}: {shown(items)}" for label, items in (("not covered", missed), ("accepts carried", carried)) if items)
        print(
            f"🛡️ security {value} % critical {counts['critical']} (medusa: {plural(len(found), 'finding')}{waived} "
            f"in {plural(scanned, 'file')}{detail}{rest})"
        )
    if counts["critical"]:
        return 1
    return 3 if value < SAFE else 0


if __name__ == "__main__":
    try:
        sys.exit(accept(sys.argv[2:]) if sys.argv[1:2] == ["accept"] else main())
    except Stopped as stopped:
        signal.signal(stopped.args[0], signal.SIG_DFL)
        os.kill(os.getpid(), stopped.args[0])
