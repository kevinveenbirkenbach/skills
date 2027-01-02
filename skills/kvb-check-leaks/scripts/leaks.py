"""
Args:
    report: --name --class --owner --where --when [--script]; one open row,
        none when a row of the same name and where exists.
    rotated: --id and --job (a passed rotation job) or --decision (a Not
        needed card the operator answered with the passkey).
    list: every row, [--json] (kept for old callers; the hub answers JSON).
    seed: --register <file>; adds Table A of a rotation register once, a
        rerun adds nothing.
    scan PATH ...: reads each file, a folder file by file, and prints one
        line {"file", "line", "name"} per real secret found; the name says
        what kind of secret it is, never its value. Nothing is posted.

Returns:
    Nothing is posted: each hub call goes to a file of its own, and one line
    {"call", "path", "sha256"} per call is printed; the agent sends each with
    its MCP tool call_prepared, signed by its session key (325), and reads
    the hub's answer there: a refused field is named, never its text.

Exit codes:
    0 prepared or a clean scan, 1 a scan that found a secret, 2 usage error,
    a scan of a path that does not exist or a register without rows.
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import math
import os
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

PREPARED_TOOL = "call_prepared"
TABLE_A = "## Table A"
COLUMNS = ("name", "class", "owner", "where", "when")
MARKUP = re.compile(r"\*\*|`")
FOUND = 1
SCAN_BYTES = 1_000_000
SCAN_FILES = 5000
SHAPES = {
    "token-prefix": re.compile(r"(?<![A-Za-z0-9])(?:gh[opusr]_|github_pat_|glpat-|xox[abposr]-|sk-|hf_|npm_|pypi-|AIza)[A-Za-z0-9_-]{20,}"),
    "aws-key-id": re.compile(r"(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Za-z0-9])"),
    "private-key": re.compile(r"-----(?:BEGIN|END)[ A-Z0-9]{0,40}PRIVATE KEY"),
    "jwt": re.compile(r"(?:(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{8,}|eyJ[A-Za-z0-9_-]{8,512})\.eyJ[A-Za-z0-9_-]{8,}"),
    "url-login": re.compile(r"[A-Za-z][A-Za-z0-9+.-]{0,30}://[^/\s:@'\"]+:[^/\s@'\"]+@"),
}
ASSIGNED = re.compile(r"(?i)(?:pass(?:word|wd)?|secret|token|api[_-]?key|credential)[A-Za-z0-9_.-]{0,64}['\"]?\s{0,8}[:=]\s{0,8}['\"]([A-Za-z0-9+=_/-]{20,})['\"]")
ASSIGNED_NAME = "assigned-secret"
WORD = re.compile(r"[A-Za-z0-9+=_-]{20,}")
HEX = re.compile(r"[0-9a-fA-F-]+")
SWITCHES = 0.3
ENTROPY = 3.5


class Refused(Exception):
    pass


def prepared(tool: str, arguments: dict) -> str:
    """Returns:
        The line {"call", "path", "sha256"} of the file (mode 0600, in the
        temporary folder) that holds the tools/call of the hub's MCP tool,
        as the session's stdio proxy relays it for call_prepared.
    """
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}).encode()
    descriptor, path = tempfile.mkstemp(prefix="kvb-call-", suffix=".json")
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(body)
    return json.dumps({"call": PREPARED_TOOL, "path": path, "sha256": hashlib.sha256(body).hexdigest()})


def cell(text: str) -> str:
    return MARKUP.sub("", text).strip()


def seed_rows(text: str) -> list[dict[str, str]]:
    """Args:
        text: a rotation register: under its TABLE_A heading a Markdown table
            of credential, class, owner agent, where, when and the
            register's own rotated claim.

    Returns:
        One report per data row: name, class (its first word, lower case),
        owner (before any parenthesis), where and when, markup removed. The
        register's rotated claim is never taken: every row starts open.
    """
    section = text.split(TABLE_A, 1)[1].split("\n## ", 1)[0] if TABLE_A in text else ""
    table = [line.strip().strip("|").split("|") for line in section.splitlines() if line.startswith("|")]
    rows = []
    for cells in table[2:]:
        values = dict(zip(COLUMNS, map(cell, cells), strict=False))
        rows.append({**values, "class": values.get("class", "").split(" ")[0].lower(), "owner": values.get("owner", "").split("(")[0].strip()})
    return rows


def kind_of(char: str) -> str:
    return "upper" if char.isupper() else "lower" if char.islower() else "digit" if char.isdigit() else ""


def random_word(word: str) -> bool:
    """Args:
        word: a run of 20 or more WORD characters; dots and slashes end a
            run, so each part of a path or a host name counts on its own.

    Returns:
        Whether it reads as a random token: not hex and dashes alone (a
        digest or a session id names a thing, it unlocks nothing), at least
        two of upper, lower and digit, the kind changing between at least
        SWITCHES of its neighbouring letters and digits, and at least ENTROPY
        bits per character. CamelCase and kebab-case names change kind far
        less often.
    """
    if HEX.fullmatch(word):
        return False
    kinds = [kind for kind in map(kind_of, word) if kind]
    if len(set(kinds)) < 2:
        return False
    switches = sum(one != two for one, two in itertools.pairwise(kinds)) / max(1, len(kinds) - 1)
    entropy = -sum(count / len(word) * math.log2(count / len(word)) for count in Counter(word).values())
    return switches >= SWITCHES and entropy >= ENTROPY


def secret_shaped(text: str) -> bool:
    """Returns:
        Whether text holds what looks like a credential value: a SHAPES match
        or a random_word() anywhere in it. The hub loads this function from
        the installed skill to refuse a leak report field it matches.
    """
    return any(shape.search(text) for shape in SHAPES.values()) or any(random_word(word) for word in WORD.findall(text))


def hex_key(word: str) -> bool:
    """Returns:
        Whether word is one hex run with letters and digits, which a shown
        text of a person never holds as the digest random_word() lets pass.
    """
    return HEX.fullmatch(word) is not None and any(map(str.isdigit, word)) and any(map(str.isalpha, word))


def secret_spans(text: str) -> list[tuple[int, int]]:
    """Returns:
        The [start, end) of every part of text to cover where it is shown:
        each SHAPES match, a private key through the end of text, each
        random_word() and each hex_key(). The hub loads this function from the
        installed skill to cover the keys in the notes of its accounts.
    """
    shaped = [(found.start(), len(text) if name == "private-key" else found.end()) for name, shape in SHAPES.items() for found in shape.finditer(text)]
    words = [found.span() for found in WORD.finditer(text) if random_word(found.group()) or hex_key(found.group())]
    return sorted(shaped + words)


def line_findings(text: str) -> list[str]:
    """Args:
        text: one line of a file.

    Returns:
        The SHAPES names that match it, then ASSIGNED_NAME when a secret-named
        key is assigned a random_word() literal; code that only reads a
        secret, os.environ["TOKEN"], matches none.
    """
    found = [name for name, shape in SHAPES.items() if shape.search(text)]
    return found + ([ASSIGNED_NAME] if any(random_word(value) for value in ASSIGNED.findall(text)) else [])


def scanned_files(paths: list[Path]) -> list[Path]:
    """Returns:
        Each path that is a file, and the files under each folder, at most
        SCAN_FILES; a path that does not exist yet holds nothing to scan.
    """
    files = []
    for path in paths:
        if path.is_dir():
            files += sorted(item for item in path.rglob("*") if item.is_file())
        elif path.is_file():
            files.append(path)
    return files[:SCAN_FILES]


def findings(paths: list[Path]) -> list[dict]:
    """Args:
        paths: the files and folders a task needs.

    Returns:
        One {"file", "line", "name"} per secret line_findings() names, in file
        and line order; a binary file or one larger than SCAN_BYTES is
        skipped. No value ever leaves this function.
    """
    found = []
    for path in scanned_files(paths):
        try:
            if path.stat().st_size > SCAN_BYTES:
                continue
            data = path.read_bytes()
        except OSError:
            continue
        if b"\0" in data:
            continue
        for number, text in enumerate(data.decode("utf-8", "replace").splitlines(), start=1):
            found += [{"file": str(path), "line": number, "name": name} for name in line_findings(text)]
    return found


def parsed(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Report, close and list leaked credentials in the hub's Leaked credentials tab (requirement 276).")
    sub = parser.add_subparsers(dest="command", required=True)
    report = sub.add_parser("report")
    for name in COLUMNS:
        report.add_argument(f"--{name}", required=True)
    report.add_argument("--script", default="")
    rotated = sub.add_parser("rotated")
    rotated.add_argument("--id", required=True)
    closer = rotated.add_mutually_exclusive_group(required=True)
    closer.add_argument("--job")
    closer.add_argument("--decision")
    listing = sub.add_parser("list")
    listing.add_argument("--json", action="store_true")
    seed = sub.add_parser("seed")
    seed.add_argument("--register", required=True, type=Path)
    scan = sub.add_parser("scan")
    scan.add_argument("paths", nargs="+", type=Path)
    return parser.parse_args(argv)


def run(args: argparse.Namespace) -> str:
    if args.command == "report":
        fields = {name: getattr(args, name) for name in COLUMNS}
        return prepared("credential_leak_report", {**fields, **({"script": args.script} if args.script else {})})
    if args.command == "rotated":
        kind, ref = ("job", args.job) if args.job else ("decision", args.decision)
        return prepared("credential_rotated", {"id": args.id, kind: ref})
    if args.command == "list":
        return prepared("credential_leak_list", {})
    rows = seed_rows(args.register.read_text(encoding="utf-8"))
    if not rows:
        raise Refused(f"{args.register} holds no {TABLE_A} rows")
    return "\n".join(prepared("credential_leak_report", row) for row in rows)


def main(argv: list[str]) -> int:
    args = parsed(argv)
    if args.command == "scan":
        missing = [str(path) for path in args.paths if not path.exists()]
        if missing:
            print(f"leaks: nothing scanned, no such path: {', '.join(missing)}", file=sys.stderr)
            return 2
        found = findings(args.paths)
        for item in found:
            print(json.dumps(item))
        return FOUND if found else 0
    try:
        print(run(args))
    except (Refused, OSError) as error:
        print(f"leaks: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
