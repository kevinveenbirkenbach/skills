#!/usr/bin/env python3
"""
Args:
    scan --config FILE: lists, as JSON, the sidetree clones that may go: each
        folder directly below a root of FILE with its own .git folder whose
        HEAD a line of FILE contains, whose `git status --porcelain
        --untracked-files=all` is empty, that no objects/info/alternates file
        below the roots points into, and whose last commit is older than
        ttl_days; each with path, size in bytes, line and last commit date.
    card --config FILE [--session NAME]: adds one decision card through
        kvb-org-operator's operator.py that lists every clone of scan with
        its size, line and last commit date, its command the delete below;
        no clone, no card.
    delete --config FILE PATH ...: after the operator's pick, removes
        exactly the PATHs, when a fresh scan still lists each; else removes
        none.
    FILE: the gc configuration, a JSON object with ttl_days (a positive
        number), roots (absolute folders) and lines (branch names). A line
        is looked up in the clone's origin when that is a local folder, else
        as refs/remotes/origin/<line> of the clone.

Exit codes:
    0 done, 1 refused: delete of a path a fresh scan does not list, 2 usage
    error or a configuration without ttl_days, roots or lines.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

OPERATOR = Path(__file__).resolve().parents[2] / "kvb-org-operator" / "scripts" / "operator.py"
DAY = 86400
MIB = 2**20
REFUSED, USAGE = 1, 2
PICKS = ("Keep them all", "Remove the listed clones")
ALTERNATES = Path("objects") / "info" / "alternates"


class Usage(Exception):
    pass


class Refused(Exception):
    pass


class Config(NamedTuple):
    ttl_days: float
    roots: list[Path]
    lines: list[str]


class Clone(NamedTuple):
    path: Path
    size: int
    line: str
    last: str


def config_of(path: Path) -> Config:
    """Raises:
        Usage: the file cannot be read, or lacks a positive ttl_days, a list
            of absolute existing roots or a list of lines.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise Usage(f"the gc configuration {path} cannot be read: {error}") from error
    data = data if isinstance(data, dict) else {}
    ttl, roots, lines = data.get("ttl_days"), data.get("roots"), data.get("lines")
    checks = (
        (positive(ttl), "ttl_days, a positive number of days"),
        (listed(roots, lambda root: os.path.isabs(root) and os.path.isdir(root)), "roots, absolute existing folders"),
        (listed(lines, bool), "lines, branch names"),
    )
    missing = [what for fits, what in checks if not fits]
    if missing:
        raise Usage(f"the gc configuration {path} lacks {'; '.join(missing)}; there is no default")
    return Config(float(ttl), [Path(root).resolve() for root in roots], lines)


def positive(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


def listed(value: object, fits) -> bool:
    """Args:
        value: a configuration value.
        fits: the test each string of value must pass.

    Returns:
        Whether value is a non-empty list of strings that fit.
    """
    return isinstance(value, list) and bool(value) and all(isinstance(item, str) and fits(item) for item in value)


def git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)


def clones(roots: list[Path]) -> list[Path]:
    return sorted({child for root in roots for child in root.iterdir() if not child.is_symlink() and (child / ".git").is_dir()})


def pointed(roots: list[Path]) -> list[tuple[Path, Path]]:
    """Returns:
        Each objects/info/alternates file below the roots with each object
        folder it names, resolved.
    """
    found = []
    for root in roots:
        for folder, names, _ in os.walk(root):
            file = Path(folder) / ALTERNATES
            if file.is_file():
                lines = file.read_text(encoding="utf-8", errors="replace").splitlines()
                found += [(file, (file.parents[1] / line.strip()).resolve()) for line in lines if line.strip() and not line.startswith("#")]
            names[:] = [name for name in names if name != "objects"]
    return found


def line_of(clone: Path, head: str, lines: list[str]) -> str | None:
    origin = git(clone, "config", "--get", "remote.origin.url").stdout.strip()
    local = origin and os.path.isdir(origin)
    repo = Path(origin) if local else clone
    for line in lines:
        ref = f"refs/heads/{line}" if local else f"refs/remotes/origin/{line}"
        if git(repo, "merge-base", "--is-ancestor", head, ref).returncode == 0:
            return line
    return None


def size_of(path: Path) -> int:
    return sum(os.lstat(Path(folder) / name).st_size for folder, _, names in os.walk(path) for name in names)


