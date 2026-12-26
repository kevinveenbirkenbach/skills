"""
Args:
    TASK --class CLASS --objective TEXT --results TEXT ... --files PATH ...
        --claims TEXT ... --busy [PATH ...] --caller MODEL --scratch DIR
        [--red]:
        what brief.py takes in a cloud session, which has no register and no
        memory: prints the brief of the subagent that works lane TASK in its
        worktree <DIR>/trees/<slug> on branch lane/<slug>. DIR is absolute;
        the files are relative to the repository root; --busy names the files
        of the lanes that run already, nothing for the first one, --caller
        the model that spawns; --red moves a lane of a checked class that
        came back red one tier up.

Exit codes:
    0 printed, 1 refused: a lane whose files a running one touches, more than
    LANES lanes at once, or a worktree that is missing, on another branch or
    not clean; 2 usage error.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import subprocess
import sys
from pathlib import Path, PurePosixPath
from types import ModuleType

SCRIPTS = Path(__file__).resolve().parent
ROUTE = SCRIPTS.parents[1] / "kvb-org-route" / "scripts" / "route.py"
SCORE = SCRIPTS.parents[1] / "kvb-check-score" / "scripts" / "score.py"
LANES = 3
PREFIX = "lane/"
REFUSED, USAGE = 1, 2
LIMITS = (
    "Work only in {tree}: your shell starts in another folder, so use absolute paths and `git -C {tree}`.",
    "Commit on {branch} only; never push, merge, rebase or tag, and write nothing on GitHub: the agent that sent you joins your branch.",
    "Start no subagents of your own. Ask nothing: take the way that can be undone and name it under Residuals.",
    "Explore code through the codebase-memory-mcp graph first where it is set up, grep and read after.",
    "Never print or commit a credential: name a leak and where it is, never its value.",
    "Evidence: targeted tests, a test for the new behaviour and a negative control that fails without the change; before and after numbers from one source.",
    "Write nothing outside {tree}, {lane} and {logs}. Copies, mutants and negative controls go to {lane}: leave them there, it is removed after your hand-back. Logs your report cites go to {logs}, each name starting with the last part of your branch.",
)
ANSWER = "End your final message with this block of at most {lines} lines, and put the same lines into the body of your last commit; each label starts a line of its own, no line in between is blank, and one blank line parts it from trailers:"


class Refused(Exception):
    pass


def load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_cloud_{name}", SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


HANDBACK, FOLDERS = load("handback"), load("lanes")


def git(tree: Path, *args: str) -> str:
    """Raises:
        Refused: git fails in tree or cannot start there.
    """
    try:
        done = subprocess.run(["git", "-C", str(tree), *args], capture_output=True, text=True, check=False)
    except OSError as error:
        raise Refused(f"git cannot start: {error}") from error
    if done.returncode:
        raise Refused(f"git {args[0]} in {tree}: {' '.join(done.stderr.split())}")
    return done.stdout.strip()


def standing(tree: Path) -> int:
    """Returns:
        How many lane worktrees stand: on a lane branch, or beside tree on
        any commit; one whose folder is gone does not count.
    """
    entries = [entry.split("\n") for entry in git(tree, "worktree", "list", "--porcelain").split("\n\n")]
    folders = [(Path(lines[0].removeprefix("worktree ")), any(line.startswith(f"branch refs/heads/{PREFIX}") for line in lines)) for lines in entries]
    return sum(folder.is_dir() and (lane or folder.parent == tree.parent) for folder, lane in folders)


def lane_commit(tree: Path, branch: str) -> str:
    """Returns:
        The commit the lane starts from.

    Raises:
        Refused: tree is no worktree of its own on branch, holds changes, or
            more than LANES lane worktrees stand.
    """
    if not tree.is_dir():
        raise Refused(f"no worktree {tree}: git worktree add -b {branch} {tree} HEAD")
    found = git(tree, "branch", "--show-current")
    if Path(git(tree, "rev-parse", "--show-toplevel")) != tree or found != branch:
        raise Refused(f"{tree} is no worktree on {branch}, it stands on {found if found else 'no branch'}")
    if git(tree, "status", "--porcelain"):
        raise Refused(f"{tree} holds changes no commit has")
    lanes = standing(tree)
    if lanes > LANES:
        raise Refused(f"{lanes} lanes stand, at most {LANES} at once: join and remove one first")
    return git(tree, "rev-parse", "HEAD")


def routed(args: argparse.Namespace) -> list[str]:
    """Returns:
        The model and effort lines route.py resolve prints for the lane; none
        without kvb-org-route, which stderr says.

    Raises:
        FOLDERS.Usage: route.py knows no such class or caller.
        Refused: it fails otherwise, or finds the files not disjoint.
    """
    if not ROUTE.is_file():
        print("brief: kvb-org-route is not installed: spawn on your own model and compare the files of the lanes yourself", file=sys.stderr)
        return []
    argv = [sys.executable, "-I", str(ROUTE), "resolve", args.task_class, "--harness", "claude-code", "--caller", args.caller, "--files", *args.files, "--busy", *args.busy, *(["--red"] if args.red else [])]
    done = subprocess.run(argv, capture_output=True, text=True, check=False)
    lines = done.stdout.splitlines()
    if done.returncode == USAGE and done.stderr.strip():
        raise FOLDERS.Usage(done.stderr.strip().splitlines()[-1])
    if done.returncode or "mode: serial" in lines:
        said = [f"route.py said nothing, exit {done.returncode}", *lines, *filter(str.strip, done.stderr.splitlines())]
        raise Refused(f"no lane beside the running ones: {said[-1]}")
    return [line for line in lines if line.startswith(("model: ", "effort: "))]


def answer() -> list[str]:
    """Returns:
        The hand-back a lane fills in; without kvb-check-score its Score says
        so already, else the lane looks for the script elsewhere.
    """
    unscored = "Score: not measured, kvb-check-score is not installed"
    return [unscored if line.startswith("Score: ") and not SCORE.is_file() else line for line in HANDBACK.template()]


def brief(args: argparse.Namespace) -> list[str]:
    """Raises:
        Refused: from lane_commit() and routed().
    """
    slug = FOLDERS.slug(args.task)
    names = {"tree": args.scratch / "trees" / slug, "branch": f"{PREFIX}{slug}", "lane": FOLDERS.lane_dir(args.scratch, args.task), "logs": args.scratch / "logs"}
    commit = lane_commit(names["tree"], names["branch"])
    return [
        f"task-class: {args.task_class}", *routed(args), f"Lane {args.task}: {args.objective}",
        f"Your worktree is {names['tree']}, on branch {names['branch']} at exactly {commit}.",
        "Key results:", *(f"- [ ] {text}" for text in args.results),
        "Files, the only ones you may change:", *(f"- {path}" for path in args.files),
        "Claims to prove or refute:", *(f"- {text}" for text in args.claims),
        "Limits:", *(f"- {line.format(**names)}" for line in LIMITS),
        ANSWER.format(lines=HANDBACK.LINES),
        *answer(),
    ]


def parsed(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="brief.py", description="Print the brief of a lane in a cloud session.")
    parser.add_argument("task")
    parser.add_argument("--class", dest="task_class", required=True)
    parser.add_argument("--objective", required=True)
    for flag in ("--results", "--files", "--claims"):
        parser.add_argument(flag, nargs="+", required=True)
    parser.add_argument("--busy", nargs="*", required=True)
    parser.add_argument("--caller", required=True)
    parser.add_argument("--red", action="store_true")
    parser.add_argument("--scratch", type=Path, required=True)
    args = parser.parse_args(argv)
    if not args.scratch.is_absolute():
        parser.error("--scratch takes an absolute folder")
    args.scratch = args.scratch.resolve()
    outside = [path for path in args.files + args.busy if not path or path.startswith(("/", "~/")) or ".." in PurePosixPath(path).parts or "*" in path or "?" in path]
    if outside:
        parser.error(f"--files and --busy take files or folders relative to the repository root, not {', '.join(map(repr, outside))}")
    return args


def main(argv: list[str]) -> int:
    args = parsed(argv)
    try:
        lines = brief(args)
    except FOLDERS.Usage as error:
        print(f"brief: {error}", file=sys.stderr)
        return USAGE
    except Refused as error:
        print(f"brief: refused: {error}", file=sys.stderr)
        return REFUSED
    print("\n".join(lines))
    return 0


def take_over(name: str) -> None:
    """Args:
        name: __name__ of brief.py; run as a program in a cloud session it
            ends here, before it loads what only the laptop has.
    """
    if name == "__main__" and os.environ.get("CLAUDE_CODE_REMOTE") == "true":
        sys.exit(main(sys.argv[1:]))
