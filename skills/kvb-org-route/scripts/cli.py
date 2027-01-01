from __future__ import annotations

import argparse
from pathlib import Path

USAGE = "route.py resolve CLASS --harness HARNESS [--agent NAME] [--package ID] [--files ...] [--busy ...] [--needs ...] [--red] [--planner] [--log D] [--round R] [--branch BRANCH] [--ci-jobs N]"


def parsed(argv: list[str] | None, matrix: Path) -> argparse.Namespace:
    """Args:
        argv: the command line without the program, None for sys.argv.
        matrix: the default of --matrix.

    Returns:
        The namespace of route.py's resolve, session, classes, downgrades or
        downgrade command; exits through argparse on a usage error.
    """
    parser = argparse.ArgumentParser(prog="route.py", description=USAGE)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--matrix", type=Path)
    common.set_defaults(matrix=matrix)
    commands = parser.add_subparsers(dest="command", required=True)
    resolving = commands.add_parser("resolve", parents=[common])
    resolving.add_argument("task_class")
    resolving.add_argument("--harness", required=True)
    resolving.add_argument("--agent")
    resolving.add_argument("--package")
    resolving.add_argument("--files", nargs="*", default=[])
    resolving.add_argument("--busy", nargs="*", default=[])
    resolving.add_argument("--needs", nargs="*", default=[])
    resolving.add_argument("--red", action="store_true")
    resolving.add_argument("--planner", action="store_true")
    resolving.add_argument("--log")
    resolving.add_argument("--round")
    resolving.add_argument("--branch")
    resolving.add_argument("--ci-jobs", type=int)
    recording = commands.add_parser("session", parents=[common])
    recording.add_argument("task")
    recording.add_argument("--harness", required=True)
    recording.add_argument("--agent", required=True)
    recording.add_argument("--url", required=True)
    recording.add_argument("--closed", action="store_true")
    commands.add_parser("classes", parents=[common])
    proposing = commands.add_parser("downgrades", parents=[common])
    proposing.add_argument("--card", action="store_true")
    proposing.add_argument("--dir", type=Path)
    moving = commands.add_parser("downgrade", parents=[common])
    moving.add_argument("task_class")
    moving.add_argument("tier")
    args = parser.parse_args(argv)
    if args.command == "downgrades" and args.card and args.dir is None:
        parser.error("--card needs --dir, the skills repository whose matrix a picked card changes")
    return args
