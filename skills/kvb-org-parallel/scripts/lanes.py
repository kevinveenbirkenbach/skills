#!/usr/bin/env python3
"""
Args:
    teardown TASK --scratch DIR --logs DIR --message FILE [--running]: tears
        down the lane folder of TASK, lane_dir() of the session scratchpad
        DIR, after the lane handed back with its final message FILE: copies
        each file or folder the message cites by absolute path from inside
        the lane folder to <--logs>/lanes/<slug>/, keeping its path below the
        folder, then removes the folder. With --running, the lane's
        background work still runs: nothing is copied or removed.

Returns:
    One line `copied <from> -> <to>` per copied log, then `removed <folder>`,
    `kept <folder>: ...` or `absent <folder>`.

Exit codes:
    0 removed or absent, 2 usage error or a copy or removal that failed (the
    folder stays), 3 kept for --running.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

LANES = "lanes"
USAGE, KEPT = 2, 3
CITED = re.compile(r"(?<![\w.~])/[^\s'\"`<>|;,()\[\]]+")
TRAILING = ".:"


class Usage(Exception):
    pass


def slug(task: str) -> str:
    """Raises:
        Usage: task is empty or a part of it is `.` or `..`.
    """
    parts = task.split("/")
    if not task or any(part in ("", ".", "..") for part in parts):
        raise Usage(f"task {task!r} names no lane folder")
    return "-".join(parts)


def lane_dir(scratch: Path, task: str) -> Path:
    """Returns:
        <scratch>/lanes/<slug of task>/, the only folder a lane of task keeps
        its copies, mutants and negative controls in.
    """
    return scratch / LANES / slug(task)


def cited(text: str) -> list[Path]:
    """Returns:
        Every absolute path text names, in order, without repeats.
    """
    return list(dict.fromkeys(Path(match.rstrip(TRAILING)) for match in CITED.findall(text)))


def inside(path: Path, folder: Path) -> bool:
    return path.is_relative_to(folder) and path != folder


def rescue(lane: Path, logs: Path, paths: list[Path]) -> list[tuple[Path, Path]]:
    """Args:
        lane: the lane folder.
        logs: the folder cited logs of this lane are copied to.
        paths: the absolute paths the hand-back cites.

    Returns:
        Each copied path and its copy.
    """
    copied = []
    for named in paths:
        path = named.parent.resolve() / named.name
        if not inside(path, lane) or not path.exists():
            continue
        target = logs / path.relative_to(lane)
        target.parent.mkdir(parents=True, exist_ok=True)
        if path.is_dir():
            shutil.copytree(path, target, symlinks=True, dirs_exist_ok=True)
        else:
            shutil.copy2(path, target, follow_symlinks=False)
        copied.append((path, target))
    return copied


def teardown(scratch: Path, task: str, logs: Path, message: str, running: bool) -> tuple[list[str], int]:
    """Returns:
        The report lines and the exit code.

    Raises:
        Usage: from slug(), or logs lies in the lane folder.
        OSError: a copy or the removal failed.
    """
    lane = lane_dir(scratch.resolve(), task)
    if running:
        return [f"kept {lane}: the lane's background work still runs; tear down after it reports"], KEPT
    if not lane.exists():
        return [f"absent {lane}"], 0
    if logs.is_relative_to(lane):
        raise Usage(f"--logs {logs} lies in the lane folder {lane}, which the teardown removes")
    copied = rescue(lane, logs / LANES / slug(task), cited(message))
    shutil.rmtree(lane)
    return [*(f"copied {path} -> {target}" for path, target in copied), f"removed {lane}"], 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="lanes.py", description="Tear down a lane's scratch folder after its hand-back (requirement 413).")
    commands = parser.add_subparsers(dest="command", required=True)
    down = commands.add_parser("teardown")
    down.add_argument("task")
    down.add_argument("--scratch", type=Path, required=True)
    down.add_argument("--logs", type=Path, required=True)
    down.add_argument("--message", type=Path, required=True)
    down.add_argument("--running", action="store_true")
    args = parser.parse_args(argv)
    try:
        lines, code = teardown(args.scratch, args.task, args.logs.resolve(), args.message.read_text(encoding="utf-8", errors="replace"), args.running)
    except (Usage, OSError) as error:
        print(f"lanes: {error}", file=sys.stderr)
        return USAGE
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
