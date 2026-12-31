#!/usr/bin/env python3
"""Scan the files a change touches with MEDUSA and fold the findings into one security percentage.

Args:
    --repo: git repository whose working tree holds the change.
    --base: git commit or tree the change starts from; the empty tree scans
        every tracked file, as for a first release. Without it a cloud session
        (CLAUDE_CODE_REMOTE=true) runs cloud/scan.py instead; there no list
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
    --kept: answer from the cache alone. medusa scans nothing; as soon as a
        file it would have to read has no kept findings, exit UNKEPT. Else the
        output and the exit code are those of the same call without it.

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
    directory because medusa creates ~/.medusa on start, KNOB set to
    --timeout (a medusa that ignores KNOB keeps its own cap) and nothing else
    of this environment but what surroundings() of launch.py keeps and, for trivy, what trivydb.py sets, read from
    `<dir>/medusa-scan-*.json` without the ASIDE file, which only repeats
    texts medusa blanked in the report: a `findings` list whose entries carry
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
    has no scanner for here, though it counts it as scanned, is named as such
    and left out of the score; a diff of such files only gets no score.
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
    The findings of a complete scan, kept per file by shelf.py beside this
    script in the section scans of the review store (kvb-code-review/scripts/
    review_store.py, <council root>/review.sqlite3) for its CACHE_SECONDS. A
    later scan leaves out every file whose findings are kept and runs medusa
    over the others only, or not at all. The key of a file holds the sha256 of
    the scripts and of every file of the medusa package but the one that only
    deals the work out, each MEDUSA_* variable handed to medusa, the names of
    the linters medusa finds, the scanners it has for the file, the file's
    tree path, repository path, mode and content, so every machine computes
    the same one, and the content of the files that change how it is read: the
    settings files for a type medusa reads alone, else every file of the change
    that is not read alone. A store that cannot be loaded or opened,
    or an entry of another shape, counts as a miss; a run with a finding that
    names no scanned file is not kept.

Accepted:
    One JSON row per reviewed false positive (id, rule, path, sha1 of the stripped
    source line, or of the whole file for a finding without a line, context: the
    sha1 of the stripped lines up to REACH above and below it when accept got
    --line, reason, repo, repository, date), appended by accept to
    <council root>/security-accepted.jsonl of the kvb-org-organize watch.py, whose
    hook keeps the rows in its KEPT_ACCEPTED; a scan reads both. A row counts
    in the repository it was accepted in, in all its worktrees and clones, and
    nowhere else (accepts.py). A finding with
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
    such rename as `<old> -> <new>` in carried_accepts, and in renames the
    old path of every exact one by its new path; without a score it
    holds problem, and nothing when medusa scans none of the files.

Exit codes:
    0 security 100, 1 a critical finding, 2 usage error, 3 under 100 without a
    critical finding, 4 medusa missing, its report or RULES unreadable, its
    run incomplete (RERUN, CAPPED, ERRED or past --deadline), a scanned file it never
    covers or a diff of files not covered only: review the diff by hand,
    5 (UNKEPT) --kept without the findings of every file.

Parts:
    scanfiles.py picks the files and reads medusa's own rules, medusarun.py
    runs medusa, judged.py reads its report and the accepted findings, and
    scanbase.py holds what they share.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

sys.path.append(str(Path(__file__).resolve().parent))

import accepts
from judged import (
    REACH,
    WEIGHTS,
    accept,
    accepted,
    findings,
    ordered,
    waived,
)
from medusarun import (
    CEILING,
    KNOB,
    SCAN_NICE,
    STOPS,
    advice,
    capped,
    confined,
    cut,
    halt,
    host_workers,
    medusa_run,
    physical_cores,
    scan_workers,
    scratched,
    uncovered,
)
from scanbase import (
    CLOUD,
    LAUNCH,
    SHELF,
    SHOWN,
    TRIVYDB,
    WATCH,
    Incomplete,
    Stopped,
    Uncovered,
    Unkept,
    Unreadable,
    Unscanned,
    digest,
    fail,
    git,
    imported,
    in_cloud,
    plural,
    shown,
    watch,
)
from scanfiles import (
    changed,
    copy,
    oversized,
    raw_blob,
    relocated,
    renamed,
    rules,
    sized,
    taken,
)

__all__ = [
    "REACH",
    "SCAN_NICE",
    "SHOWN",
    "STOPS",
    "confined",
    "digest",
    "halt",
    "physical_cores",
    "raw_blob",
    "scan_workers",
    "waived",
]
SAFE = 100
BAND_WAIT = 600
TIMEOUT = 900
DEADLINE = 3600
UNKEPT = 5
HAND = (
    "review trust boundaries, secrets and injection in the diff by hand, "
    "then pass --security '~<n>' to kvb-check-score"
)


class Change(NamedTuple):
    """Args:
        work: the scratch folder; its folder tree holds the copied files.
        names: the tree path of every copied file mapped to its repository path.
        sizes: what sized() counts of every file medusa takes up, by its tree path.
        read: the scanners medusa has for every copied file, as readers() of launch.py returns them.
        folder: the medusa package, whose cap a run past it names.
        kept: whether only kept findings may answer (Unkept).
    """

    medusa: str
    work: Path
    env: dict[str, str]
    names: dict[str, str]
    sizes: dict[str, tuple[int, int, int]]
    read: dict[str, list[str]] | None
    folder: Path | None
    deadline: int
    kept: bool


class Limits(NamedTuple):
    """Args:
        timeout: seconds a scanner may take for one file.
        deadline: seconds the whole run may take.
        kept: whether only kept findings may answer (Unkept).
    """

    timeout: int
    deadline: int
    kept: bool


def await_band() -> None:
    if not WATCH.is_file() and not in_cloud():
        return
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


def shelf() -> ModuleType | None:
    """Returns:
        The review store module, None when it is missing or does not load.
    """
    return imported("kvb_security_shelf", SHELF).store()


def handed(work: Path, home: Path, timeout: int) -> dict[str, str]:
    """Returns:
        what medusa runs with: surroundings() of launch.py, KNOB, and as PATH
        the programs() shelf.py leaves in it.
    """
    kept = imported("kvb_security_launch", LAUNCH).surroundings(home)
    return {**kept, KNOB: str(timeout), "PATH": imported("kvb_security_shelf", SHELF).programs(kept["PATH"], work)}


def run_over(change: Change) -> list[dict]:
    """Returns:
        the findings of a complete medusa run over the files still in the
        tree; a stop meanwhile ends the running trivy too (scratched()).
    """
    tree, reports = change.work / "tree", change.work / "reports"
    await_band()
    trivydb = imported("kvb_security_trivydb", TRIVYDB)
    with trivydb.shared(change.work / "trivy", change.env) as env:
        if trivydb.blind(change.work / "planted", env):
            raise Incomplete(trivydb.BLIND)
        code, out, lasted = medusa_run([change.medusa, "scan", str(tree), "--format", "json", "-o", str(reports), "--no-cache",
                                        "--workers", str(host_workers())], change.work, env, change.deadline)
    try:
        found, summary = findings(reports, tree, change.names)
    except Unreadable as error:
        raise Unreadable(f"{error} (medusa exit {code})") from None
    said = [line.replace(f"{tree}/", "").strip(" \t!⚠️") for line in out.splitlines()]
    left = {change.names[scratch]: size for scratch, size in change.sizes.items() if (tree / scratch).exists()}
    if never := uncovered(said, summary, left):
        raise Uncovered(never)
    if short := cut(code, said, summary, left):
        raise Incomplete(f"{advice(short, capped(change.folder), lasted)}: {short}")
    return found


def gathered(change: Change, store: ModuleType | None) -> list[dict]:
    """Returns:
        the findings of every scanned file: the kept ones, and those of one
        medusa run over the files without any; Unkept instead of that run
        when change.kept.
    """
    memory, tree = imported("kvb_security_shelf", SHELF), change.work / "tree"
    keys = memory.keys(tree, change.names, memory.setting(change.folder, change.env))
    keys = imported("kvb_security_launch", LAUNCH).keyed(keys, change.read)
    kept = memory.recalled(store, [keys[scratch] for scratch in change.sizes]) if store else {}
    fresh = memory.unread(keys, kept, change.sizes)
    known = [row for scratch in change.sizes if scratch not in fresh for row in kept[keys[scratch]]]
    if not fresh:
        return ordered(known)
    if change.kept:
        raise Unkept(f"{plural(len(fresh), 'file')} of {len(change.sizes)} without kept findings")
    for scratch in change.sizes.keys() - fresh:
        if not memory.SETTINGS.search(scratch):
            (tree / scratch).unlink()
    owner = {change.names[scratch]: scratch for scratch in change.sizes}
    found = [row for row in run_over(change) if row["path"] not in owner or owner[row["path"]] in fresh]
    if store and all(row["path"] in owner for row in found):
        memory.remember(store, {keys[scratch]: [row for row in found if row["path"] == change.names[scratch]] for scratch in fresh})
    return ordered(known + found)


def scan(medusa: str, root: Path, paths: list[str], store: ModuleType | None, limits: Limits) -> tuple[int, list[dict], list[str]]:
    """Args:
        paths: the repository paths changed() lists.

    Returns:
        the count of scanned files, their findings and the repository paths
        of the copied files no scanner reads.
    """
    with scratched() as work:
        tree, home = work / "tree", work / "home"
        tree.mkdir()
        home.mkdir()
        names = copy(root, paths, tree)
        if not names:
            return 0, [], []
        launch, env = imported("kvb_security_launch", LAUNCH), handed(work, home, limits.timeout)
        folder = launch.package(medusa, work, env)
        known = rules(folder)
        if known is None:
            raise Uncovered("medusa's own types, exclusions and limits are unreadable from its source")
        names = relocated(names, tree, known)
        sizes = {scratch: size for scratch, size in sized(tree).items() if taken(scratch, known)}
        try:
            read = launch.readers(medusa, tree, list(names), env, limits.deadline)
        except ValueError as error:
            raise Unreadable(str(error)) from None
        missed = launch.unread(names, sizes, read)
        scanned = len(names) - len(missed)
        if not scanned:
            raise Unscanned(f"medusa scans none of its files, not covered: {shown(missed)}")
        over = oversized({names[scratch]: size for scratch, size in sizes.items()}, known)
        if over:
            raise Uncovered(over)
        return scanned, gathered(Change(medusa, work, env, names, sizes, read, folder, limits.deadline, limits.kept), store), missed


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
    parser.add_argument("--kept", action="store_true")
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
    own = accepts.names(root)
    reviewed = accepted((council.ACCEPTED, council.KEPT_ACCEPTED), lambda row: accepts.counts(row, own))
    moved, paths = renamed(root, args.base, args.exclude), changed(root, args.base, args.exclude)
    medusa = shutil.which("medusa")
    problem, nothing = None if medusa else "medusa missing", {}
    if medusa:
        try:
            scanned, every, missed = scan(medusa, root, paths, shelf(), Limits(args.timeout, args.deadline, args.kept))
        except Unkept as error:
            print(f"security: {error}; run it without --kept to scan them", file=sys.stderr)
            return UNKEPT
        except Unreadable as error:
            problem = f"medusa report unreadable: {error}"
        except Incomplete as error:
            problem = f"medusa run incomplete, nothing cached, {error}"
        except Uncovered as error:
            problem = f"medusa never covers this diff, nothing cached: {error}"
            nothing = {"nothing": True} if isinstance(error, Unscanned) else {}
    if problem:
        if args.json:
            print(json.dumps({"security": None, "problem": problem, **nothing}))
        else:
            print(f"🛡️ security – ({problem}: {HAND})")
        return 4

    shared = accepts.shares(every)
    passed = [f for f in every if accepts.covered(f, reviewed, shared, moved)]
    found = [f for f in every if f not in passed]
    carried = accepts.carries(passed, reviewed, shared, moved)
    counts = {severity: sum(f["severity"] == severity for f in found) for severity in WEIGHTS}
    value = max(0, SAFE - sum(WEIGHTS[s] * n for s, n in counts.items()))
    if args.json:
        print(json.dumps({
            "security": value, "files": scanned, **counts, "findings": found, "accepted": passed, "not_covered": missed,
            "carried_accepts": carried, "renames": moved,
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