def verdict(clone: Path, config: Config, links: list[tuple[Path, Path]], now: float) -> tuple[str | None, str, str]:
    """Returns:
        Why the clone stays, None when it may go; its line and its last
        commit date.
    """
    if any(target.is_relative_to(clone) and not file.is_relative_to(clone) for file, target in links):
        return "an alternates file points into it", "", ""
    status = git(clone, "status", "--porcelain", "--untracked-files=all")
    if status.returncode or status.stdout.strip():
        return "it holds changed or untracked files", "", ""
    head = git(clone, "rev-parse", "--verify", "HEAD").stdout.strip()
    line = line_of(clone, head, config.lines) if head else None
    if line is None:
        return "no line contains its HEAD", "", ""
    stamp = int(git(clone, "log", "-1", "--format=%ct", head).stdout.strip() or now)
    last = datetime.fromtimestamp(stamp, UTC).strftime("%Y-%m-%d")
    if now - stamp < config.ttl_days * DAY:
        return f"its last commit is younger than {config.ttl_days:g} days", line, last
    return None, line, last


def scan(config: Config, now: float) -> tuple[list[Clone], dict[Path, str]]:
    """Returns:
        The clones that may go and the reason each other clone stays.
    """
    links, found, kept = pointed(config.roots), [], {}
    for clone in clones(config.roots):
        reason, line, last = verdict(clone.resolve(), config, links, now)
        if reason:
            kept[clone] = reason
        else:
            found.append(Clone(clone, size_of(clone), line, last))
    return found, kept


def card_argv(config_path: Path, config: Config, found: list[Clone], now: float) -> list[str]:
    listed = "; ".join(f"{clone.path} ({clone.size / MIB:.1f} MiB, in {clone.line}, last commit {clone.last})" for clone in found)
    total = sum(clone.size for clone in found) / MIB
    command = shlex.join([sys.executable, str(Path(__file__).resolve()), "delete", "--config", str(config_path), *(str(clone.path) for clone in found)])
    reason = f"{len(found)} sidetree clones, {total:.1f} MiB, merged, clean, unreferenced and older than {config.ttl_days:g} days: {listed}"
    slug = "gc-sidetrees-" + datetime.fromtimestamp(now, UTC).strftime("%Y%m%d-%H%M%S")
    return [sys.executable, str(OPERATOR), "add", slug, "--dir", str(config.roots[0]), "--command", command, "--check", "decision",
            "--reason", reason, *(word for pick in PICKS for word in ("--option", pick))]


def delete(config: Config, paths: list[Path], now: float) -> list[Path]:
    """Raises:
        Refused: a path a fresh scan does not list; nothing is removed then.
    """
    found = {clone.path.resolve() for clone in scan(config, now)[0]}
    asked = [path.resolve() for path in paths]
    stale = [str(path) for path in asked if path not in found]
    if stale:
        raise Refused(f"a fresh scan no longer lists {', '.join(stale)}; nothing removed")
    for path in asked:
        shutil.rmtree(path)
    return asked


def parsed(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="sweep.py", description="Propose stale sidetree clones for deletion (requirement 413).")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("scan", "card", "delete"):
        sub = commands.add_parser(name)
        sub.add_argument("--config", type=Path, required=True)
    commands.choices["card"].add_argument("--session")
    commands.choices["delete"].add_argument("paths", nargs="+", type=Path)
    return parser.parse_args(argv)


def run(args: argparse.Namespace, config: Config, now: float) -> str:
    """Returns:
        What the command printed for the operator.

    Raises:
        Refused: from delete().
        OSError: operator.py or a removal failed.
    """
    if args.command == "delete":
        return "\n".join(f"removed {path}" for path in delete(config, args.paths, now))
    found, kept = scan(config, now)
    if args.command == "scan":
        return json.dumps({"candidates": [{**clone._asdict(), "path": str(clone.path)} for clone in found], "kept": {str(path): why for path, why in kept.items()}}, indent=2)
    if not found:
        return "no stale sidetree clone; no card"
    argv = [*card_argv(args.config.resolve(), config, found, now), *(["--session", args.session] if args.session else [])]
    done = subprocess.run(argv, capture_output=True, text=True, check=False)
    if done.returncode:
        raise OSError(f"operator.py add failed with exit {done.returncode}: {' '.join(done.stderr.split())}")
    return done.stdout.strip()


def main(argv: list[str]) -> int:
    args = parsed(argv)
    try:
        print(run(args, config_of(args.config), time.time()))
    except Refused as error:
        print(f"sweep: refused: {error}", file=sys.stderr)
        return REFUSED
    except (Usage, OSError) as error:
        print(f"sweep: {error}", file=sys.stderr)
        return USAGE
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
