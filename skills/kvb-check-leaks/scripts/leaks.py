"""
Args:
    report: --name --class --owner --where --when [--script]; one open row,
        none when a row of the same name and where exists.
    rotated: --id and --job (a passed rotation job) or --decision (a Not
        needed card the operator answered with the passkey).
    list: every row, [--json] (kept for old callers; the hub answers JSON).
    seed: --register <file>; adds Table A of a rotation register once, a
        rerun adds nothing.

Returns:
    Nothing is posted: each hub call goes to a file of its own, and one line
    {"call", "path", "sha256"} per call is printed; the agent sends each with
    its MCP tool call_prepared, signed by its session key (325), and reads
    the hub's answer there: a refused field is named, never its text.

Exit codes:
    0 prepared, 2 usage error or a register without rows.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

PREPARED_TOOL = "call_prepared"
TABLE_A = "## Table A"
COLUMNS = ("name", "class", "owner", "where", "when")
MARKUP = re.compile(r"\*\*|`")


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
    try:
        print(run(args))
    except (Refused, OSError) as error:
        print(f"leaks: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
