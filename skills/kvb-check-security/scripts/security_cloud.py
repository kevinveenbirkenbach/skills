"""Scan the change of a cloud session and keep what it finds out of every public text.

security.py hands every call without --base to main() while
CLAUDE_CODE_REMOTE=true, the mark of a cloud session.

Args:
    --repo: git repository whose branch and working tree hold the change.
    --deadline: whole seconds the scan may take; default DEADLINE.

    false-alarm --repo <root> --rule <id> --path <repo path> --line <n> --reason <one line>:
        list a finding of the last scan as a false alarm, line 0 for one
        without a line. It still counts: accepting is the owner's decision.
        A public reason that repeats QUOTE characters of the line is refused.

Range:
    Every file changed since the merge base of HEAD and the base branch of the
    open pull request, asked with `gh api`; without one the branch
    CLAUDE_CODE_BASE_REF names, and the output says so. The working tree is
    scanned, and HEAD's version too where it differs.

Scan:
    `medusa secrets scan` over every file, because `medusa scan` looks for keys
    in few file types, then security.scan() as on the laptop. What is no plain
    readable file, over medusa's limits or of a type it skips is not covered.

Output:
    stdout is public: value, counts per severity, rule ids, false alarms,
    committed files not covered, the command that helps and, last, the one to
    run next. The full result goes only into FOLDER/security-<digest of the
    repository path>.json, mode 600.

Exit codes:
    0 clean, 1 a critical finding, 2 usage error, 3 under 100 without one,
    4 open for another reason: no number, or a file nobody covers.
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import importlib.util
import json
import math
import os
import re
import shlex
import shutil
import signal
import sqlite3
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import NamedTuple
from urllib.parse import quote

SECURITY = Path(__file__).resolve().with_name("security.py")
FOLDER = Path.home() / ".local" / "state" / "cloud-agent"
VENV = "~/.local/share/medusa"
INSTALL = (
    f"python3 -m venv {VENV} && {VENV}/bin/pip install medusa-security==2026.7.0 "
    f"&& mkdir -p ~/.local/bin && ln -sf {VENV}/bin/medusa ~/.local/bin/medusa"
)
DEADLINE = 3600
ASK_SECONDS = 30
QUOTE = 8
TEXT = 2000
SHOWN = 5
LEFT_OUT = "medusa left files out"
UNREADABLE = "medusa gives no readable report"
UNNAMED = "a rule without a fixed id"
WAY = "nothing is accepted, the pull request stays a draft"
RULE = re.compile(r"(?=.*[0-9-])[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
SOURCES = {".py", ".yaml", ".yml", ".json"}
REMOTE = re.compile(r"([^/:]+)/([^/]+?)(?:\.git)?/?$")
UNSPELLED = "\N{REPLACEMENT CHARACTER}"
NO_LAPTOP = SimpleNamespace(load_config=lambda: None, ACCEPTED=Path(os.devnull), KEPT_ACCEPTED=Path(os.devnull))


class Stuck(Exception):
    """Args:
        reason, command: why there is no number and what helps, both public.
        detail: what the tools said, private.
    """

    def __init__(self, reason: str, command: str, detail: str = "") -> None:
        super().__init__(reason)
        self.told = {"reason": reason, "command": command, "detail": detail}


class Scope(NamedTuple):
    root: Path
    head: str
    base: str
    named: str


class Tool(NamedTuple):
    """Args:
        known: the security.Rules of this medusa.
        again: the command that scans once more.
        until: the time.monotonic() the scan has to end at.
    """

    medusa: str
    known: tuple
    again: str
    until: float

    def left(self) -> int:
        return max(1, math.ceil(self.until - time.monotonic()))


class Result:
    def __init__(self, stuck: Stuck | None = None) -> None:
        self.files, self.findings, self.missed, self.stuck = 0, [], set(), stuck


@functools.cache
def security() -> ModuleType:
    spec = importlib.util.spec_from_file_location("kvb_security_scan", SECURITY)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def said(root: Path, *argv: str) -> str:
    """Returns:
        What the command printed, "" when it fails, is missing or stays silent.
    """
    try:
        done = subprocess.run(argv, cwd=root, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=ASK_SECONDS, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def pull_base(root: Path) -> str:
    """Returns:
        The base branch of the open pull request of the current branch, "" without one.
    """
    origin = REMOTE.search(said(root, "git", "remote", "get-url", "origin"))
    branch = said(root, "git", "branch", "--show-current")
    if not origin or not branch:
        return ""
    query = f"repos/{origin[1]}/{origin[2]}/pulls?state=open&head={origin[1]}:{quote(branch, safe='')}"
    return said(root, "gh", "api", query, "--jq", ".[0].base.ref // empty")


def scoped(root: Path) -> Scope:
    asked = pull_base(root)
    name = asked or os.environ.get("CLAUDE_CODE_BASE_REF", "")
    if not name:
        raise Stuck("no open pull request names a base", "open the draft pull request of this branch, then scan again")
    head = said(root, "git", "rev-parse", "--verify", "--quiet", "HEAD^{commit}")
    for ref in (f"refs/remotes/origin/{name}", name):
        tip = said(root, "git", "rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}")
        base = said(root, "git", "merge-base", tip, head) if tip and head else ""
        if base:
            return Scope(root, head, base, name if asked else f"{name} from CLAUDE_CODE_BASE_REF, no pull request found")
    shallow = " --unshallow" if said(root, "git", "rev-parse", "--is-shallow-repository") == "true" else ""
    fetch = shlex.quote(f"+refs/heads/{name}:refs/remotes/origin/{name}")
    raise Stuck("the history back to the base branch is missing here", f"git fetch{shallow} origin {fetch}")


def scannable(root: Path, name: str) -> bool:
    source = root / name
    return not source.is_symlink() and source.is_file() and source.resolve().is_relative_to(root.resolve()) and os.access(source, os.R_OK)


def oversized(source: Path, known: tuple) -> bool:
    data = source.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return source.stat().st_size > known.file_limit or data.count(b"\n") + 1 > known.line_limit


def named(root: Path, *commits: str) -> set[str]:
    return set(filter(None, security().git(root, "diff", "--no-renames", "-z", "--name-only", *commits, "--").split("\0")))


def exported(scope: Scope, folder: Path) -> tuple[list[str], set[str]]:
    """Returns:
        The committed files whose version in HEAD differs from the working
        tree, written to folder, and those among them that are no plain file.
    """
    differing = named(scope.root, scope.base, scope.head) & named(scope.root, scope.head)
    listed = [entry.partition("\t") for entry in security().git(scope.root, "ls-tree", "-r", "-z", scope.head).split("\0")] if differing else []
    there = {name: meta.split() for meta, _, name in listed if name in differing}
    plain = [name for name, (mode, _, _) in there.items() if mode.startswith("100")]
    for name in plain:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        with (folder / name).open("wb") as target:
            subprocess.run(["git", "cat-file", "blob", there[name][2]], cwd=scope.root, stdout=target, check=True)
    return plain, there.keys() - set(plain)


def shelf() -> ModuleType | None:
    """Returns:
        The store of earlier scans, None where this session cannot open it.
    """
    store = security().shelf()
    with contextlib.suppress(AttributeError, OSError, ValueError, sqlite3.Error), store.opened():
        return store
    return None


def scanned(tool: Tool, root: Path, paths: list[str]) -> tuple[int, list[dict], list[str]]:
    """Returns:
        What security.scan() returns; raises Stuck when it has no number.
    """
    laptop = security()
    try:
        return laptop.scan(tool.medusa, root, paths, shelf(), laptop.TIMEOUT, tool.left())
    except laptop.Incomplete as error:
        raise Stuck("a scanner of medusa failed or passed its limit for one file", tool.again, str(error)) from None
    except laptop.Uncovered as error:
        raise Stuck(LEFT_OUT, "", str(error)) from None
    except (laptop.Unreadable, OSError) as error:
        raise Stuck(UNREADABLE, INSTALL, str(error)) from None


def keys(tool: Tool, root: Path, paths: list[str], home: Path) -> list[dict]:
    """Args:
        home: a new folder; medusa writes the keys it finds below it in plain text.

    Returns:
        The findings of `medusa secrets scan` over the paths, each without its value.
    """
    if not paths:
        return []
    home.mkdir(mode=0o700)
    wanted = [word for name in paths for word in ("--path", str(root / name))]
    try:
        done = subprocess.run(
            [tool.medusa, "secrets", "scan", *wanted], env={**os.environ, "HOME": str(home)}, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, errors="replace", timeout=tool.left(), check=False,
        )
        reports = sorted(home.glob(".medusa/secrets-scan/secrets-*.json"))
        if done.returncode or not reports and "No credentials detected" not in done.stdout:
            raise ValueError(f"exit {done.returncode}")
        return [key(root, row) for row in (json.loads(reports[-1].read_text(encoding="utf-8"))["findings"] if reports else [])]
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.TimeoutExpired) as error:
        raise Stuck(UNREADABLE, INSTALL, f"medusa secrets scan: {type(error).__name__}") from None


def key(root: Path, row: dict) -> dict:
    path, severity = Path(row["file_path"]).relative_to(root).as_posix(), row["severity"].lower()
    if severity not in security().WEIGHTS:
        raise ValueError(severity)
    sha1, context = security().fingerprint(root, path, row["line"])
    return {"severity": severity, "rule": row["rule_id"], "path": path, "line": row["line"], "sha1": sha1, "context": context}


def excerpt(root: Path, finding: dict) -> str:
    """Returns:
        The line of the finding, for one without a line the start of its file.
    """
    line, source = security().source_line(root, finding["path"], finding["line"]), root / finding["path"]
    return line if line is not None else source.read_text(encoding="utf-8", errors="replace")[:TEXT] if source.is_file() else ""


def marked(finding: dict) -> tuple:
    return tuple(finding[name] for name in ("rule", "path", "sha1", "context"))


def looked(result: Result, tool: Tool, state: tuple[Path, list[str], bool], home: Path) -> None:
    """Args:
        result: gets the count, the findings and the files not covered of this state.
        state: the folder of the files, their paths and whether it is HEAD's version.
        home: a folder that does not exist yet.
    """
    (root, paths, last), seen = state, {marked(finding) for finding in result.findings}

    def keep(found: list[dict]) -> None:
        result.findings += [{**finding, "text": excerpt(root, finding)[:TEXT], "last_commit_only": last} for finding in found if marked(finding) not in seen]

    plain = [name for name in paths if scannable(root, name)]
    result.missed |= {name for name in paths if name not in plain and (os.path.lexists(root / name) or UNSPELLED in name)}
    keep(keys(tool, root, plain, home))
    large = {name for name in plain if oversized(root / name, tool.known)}
    result.missed |= large
    files, found, missed = scanned(tool, root, [name for name in plain if name not in large])
    result.files += files
    result.missed |= set(missed)
    keep(found)


def public_rules(findings: list[dict], folder: Path) -> None:
    """Returns:
        Nothing; notes the rule id a public text may name: one medusa's own
        files hold, because some scanners build theirs from the scanned line.
    """
    left = {finding["rule"] for finding in findings if finding["rule"] and RULE.fullmatch(finding["rule"])}
    known: set[str] = set()
    for source in sorted(folder.rglob("*")) if left else []:
        if source.suffix in SOURCES and source.is_file():
            text = source.read_text(encoding="utf-8", errors="replace")
            known |= {rule for rule in left - known if rule in text}
    for finding in findings:
        finding["public_rule"] = finding["rule"] if finding["rule"] in known else UNNAMED


def examined(scope: Scope, deadline: int) -> Result:
    result, laptop, medusa, until = Result(), security(), shutil.which("medusa"), time.monotonic() + deadline
    if medusa is None:
        return Result(Stuck("medusa is missing", INSTALL))
    with tempfile.TemporaryDirectory(prefix="kvb-security-cloud-") as scratch:
        work = Path(scratch)
        folder = laptop.package(medusa, work, {**os.environ, "HOME": scratch})
        known = laptop.rules(folder)
        if known is None:
            return Result(Stuck(UNREADABLE, INSTALL, "medusa's own types, exclusions and limits"))
        tool = Tool(medusa, known, f"python3 {shlex.quote(str(SECURITY))} --repo {shlex.quote(str(scope.root))}", until)
        states = [(scope.root, laptop.changed(scope.root, scope.base, []), False)]
        behind, result.missed = exported(scope, work / "last")
        states += [(work / "last", behind, True)] if behind else []
        try:
            for number, state in enumerate(states):
                looked(result, tool, state, work / f"home{number}")
        except Stuck as stuck:
            late = Stuck("the scan ran out of time", f"{tool.again} --deadline {min(2 * deadline, laptop.CEILING)}", stuck.told["detail"])
            result.stuck = late if time.monotonic() >= until else stuck
            result.missed |= {name for root, paths, _ in states for name in paths if stuck.told["reason"] == LEFT_OUT and os.path.lexists(root / name)}
        public_rules(result.findings, folder)
    return result


def private(root: Path) -> Path:
    return FOLDER / f"security-{security().digest(str(root))[:12]}.json"


def written(root: Path, report: dict) -> None:
    FOLDER.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle, fresh = tempfile.mkstemp(dir=FOLDER, prefix="security-")
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        json.dump(report, out, ensure_ascii=False, indent=1)
    os.replace(fresh, private(root))


def earlier(root: Path) -> dict:
    try:
        return json.loads(private(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def reported(scope: Scope, result: Result) -> dict:
    """Returns:
        The full, private result; a false alarm of the scan before stays one
        while its rule, file, line and neighbourhood stay the same.
    """
    judged = {marked(finding): finding["false_alarm"] for finding in earlier(scope.root).get("findings", [])}
    counts, weights = Counter(finding["severity"] for finding in result.findings), security().WEIGHTS
    value = max(0, security().SAFE - sum(weights[severity] * n for severity, n in counts.items()))
    return {
        "root": str(scope.root), "head": scope.head, "base": scope.base, "base_name": scope.named, "files": result.files,
        "security": None if result.stuck else value, "counts": {severity: counts[severity] for severity in weights},
        "stuck": result.stuck.told if result.stuck else None, "not_covered": sorted(result.missed),
        "not_covered_committed": sorted(result.missed & named(scope.root, scope.base, scope.head)) if result.missed else [],
        "findings": [{**finding, "false_alarm": judged.get(marked(finding))} for finding in result.findings],
    }


def uncovered(report: dict) -> list[str]:
    """Returns:
        The public lines about files nobody covers: a committed one by its
        name, which the pull request shows anyway, any other one as a number.
    """
    missed, shown = report["not_covered"], [name for name in report["not_covered_committed"] if name.isprintable()][:SHOWN]
    lines = [f"open: {security().plural(len(missed), 'file')} medusa does not cover; what helps: read by hand what changed there"]
    if shown:
        lines.append(f"  git diff {report['base'][:12]} -- {' '.join(map(shlex.quote, shown))}")
    if len(missed) > len(shown):
        lines.append(f"  {len(missed) - len(shown)} more, named in the private file")
    return lines if missed else []


def severities(report: dict) -> list[str]:
    """Returns:
        The count of each severity; of a scan without a number only what it found so far.
    """
    return [f"{severity} {n}" for severity, n in report["counts"].items() if n or not report["stuck"]]


def counted(report: dict) -> str:
    """Returns:
        The counts as one line without a character a shell expands.
    """
    judged = sum(bool(finding["false_alarm"]) for finding in report["findings"])
    head = f"no number: {report['stuck']['reason']}" if report["stuck"] else f"security {report['security']} %"
    extra = [f"{judged} judged a false alarm"] if judged else []
    extra += [f"{security().plural(len(report['not_covered']), 'file')} not covered"] if report["not_covered"] else []
    return ", ".join([head, *severities(report), *extra])


def public(report: dict) -> list[str]:
    """Returns:
        The lines anybody may read; nothing in them comes from a scanned line.
    """
    stuck, found = report["stuck"], report["findings"]
    since = f" since {report['base'][:12]}, base {report['base_name']}" if report["base"] else ""
    value = "–" if stuck else f"{report['security']} % critical {report['counts']['critical']}"
    lines = [f"🛡️ security {value} (medusa: {', '.join([*severities(report), security().plural(report['files'], 'file')])}{since})"]
    if found:
        lines.append("rules: " + ", ".join(f"{rule} {n}" for rule, n in sorted(Counter(finding["public_rule"] for finding in found).items())))
    alarms = [finding for finding in found if finding["false_alarm"]]
    if alarms:
        lines.append("judged a false alarm, counts until the owner decides:")
        lines += [f"  {finding['public_rule']} {json.dumps(finding['path'])[1:-1]}:{finding['line'] or 0}: {finding['false_alarm']}" for finding in alarms]
    if any(finding["last_commit_only"] for finding in found):
        lines.append("open: your last commit still holds a finding your files do not: commit the fix")
    if stuck:
        lines.append(f"open: {stuck['reason']}" + (f"; what helps: {stuck['command']}" if stuck["command"] else ""))
    return [*lines, *uncovered(report), *following(report)]


def following(report: dict) -> list[str]:
    weighty = sum(bool(security().WEIGHTS[finding["severity"]]) for finding in report["findings"])
    note, lines = counted(report), []
    clean = not weighty and not report["stuck"] and not report["not_covered"]
    if not clean:
        lines.append(f"private, never quote it: ~/{private(Path(report['root'])).relative_to(Path.home())}")
    if weighty:
        question = f"kvb-check-security leaves {security().plural(weighty, 'finding')} open ({note}). Do you accept the risk?"
        lines.append(f'once, after you fixed what is true and judged the rest: cloud-agent ask --way "{WAY}" --operator risk "{question}"')
    return [*lines, f'cloud-agent skill kvb-check-security {"clean" if clean else "open"} "{note}"']


def ended(report: dict) -> int:
    if report["counts"]["critical"]:
        return 1
    if report["stuck"] or report["security"] == security().SAFE:
        return 4 if report["stuck"] or report["not_covered"] else 0
    return 3


def repeats(reason: str, text: str) -> bool:
    low, line = reason.lower(), text.lower()
    return any(low[at:at + QUOTE] in line for at in range(len(low) - QUOTE + 1))


def false_alarm(root: Path, args: argparse.Namespace) -> dict:
    """Returns:
        The last report with the finding marked; exits 2 when it holds none
        such or the change moved on since.
    """
    fail, report = security().fail, earlier(root)
    if not report.get("head") or report["head"] != said(root, "git", "rev-parse", "HEAD"):
        fail("no scan of this commit: scan again first")
    if not args.reason.strip() or not args.reason.isprintable():
        fail("--reason must be one non-empty line")
    chosen = [finding for finding in report["findings"] if (finding["rule"], finding["path"], finding["line"] or 0) == (args.rule, args.path, args.line)]
    if not chosen:
        fail("the last scan holds no finding with this rule, path and line")
    for finding in chosen:
        if not finding["last_commit_only"] and security().fingerprint(root, args.path, finding["line"])[0] != finding["sha1"]:
            fail("the line changed since the scan: scan again first")
        if repeats(args.reason, f"{excerpt(root, finding)}\n{finding['text']}"):
            fail(f"--reason is public and repeats {QUOTE} characters or more of the line: say it in other words")
        finding["false_alarm"] = args.reason.strip()
    return report


def parsed(argv: list[str]) -> argparse.Namespace:
    judging = argv[:1] == ["false-alarm"]
    parser = argparse.ArgumentParser(prog="security.py" + " false-alarm" * judging, description=__doc__.splitlines()[0])
    parser.set_defaults(judging=judging)
    parser.add_argument("--repo", required=True, type=Path)
    for flag, kind in (("--rule", str), ("--path", str), ("--line", int), ("--reason", str)) if judging else ():
        parser.add_argument(flag, required=True, type=kind)
    if not judging:
        parser.add_argument("--deadline", type=security().seconds, default=DEADLINE)
    return parser.parse_args(argv[judging:])


def measured(root: Path, deadline: int) -> dict:
    try:
        scope = scoped(root)
    except Stuck as stuck:
        return reported(Scope(root, "", "", ""), Result(stuck))
    return reported(scope, examined(scope, deadline))


def main(argv: list[str]) -> int:
    args = parsed(argv)
    if not args.repo.is_dir():
        security().fail(f"{args.repo} is not a directory")
    root = Path(security().git(args.repo, "rev-parse", "--show-toplevel").strip())
    try:
        report = false_alarm(root, args) if args.judging else measured(root, args.deadline)
    except security().Stopped as stopped:
        signal.signal(stopped.args[0], signal.SIG_DFL)
        os.kill(os.getpid(), stopped.args[0])
        raise
    written(root, report)
    print("\n".join(public(report)))
    return ended(report)
