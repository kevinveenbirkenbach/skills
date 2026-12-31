"""Args:
    --repo: git repository whose branch, index and working tree hold the change.
    --deadline: whole seconds the scan may take; default DEADLINE, nearly twice
        what the largest change took on 4 cores (cloud.md, Limits).

    false-alarm --repo <root> --rule <id> --path <repo path> --line <n> --reason <one line>:
        list a finding of the last scan as a false alarm, line 0 for one
        without a line. It still counts: accepting is the owner's decision.
        A public reason that repeats a scanned line is refused.

Environment:
    CLAUDE_CODE_REMOTE: `true` is the mark of a cloud session; security.py
        then hands every call without --base to main().

Output:
    The range is what span.py finds: everything since the base of the pull
    request, as it lies on disk, in the last commit and in the index.

    The scan is `medusa secrets scan` over every file, because `medusa scan`
    looks for keys in few file types, then security.scan() as on the laptop.
    What is no plain readable file, over medusa's limits or of a type it skips
    is not covered.

    stdout is public, report.py writes it: value, counts per severity, rule
    ids, false alarms, files not covered, the command that helps and, last,
    the one to run next. The full result goes only into a file of mode 600
    below FOLDER of report.py.

Exit codes:
    0 clean, 1 a critical finding, 2 usage error, 3 under 100 without one,
    4 open for another reason: no number, or a file nobody covers.
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import json
import math
import os
import re
import shlex
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import traceback
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import launch
import report
import security
from span import (
    Scope,
    Stuck,
    Version,
    git,
    pictured,
    said,
    scannable,
    scoped,
    versions,
)

SCAN = HERE.parent / "security.py"
VENV = "~/.local/share/medusa"
INSTALL = (
    f"python3 -m venv {VENV} && {VENV}/bin/pip install --require-hashes --only-binary=:all: "
    f"--requirement {shlex.quote(str(HERE / 'medusa.txt'))} && mkdir -p ~/.local/bin && ln -sf {VENV}/bin/medusa ~/.local/bin/medusa"
)
DEADLINE = 3600
BATCH = 500
TEXT = 2000
UNNAMED = "a rule without a fixed id"
UNREADABLE = "medusa gives no readable report"
SOURCES = {".py", ".yaml", ".yml", ".json"}
RULE = re.compile(r"(?=.*[0-9-])[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
NO_LAPTOP = SimpleNamespace(load_config=lambda: None, ACCEPTED=Path(os.devnull), KEPT_ACCEPTED=Path(os.devnull))


class Tool(NamedTuple):
    """Args:
        rules: the scanfiles.Rules of this medusa.
        again: the command that scans once more.
        until: the time.monotonic() the scan has to end at.
        work: a scratch folder of this scan.
    """

    medusa: str
    rules: tuple
    again: str
    until: float
    work: Path

    def left(self) -> int:
        return max(1, math.ceil(self.until - time.monotonic()))


class Result:
    def __init__(self) -> None:
        self.files, self.findings, self.missed, self.stuck = 0, [], set(), None


def within(source: Path, rules: tuple) -> bool:
    """Returns:
        whether the file is within the limits of medusa, which skips a larger one.
    """
    data = source.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return source.stat().st_size <= rules.file_limit and data.count(b"\n") < rules.line_limit


def legible(source: Path) -> bool:
    """Returns:
        whether medusa reads the file as it is: as UTF-8 without a NUL, and
        without a break that only str.splitlines() of security.py counts.
    """
    try:
        text = source.read_text(encoding="utf-8")
    except ValueError:
        return False
    return "\0" not in text and len(f"{text}.".splitlines()) == text.count("\n") + 1


def shelf() -> ModuleType | None:
    """Returns:
        The store of earlier scans, None where this session cannot open it.
    """
    store = security.shelf()
    with contextlib.suppress(AttributeError, OSError, ValueError, sqlite3.Error), store.opened():
        return store
    return None


@contextlib.contextmanager
def alone(tool: Tool) -> Iterator[None]:
    """Args:
        tool: its medusa; while this lasts PATH holds only the folder medusa
            itself lies in, without a linter that needs the network(), and
            launch.surroundings() hands that on.
    """
    before = dict(os.environ)
    try:
        for name in [*filter(launch.network, before)]:
            del os.environ[name]
        os.environ["PATH"] = str(Path(tool.medusa).resolve().parent)
        yield
    finally:
        os.environ.clear()
        os.environ.update(before)


def scanned(tool: Tool, version: Version) -> tuple[int, list[dict], set[str]]:
    """Returns:
        What security.scan() returns for the files within medusa's limits; to
        those not covered come the larger ones and those it cannot read.
    """
    there = [name for name in version.paths if scannable(version.root, name)]
    paths = [name for name in there if within(version.root / name, tool.rules)]
    beyond = set(there) - set(paths) | {name for name in paths if not legible(version.root / name)}
    try:
        store = shelf()
        with alone(tool):
            files, found, missed = security.scan(tool.medusa, version.root, paths, store, security.Limits(security.TIMEOUT, tool.left(), False))
    except security.Uncovered:
        return 0, [], set(there)
    except security.Incomplete as error:
        raise Stuck("a scanner of medusa failed or passed its limit for one file", tool.again, str(error)) from None
    except security.Unreadable as error:
        raise Stuck(UNREADABLE, INSTALL, str(error)) from None
    return files, found, beyond.union(missed)


def keys(tool: Tool, version: Version) -> tuple[int, list[dict], set[str]]:
    """Returns:
        The findings of `medusa secrets scan`, each without its value.
    """
    names = [name for name in version.paths if scannable(version.root, name)]
    try:
        return 0, [key(version.root, row) for row in secrets(tool, version.root, names)] if names else [], set()
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.TimeoutExpired) as error:
        raise Stuck(UNREADABLE, INSTALL, f"medusa secrets scan: {type(error).__name__}") from None


def secrets(tool: Tool, root: Path, names: list[str]) -> list[dict]:
    # Exception: medusa writes every key it finds in plain text below HOME.
    with tempfile.TemporaryDirectory(dir=tool.work) as home, alone(tool):
        done = subprocess.run(
            [tool.medusa, "secrets", "scan", *(word for name in names for word in ("--path", str(root / name)))], cwd=home, env=launch.surroundings(Path(home)),
            stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=tool.left(), check=False,
        )
        reports = sorted(Path(home).glob(".medusa/secrets-scan/secrets-*.json"))
        if done.returncode or not reports and "No credentials detected" not in done.stdout:
            raise ValueError(done.returncode)
        return json.loads(reports[-1].read_text(encoding="utf-8"))["findings"] if reports else []


def key(root: Path, row: dict) -> dict:
    severity = row["severity"].lower()
    if severity not in security.WEIGHTS:
        raise ValueError(severity)
    return {"severity": severity, "rule": row["rule_id"], "path": Path(row["file_path"]).relative_to(root).as_posix(), "line": row["line"]}


@functools.lru_cache(maxsize=64)
def read(root: Path, name: str, commit: str | None) -> str:
    """Args:
        commit: as in Version, None for the file below root.
    """
    # Exception: git show reads ":1:x" as stage 1 of x, with ":0:" before it no name is one.
    where = f"{commit}:{name}" if commit else f":0:{name}"
    there = (root / name).read_bytes().decode(errors="replace") if commit is None and (root / name).is_file() else ""
    text = there if commit is None else git(root, "show", where)
    return text.replace("\r\n", "\n").replace("\r", "\n")


def searched(result: Result, search: Callable, version: Version, known: Counter) -> None:
    """Args:
        result: gets the count, the findings and the files not covered of this version.
        search: scanned or keys, with its tool.
        known: how often search found the same in an earlier version, by
            report.marked() or, without a line, by rule and file; it counts once.
    """
    files, found, missed = search(version)
    result.files += files
    result.missed |= missed
    left = known.copy()
    for finding in found:
        line, text, around = report.placed(read(version.root, finding["path"], None), finding["line"])
        mark = report.marked(finding, text, around)
        same = mark if line else (finding["rule"], finding["path"])
        if left[same]:
            left[same] -= 1
            continue
        known[same] += 1
        kept = {name: finding[name] for name in ("severity", "rule", "path")}
        result.findings.append({**kept, "line": line, "text": text[:TEXT], "mark": mark, "commit": version.commit, "public_rule": UNNAMED})


def published(rules: set[str], folder: Path) -> set[str]:
    """Returns:
        The rule ids a public text may name: those medusa's own files hold,
        because some scanners build theirs from the scanned line.
    """
    asked, known = {rule for rule in rules if RULE.fullmatch(rule)}, set()
    for source in folder.rglob("*") if asked else ():
        if source.suffix in SOURCES and source.is_file():
            text = source.read_text(encoding="utf-8", errors="replace")
            known |= {rule for rule in asked if rule in text}
    return known


def again(root: Path, deadline: int) -> str:
    return f"python3 {shlex.quote(str(SCAN))} --repo {shlex.quote(str(root))}" + f" --deadline {deadline}" * (deadline != DEADLINE)


def sliced(found: list[Version]) -> list[Version]:
    """Returns:
        The same versions in parts whose files fit on one command line.
    """
    return [version._replace(paths=version.paths[start:start + BATCH]) for version in found for start in range(0, len(version.paths), BATCH)]


def searches(result: Result, tool: Tool, found: list[Version], deadline: int) -> None:
    for search, parts in ((keys, sliced(found)), (scanned, found)):
        known = Counter()
        for version in parts:
            try:
                searched(result, functools.partial(search, tool), version, known)
            except Stuck as stuck:
                late = Stuck("the scan ran out of time", again(found[0].root, min(2 * deadline, security.CEILING)), stuck.told["detail"])
                result.stuck = result.stuck or (late if time.monotonic() >= tool.until else stuck)
    if not result.files and result.missed and not result.stuck:
        result.stuck = Stuck("medusa left files out", "", "")


def described(medusa: str, work: Path, deadline: int) -> tuple[Path, tuple]:
    """Returns:
        The package folder of medusa and its scanfiles.Rules; raises Stuck for
        a medusa that names not all of them or not its scanners.
    """
    env = launch.surroundings(work)
    folder = launch.package(medusa, work, env)
    rules = security.rules(folder)
    with contextlib.suppress(ValueError):
        if rules and launch.readers(medusa, work / "tree", [], env, deadline) is not None:
            return folder, rules
    raise Stuck(UNREADABLE, INSTALL, "medusa's own types, exclusions, limits and scanners")


def examined(result: Result, scope: Scope, deadline: int) -> None:
    """Args:
        result: gets what the scan finds, also what it found before it raises Stuck.
    """
    medusa, until = shutil.which("medusa"), time.monotonic() + deadline
    if medusa is None:
        raise Stuck("medusa is missing", INSTALL, "")
    if not Path(medusa).resolve().parents[1].joinpath("pyvenv.cfg").is_file():
        raise Stuck("medusa has no environment of its own", INSTALL, "")
    with tempfile.TemporaryDirectory(prefix="kvb-security-cloud-") as scratch:
        # Exception: a second stop signal may break off the clean-up of security.scan(), never that of this folder.
        tempfile.tempdir = scratch
        work = Path(scratch)
        folder, rules = described(medusa, work, deadline)
        found, result.missed = versions(scope, work)
        searches(result, Tool(medusa, rules, again(scope.root, deadline), until, work), found, deadline)
        known = published({finding["rule"] for finding in result.findings if finding["rule"]}, folder)
    for finding in result.findings:
        finding["public_rule"] = finding["rule"] if finding["rule"] in known else UNNAMED
    if pictured(scope.root, scope.bases) != scope.state:
        raise Stuck("your files changed while the scan ran", again(scope.root, deadline), "")


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        # Exception: every other message of argparse repeats arguments, and a reason may hold a key.
        missing = message if message.startswith("the following arguments are required") else "the arguments are wrong"
        security.fail(f"{missing}, see {self.prog} --help")


def parsed(argv: list[str]) -> argparse.Namespace:
    judging = argv[:1] == ["false-alarm"]
    parser = Parser(prog="security.py" + " false-alarm" * judging, description="Scan the change of a cloud session and keep what it finds out of every public text.")
    parser.set_defaults(judging=judging)
    parser.add_argument("--repo", required=True, type=Path)
    for flag, kind in (("--rule", str), ("--path", str), ("--line", int), ("--reason", str)) if judging else ():
        parser.add_argument(flag, required=True, type=kind)
    if not judging:
        parser.add_argument("--deadline", type=security.seconds)
    return parser.parse_args(argv[judging:])


def measured(root: Path, deadline: int) -> tuple[dict, list[dict]]:
    """Returns:
        The facts and the findings report.reported() takes.
    """
    scope, result = Scope(root, "", [], "", "", []), Result()
    try:
        scope = scoped(root)
        examined(result, scope, deadline)
    except Stuck as stuck:
        result.stuck = stuck
    except Exception:  # noqa: BLE001 # nocheck: clean.tool-pragma -- text stays private
        # Exception: the text of an error may quote a scanned file, so nothing but the private result holds it.
        result.stuck = Stuck("the scan itself broke", again(root, deadline), traceback.format_exc())
    return {
        "root": str(root), "head": scope.head, "bases": scope.bases, "base_name": scope.named, "state": scope.state, "shown": scope.shown,
        "files": result.files, "stuck": result.stuck.told if result.stuck else None, "not_covered": sorted(result.missed),
    }, result.findings


def rejudged(root: Path, args: argparse.Namespace) -> dict:
    told = report.earlier(str(root))
    with contextlib.suppress(Stuck):
        if {"state", "bases"} <= told.keys() and told["state"] == pictured(root, told["bases"]):
            return report.judged(told, args, {number: read(root, finding["path"], finding["commit"]) for number, finding in enumerate(told["findings"])})
    security.fail("no scan of your files as they are now: scan again first")


def stopped(number: int, frame: object) -> None:
    for each in security.STOPS:
        signal.signal(each, signal.SIG_IGN)
    raise security.Stopped(number)


def main(argv: list[str]) -> int:
    args = parsed(argv)
    top = said(args.repo, "git", "rev-parse", "--show-toplevel")
    if not top:
        security.fail("--repo is no working tree of git")
    root = Path(top)
    for number in security.STOPS:
        if signal.getsignal(number) not in (signal.SIG_IGN, None):
            signal.signal(number, stopped)
    try:
        scan = None if args.judging else measured(root, DEADLINE if args.deadline is None else args.deadline)
        with report.locked():
            told = report.reported(*scan) if scan else rejudged(root, args)
            report.written(told)
    except security.Stopped as stop:
        signal.signal(stop.args[0], signal.SIG_DFL)
        os.kill(os.getpid(), stop.args[0])
    print("\n".join(report.public(told)))
    return report.ended(told)
