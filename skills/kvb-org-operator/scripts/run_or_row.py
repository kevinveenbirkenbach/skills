#!/usr/bin/env python3
"""
Args:
    <slug> --kind <queue kind> --task <task> --reason "<why>"
        [--dir <abs dir>] -- <argv ...>: a step that needs outside access
        (push, install, Docker, gh with write). A free agent runs argv at
        once through the queue runner, `queue.py hold --kind <kind> --task
        <task> -- argv` in --dir. Any other mode (guarded, partly guarded,
        unknown or unset) adds the same command as a `CLI ONLY` operator
        row, `operator.py add <slug> --cli`, which the operator runs in a
        terminal.

Environment:
    KVB_MODE: the session's observed mode (kvb-org-organize agent_mode.py).
    KVB_SKILLS: the skills folder holding kvb-org-queue and
        kvb-org-operator, default the one holding this script's skill.

Returns:
    The exit code of queue.py hold for a free agent; ROWED once the row is
    added, since nothing ran yet; the exit code of operator.py add when it
    refused the row.
"""

from __future__ import annotations

import os
import sys

sys.path.sort(key=lambda entry: os.path.realpath(entry) == os.path.dirname(os.path.realpath(__file__)))

import argparse
import shlex
import subprocess
from pathlib import Path

FREE = "free"
ROWED = 75
QUEUE = "kvb-org-queue/scripts/queue.py"
OPERATOR = "kvb-org-operator/scripts/operator.py"
CLI_ONLY = "CLI ONLY"


def skills_root() -> Path:
    return Path(os.environ.get("KVB_SKILLS") or Path(__file__).resolve().parents[2])


def planned(args: argparse.Namespace, command: list[str], mode: str, root: Path) -> tuple[list[str], str]:
    """Args:
        args: the parsed options before "--".
        command: the step's argv after "--".
        mode: KVB_MODE, "" when unset.
        root: skills_root().

    Returns:
        The argv to run and the folder to run it in: the queue hold of
        command for FREE, else the operator row of the same command.
    """
    if mode == FREE:
        return [sys.executable, str(root / QUEUE), "hold", "--kind", args.kind, "--task", args.task, "--", *command], args.dir
    row = [sys.executable, str(root / OPERATOR), "add", args.slug, "--dir", args.dir, "--command", shlex.join(command),
           "--reason", f"{CLI_ONLY}: {args.reason}", "--check", "manual", "--cli"]
    return row, args.dir


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(prog="run_or_row.py", description="Run a step that needs outside access, or hand it to the operator (requirement 283).")
    cli.add_argument("slug")
    cli.add_argument("--kind", required=True)
    cli.add_argument("--task", required=True)
    cli.add_argument("--reason", required=True)
    cli.add_argument("--dir", default=os.getcwd())
    return cli


def main(argv: list[str] | None = None) -> int:
    words = sys.argv[1:] if argv is None else argv
    if "--" not in words or words.index("--") == len(words) - 1:
        print("run_or_row.py: give the step's argv after --", file=sys.stderr)
        return 2
    cut = words.index("--")
    args, command = parser().parse_args(words[:cut]), words[cut + 1 :]
    mode = os.environ.get("KVB_MODE", "")
    step, where = planned(args, command, mode, skills_root())
    done = subprocess.run(step, cwd=where, check=False)
    if mode == FREE or done.returncode != 0:
        return done.returncode
    print(f"run_or_row.py: {mode or 'unknown'} agent, the operator runs it: row operator/{args.slug} added", flush=True)
    return ROWED


if __name__ == "__main__":
    sys.exit(main())
