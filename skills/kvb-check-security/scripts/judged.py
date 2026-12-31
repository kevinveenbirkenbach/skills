"""The findings of a report, and those a person accepted before."""

from __future__ import annotations

import argparse
import datetime
import fcntl
import json
import re
from collections.abc import Callable
from pathlib import Path

import accepts
from scanbase import Unreadable, digest, fail, git, in_cloud, watch
from scanfiles import located

WEIGHTS = {"critical": 50, "high": 25, "medium": 10, "low": 2, "info": 0}
REACH = 2
ASIDE = "-raw-payloads"
WAIVED = {"MEDUSA-MM-SCAN-058": "PLA", "MEDUSA-WM-SCAN-354": "ELS"}
SHA1 = re.compile(r"[0-9a-f]{40}")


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


def accepted(listings: tuple[Path, ...], wanted: Callable[[dict], bool]) -> set[accepts.Row]:
    """Args:
        wanted: says of a row whether it counts.
    """
    try:
        return set(accepts.rows(listings, wanted))
    except ValueError as error:
        fail(str(error))


def accepting(argv: list[str]) -> tuple[argparse.ArgumentParser, argparse.Namespace]:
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
    return parser, args


def context_of(parser: argparse.ArgumentParser, args: argparse.Namespace, root: Path) -> str | None:
    """Returns:
        the context of the reviewed line, None without --line; a line that is not the reviewed one or is not
        the only one ends the run.
    """
    if args.line is not None:
        sha1, context = fingerprint(root, args.path, args.line)
        if sha1 != args.sha1:
            parser.error(f"--sha1 is not the sha1 of line {args.line} of {args.path}; run the scan again and take both from its finding")
        return context
    try:
        rows = (root / args.path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    twins = sum(digest(row.strip()) == args.sha1 for row in rows)
    if twins > 1:
        parser.error(f"the line occurs {twins} times in {args.path}; name the reviewed one with --line")
    return None


def accept(argv: list[str]) -> int:
    if in_cloud():
        fail("accepting is the owner's decision; list what you judged with `security.py false-alarm`, see cloud.md")
    parser, args = accepting(argv)
    root = git(Path(args.repo), "rev-parse", "--show-toplevel").strip()
    context = context_of(parser, args, Path(root))
    date = datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")
    repository = accepts.names(Path(root))[0]
    rows = [
        {
            "id": digest("\t".join([repository, rule, args.path, args.sha1, *([context] if context else [])])), "rule": rule,
            "path": args.path, "sha1": args.sha1, **({"context": context} if context else {}),
            "reason": args.reason, "repo": root, "repository": repository, "date": date,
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


def ordered(found: list[dict]) -> list[dict]:
    rank = list(WEIGHTS)
    return sorted(found, key=lambda f: (rank.index(f["severity"]), f["path"], f["line"] or 0))


def report_of(reports: Path) -> tuple[str, list, dict]:
    """Returns:
        the name of medusa's only report, its findings as medusa wrote them and its `scan_summary`.
    """
    files = [path for path in sorted(reports.glob("medusa-scan-*.json")) if not path.stem.endswith(ASIDE)] if reports.is_dir() else []
    if len(files) != 1:
        raise Unreadable(f"{len(files)} medusa-scan-*.json in {reports}, not one")
    try:
        report = json.loads(files[-1].read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise Unreadable(f"{files[-1].name}: {error}") from None
    entries = report.get("findings") if isinstance(report, dict) else None
    if not isinstance(entries, list):
        raise Unreadable(f"{files[-1].name} holds no findings list")
    return files[-1].name, entries, counted(files[-1].name, report.get("scan_summary"))


def counted(label: str, summary: object) -> dict:
    """Returns:
        the `scan_summary` of the report named label, once it holds both counts.
    """
    if not isinstance(summary, dict) or any(type(summary.get(k)) is not int for k in ("files_scanned", "lines_scanned")):
        raise Unreadable(f"{label} holds no files_scanned and lines_scanned counts")
    return summary


def finding(entry: dict, severity: str, tree: Path, names: dict[str, str]) -> dict | None:
    """Args:
        entry: a finding as medusa wrote it.
        severity: one of WEIGHTS.

    Returns:
        the finding at its repository path, None for a WAIVED false hit.
    """
    line = entry.get("line") if isinstance(entry.get("line"), int) else None
    scratch = located(entry["file"], tree)
    rule = entry.get("rule_id") if isinstance(entry.get("rule_id"), str) else None
    if rule in WAIVED and waived(rule, source_line(tree, scratch, line)):
        return None
    sha1, context = fingerprint(tree, scratch, line)
    path = scratch
    if scratch in names:
        path = names[scratch]
    return {"severity": severity, "rule": rule, "path": path, "line": line, "sha1": sha1, "context": context}


def findings(reports: Path, tree: Path, names: dict[str, str]) -> tuple[list[dict], dict]:
    """Returns:
        the findings of medusa's report at their repository paths and its `scan_summary`.
    """
    label, entries, summary = report_of(reports)
    found = []
    for entry in entries:
        severity = str(entry.get("severity", "")).lower() if isinstance(entry, dict) else ""
        if severity not in WEIGHTS:
            raise Unreadable(f"{label}: a finding without a known severity")
        if not isinstance(entry.get("file"), str) or not entry["file"]:
            raise Unreadable(f"{label}: a finding without its file")
        found.append(finding(entry, severity, tree, names))
    return ordered([one for one in found if one is not None]), summary
