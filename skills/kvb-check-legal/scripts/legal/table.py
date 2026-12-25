"""The short tables a report of scope.py is shown as."""

from __future__ import annotations

from collections import Counter

ROWS = 30
NAMED = 6
UNSEEN = (
    "copies without a mark, personal data, brand names in a text, hosts named without https://, container images, CI actions, "
    "and packages that a Dockerfile, a workflow or a script installs itself (pip install, npm install -g, # /// script)"
)


def cell(text: str) -> str:
    """Returns:
        The text as code on one line, so that a name or a licence of
        strangers can carry no link, picture or mention into a report.
    """
    plain = "".join(char if char.isprintable() else " " for char in text).replace("`", "'").replace("|", "\\|")
    return f"`{plain}`" if plain else "-"


def file_table(rows: list[dict]) -> list[str]:
    """Returns:
        The rows by kind, unread ones first, with one line for those that
        differ in nothing but their line.
    """
    lines = ["| What | Change | Where | Detail |", "| --- | --- | --- | --- |"]
    alike: dict[str, dict[tuple[str, str, str], list[int]]] = {row["kind"]: {} for row in rows}
    for row in sorted(rows, key=lambda row: not row["unread"]):
        detail = f"not read: {row['unread']}" if row["unread"] else row["detail"]
        alike[row["kind"]].setdefault((row["change"], row["path"], detail), []).append(row["line"])
    for kind, each in alike.items():
        lines += [f"| {kind} | {changed} | {cell(path + (f':{at[0]}' if at[0] else ''))} | {cell(detail)}{times(at)} |" for (changed, path, detail), at in list(each.items())[:ROWS]]
        lines += [f"| {kind} | | {len(each) - ROWS} more rows | shown with --json |"] if len(each) > ROWS else []
    return lines


def times(at: list[int]) -> str:
    return f" ({len(at)} times)" if len(at) > 1 else ""


def package_table(rows: list[dict]) -> list[str]:
    lines = ["| Package | Old | New | Named in | Licence | Read from |", "| --- | --- | --- | --- | --- | --- |"]
    for row in rows:
        facts = (f"{row['registry']} {row['name']}", row["old"], version_of(row), ", ".join(f"{path} ({part})" for path, part in row["where"]), licence_of(row), row["read_from"])
        lines.append(f"| {' | '.join(map(cell, facts))} |")
    return lines


def version_of(row: dict) -> str:
    if row["exact"] or not row["new"]:
        return row["new"] or row["asked"]
    return f"{row['new']}, the newest today that fits {row['asked'] if row['asked'] else 'any'}"


def licence_table(rows: list[dict]) -> list[str]:
    """Returns:
        One line per licence, the rarest first, so that every licence of many
        packages stays in sight.
    """
    lines = ["| Licence | Packages | Names |", "| --- | --- | --- |"]
    for licence, count in sorted(Counter(map(licence_of, rows)).items(), key=lambda entry: entry[1]):
        names = [f"{row['registry']} {row['name']} {version_of(row)}" for row in rows if licence_of(row) == licence]
        more = f" and {count - NAMED} more, shown with --json" if count > NAMED else ""
        lines.append(f"| {cell(licence)} | {count} | {', '.join(map(cell, names[:NAMED]))}{more} |")
    return lines


def licence_of(row: dict) -> str:
    if not row["not_read"]:
        return row["licence"]
    known = f"{row['licence']}; " if row["licence"] else ""
    return f"{known}not read: {row['not_read']}" + (f"; its source is {row['project']}" if row["project"] else "")


def shown(report: dict) -> str:
    span = f"{report['changed_files']} changed files, {report['base'][:10]}..{report['head'][:10]}"
    left = f"; {len(report['uncommitted'])} uncommitted files were not looked at" if report["uncommitted"] else ""
    if not report["in_scope"]:
        return f"advocate: nothing licence-relevant in {span}{left}; not seen by this script: {UNSEEN}"
    unread = sum(bool(row["unread"]) for row in report["rows"]) + sum(bool(row["not_read"]) for row in report["packages"])
    parts = [f"to judge in {span}: {len(report['rows'])} rows, {len(report['packages'])} new or raised packages, {unread} not read{left}"]
    parts += ["\n".join(file_table(report["rows"]))] if report["rows"] else []
    if report["packages"]:
        table = licence_table if len(report["packages"]) > ROWS else package_table
        parts.append("\n".join(table(report["packages"])))
    return "\n\n".join([*parts, f"Not seen by this script: {UNSEEN}."])
