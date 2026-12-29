#!/usr/bin/env python3
"""
Args:
    TASK --class CLASS --harness HARNESS --repo NAME --commit SHA --files PATH ... --claims
        TEXT ... --memory DIR ... [--ci-jobs N]: prints the brief of the kvb-org-rasci
        register task TASK, the one prompt of a lane, local or cloud, on any
        harness: task-class CLASS and the route.py resolve lines for it on
        HARNESS (model, effort, mode, where; the spawn's own resolve()), the task's
        objective, key results, branch and base at the exact commit SHA, the
        files of repository NAME it may change, relative to the repository
        root, the claims to prove or refute, the limits, the memory rules of
        the folders DIR that apply, and handback.py's template. A cloud lane,
        one without --scratch, also gets its owner, the register's A, and the
        lines cloudstat.py reads from its commits for the hub; --ci-jobs is
        the number of CI jobs it starts, without which it stays local, and
        stderr names the rule that keeps it local. The same
        register state and arguments give the same brief; nothing is written
        but the repository visibility cache of the hub.
    --report --memory DIR ...: prints each memory file of DIR without an
        applies: tag, for kvb-dream to tag.
    applies: one frontmatter line of a memory file (a Markdown file with
        frontmatter), tags apart by spaces or commas, brackets allowed:
        repo:<glob> matches NAME, area:<folder> a folder of a file at any
        depth, path:<glob> a file from the repository root, ** spanning
        folders. A rule is taken when each tagged kind matches, path before
        area before repo, then by file name, as its body without blank
        lines, while the memory part stays within MEMORY_LINES lines and the
        brief within BRIEF_BYTES; each rule left out is named on stderr.

Exit codes:
    0 printed, 1 refused: a leaks.py finding, named by kind and the part it
    is in, never by its value, or a brief over BRIEF_BYTES; 2 usage error.
"""

from __future__ import annotations

import argparse
import fnmatch
import importlib.util
import re
import sys
from pathlib import Path, PurePosixPath
from types import ModuleType
from typing import NamedTuple

SCRIPTS = Path(__file__).resolve().parent
SKILLS = SCRIPTS.parents[1]
BRIEF_BYTES = 6 * 1024
MEMORY_LINES = 40
TIME_CAP_MINUTES = 60
REFUSED, USAGE = 1, 2
COMMIT = re.compile(r"[0-9a-f]{7,40}")
FENCE = "---"
APPLIES = "applies:"
RANK = {"path": 2, "area": 1, "repo": 0}
FILE_KINDS = {"path", "area"}
REQUIRED = ("objective", "branch", "base")
MEMORY_HEADER = "Memory rules that apply, most specific first:"
LIMITS = (
    "Commit on {branch} only; push nothing unless your environment's contract asks for it, and then only {branch}; never merge or tag.",
    "Read-only probes on shared live systems; never print or commit a credential: name a leak and where it is, never its value.",
    "Explore code through the codebase-memory-mcp graph first where it is set up, grep and read after.",
    "Where kvb-org-queue is installed, make test, gates, deploys and anything with Docker run only through queue.py hold, and status that asks nothing goes to radio.py post.",
    "Evidence: targeted tests, a test for the new behaviour and a negative control that fails without the change; before and after numbers from one source.",
    "Time cap {minutes} minutes for an interim state; answer cap {lines} lines: the hand-back below.",
)
SCRATCH = ("Copies, mutants and negative controls only in ", "/, which the parent removes after your hand-back; logs your report cites go to ", ", never into it.")
REPORT = (
    "The operator follows you through your commits: end every commit message with these lines as a paragraph of their own, one Subagent line per subagent and at most ten, and push an empty commit with them after 25 minutes without a push:",
    "Progress: <done>/<all> <what you do now, at most 12 words>",
    "Subagent: <running|done|failed> <what it does, at most 8 words>",
    "Needs-owner: <no, or one question and the way you took meanwhile>",
    "Never stop for a question: take the way that can be undone, leave the rest open and go on.",
)


def load(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_brief_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


load(SCRIPTS / "cloud_brief.py").take_over(__name__)
HANDBACK = load(SCRIPTS / "handback.py")
LANES = load(SCRIPTS / "lanes.py")
LEAKS = load(SKILLS / "kvb-check-leaks" / "scripts" / "leaks.py")
ROUTE = load(SKILLS / "kvb-org-route" / "scripts" / "route.py")


class Usage(Exception):
    pass


class Refused(Exception):
    pass


class Rule(NamedTuple):
    path: Path
    tags: list[tuple[str, str]]
    lines: list[str]


def tags_of(value: str) -> list[tuple[str, str]]:
    words = re.split(r"[\s,]+", value.strip().removeprefix("[").removesuffix("]"))
    pairs = (word.strip("'\"").partition(":") for word in words)
    return [(kind, pattern) for kind, colon, pattern in pairs if kind in RANK and colon and pattern]


def rule_of(path: Path) -> Rule | None:
    """Returns:
        The applies: tags and the body lines but blank ones of the memory
        file path; None for a file without frontmatter, which is no memory
        file.
    """
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    fences = [number for number, line in enumerate(lines) if line.strip() == FENCE]
    if len(fences) < 2 or fences[0] != 0:
        return None
    value = next((line.strip()[len(APPLIES):] for line in lines[1 : fences[1]] if line.strip().startswith(APPLIES)), "")
    return Rule(path, tags_of(value), [line.rstrip() for line in lines[fences[1] + 1 :] if line.strip()])


def rules_of(folders: list[Path]) -> list[Rule]:
    """Raises:
        Usage: a folder that does not exist or a file that cannot be read.
    """
    found = []
    for folder in folders:
        if not folder.is_dir():
            raise Usage(f"--memory {folder} is no folder")
        try:
            found += [rule for path in sorted(folder.glob("*.md")) if (rule := rule_of(path))]
        except OSError as error:
            raise Usage(f"a memory file cannot be read: {error}") from error
    return found


def glob_match(parts: tuple[str, ...], pattern: tuple[str, ...]) -> bool:
    if not pattern:
        return not parts
    if pattern[0] == "**":
        return any(glob_match(parts[at:], pattern[1:]) for at in range(len(parts) + 1))
    return bool(parts) and fnmatch.fnmatchcase(parts[0], pattern[0]) and glob_match(parts[1:], pattern[1:])


def file_hit(kind: str, pattern: str, path: str) -> bool:
    if kind == "path":
        return glob_match(PurePosixPath(path).parts, PurePosixPath(pattern).parts)
    return f"/{pattern.strip('/')}/" in f"/{PurePosixPath(path).parent.as_posix()}/"


def tag_hit(kind: str, pattern: str, repo: str, files: list[str]) -> bool:
    if kind == "repo":
        return fnmatch.fnmatchcase(repo, pattern)
    return any(file_hit(kind, pattern, path) for path in files)


def rank(rule: Rule, repo: str, files: list[str]) -> int | None:
    """Returns:
        The RANK of the most specific tag of rule that matches; None when a
        tagged kind matches nothing: no repo tag matches repo, or no area or
        path tag matches one of files.
    """
    kinds = {kind for kind, _ in rule.tags}
    hits = {kind for kind, pattern in rule.tags if tag_hit(kind, pattern, repo, files)}
    if ("repo" in kinds and "repo" not in hits) or (kinds & FILE_KINDS and not hits & FILE_KINDS):
        return None
    return max((RANK[kind] for kind in hits), default=0)


def applying(rules: list[Rule], args: argparse.Namespace) -> list[Rule]:
    """Returns:
        The tagged rules with a body that apply to args.repo and args.files,
        by rank, then by file name.
    """
    ranked = [(found, rule) for rule in rules if rule.tags and rule.lines and (found := rank(rule, args.repo, args.files)) is not None]
    return [rule for _, rule in sorted(ranked, key=lambda item: (-item[0], item[1].path.name, str(item[1].path)))]


def size(sections: list[tuple[str, list[str]]]) -> int:
    return sum(len(line.encode("utf-8")) + 1 for _, lines in sections for line in lines)


def memory(rules: list[Rule], args: argparse.Namespace, room: int) -> tuple[list[tuple[str, list[str]]], list[Path]]:
    """Args:
        rules: every memory rule of --memory.
        args: the brief's arguments, whose repo and files the tags match.
        room: the bytes the brief leaves for its memory part.

    Returns:
        The memory part, MEMORY_HEADER and each of applying() while the part
        stays within MEMORY_LINES lines and room bytes, none without such a
        rule; and the applying rules left out.
    """
    part, left = [("the memory", [MEMORY_HEADER])], []
    for rule in applying(rules, args):
        grown = [*part, (f"memory {rule.path.name}", [f"- {rule.lines[0]}", *(f"  {line}" for line in rule.lines[1:])])]
        if sum(len(lines) for _, lines in grown) <= MEMORY_LINES and size(grown) <= room:
            part = grown
        else:
            left.append(rule.path)
    return (part if len(part) > 1 else []), left


def registered(task: str) -> dict:
    """Returns:
        The kvb-org-rasci register row of task, archived rows included.

    Raises:
        Usage: task is not in the register, or lacks its objective, branch,
            base or a key result.
    """
    rasci = load(SKILLS / "kvb-org-rasci" / "scripts" / "rasci.py")
    row = {**rasci.load(rasci.ARCHIVE), **rasci.load(rasci.DB)}.get(task)
    if row is None:
        raise Usage(f"{task} is not in the kvb-org-rasci register")
    missing = [field for field in REQUIRED if not row.get(field)] + ([] if row.get("key_results") else ["a key result"])
    if missing:
        raise Usage(f"register task {task} lacks {', '.join(missing)}; set them with rasci.py set and rasci.py kr")
    return row


def routed(args: argparse.Namespace, row: dict) -> list[str]:
    """Returns:
        The lines route.py resolve prints for the task's class on
        args.harness with the task's files and branch (the harness line, the
        model and effort flags, the mode and the where line), from the same
        resolve() the spawn uses, so the brief and the spawn cannot differ.

    Raises:
        Usage: route.py cannot resolve the class or harness.
    """
    ask = ROUTE.Ask(package=args.task, files=args.files, branch=row["branch"], jobs=args.ci_jobs)
    try:
        lines, spawn = ROUTE.resolve(ROUTE.load_matrix(ROUTE.MATRIX), args.task_class, args.harness, ask)
    except LookupError as error:
        raise Usage(f"route.py resolve {args.task_class} --harness {args.harness}: {error}") from error
    if args.scratch is None and spawn["place"]["where"] == ROUTE.LOCAL:
        print(f"brief: the cloud lane {args.task} stays local: {ROUTE.placed_why(spawn['place'])}; run it here", file=sys.stderr)
    return lines[:-2]


def framed(args: argparse.Namespace, row: dict) -> tuple[list[tuple[str, list[str]]], list[tuple[str, list[str]]]]:
    """Returns:
        The parts before the memory part and the hand-back part after it.
    """
    branch, marks = row["branch"], {True: "x", False: " "}
    limits, report = [line.format(branch=branch, minutes=TIME_CAP_MINUTES, lines=HANDBACK.LINES) for line in LIMITS], []
    if args.scratch:
        limits.append("".join((SCRATCH[0], str(LANES.lane_dir(args.scratch, args.task)), SCRATCH[1], str(args.logs), SCRATCH[2])))
    else:
        report.append(("the report lines", [*(f"owner: {party}" for party, letters in row["roles"].items() if "A" in letters), *REPORT]))
    head = [
        ("the task", [f"task-class: {args.task_class}", *routed(args, row), f"Task {args.task} in {args.repo}: {row['objective']}", f"Branch {branch} from {row['base']} at exactly {args.commit}."]),
        ("the key results", ["Key results:", *(f"- [{marks[bool(kr.get('met'))]}] {kr['text']}" for kr in row["key_results"])]),
        ("the files", ["Files, the only ones you may change:", *(f"- {path}" for path in args.files)]),
        ("the claims", ["Claims to prove or refute:", *(f"- {claim}" for claim in args.claims)]),
        ("the limits", ["Limits:", *(f"- {line}" for line in limits)]),
        *report,
    ]
    tail = [("the hand-back", [f"End your final message with this block of at most {HANDBACK.LINES} lines, and put it as one paragraph into the body of your last commit:", *HANDBACK.template()])]
    return head, tail


def brief(args: argparse.Namespace) -> list[str]:
    """Returns:
        The lines of the brief; each memory rule left out is named on stderr.

    Raises:
        Usage: from registered() and rules_of().
        Refused: a leaks.py finding in a part, or more than BRIEF_BYTES.
    """
    head, tail = framed(args, registered(args.task))
    part, left = memory(rules_of(args.memory), args, BRIEF_BYTES - size(head + tail))
    for path in left:
        print(f"brief: left out {path}: the memory part holds at most {MEMORY_LINES} lines and the brief {BRIEF_BYTES} bytes", file=sys.stderr)
    sections = head + part + tail
    reasons = list(dict.fromkeys(f"leaks.py finds {name} in {label}" for label, lines in sections for line in lines for name in LEAKS.line_findings(line)))
    if size(sections) > BRIEF_BYTES:
        reasons.append(f"the brief holds {size(sections)} bytes, over the cap of {BRIEF_BYTES}")
    if reasons:
        raise Refused("; ".join(reasons))
    return [line for _, lines in sections for line in lines]


def scratch_problem(args: argparse.Namespace) -> str | None:
    """Returns:
        Why --scratch and --logs do not fit the brief of args.task; None when
        both are absolute or both absent, as for a cloud lane.
    """
    given = [path for path in (args.scratch, args.logs) if path is not None]
    if len(given) == 1 or not all(path.is_absolute() for path in given):
        return "a local lane's brief takes --scratch and --logs together, both absolute"
    try:
        LANES.slug(args.task)
    except LANES.Usage as error:
        return str(error) if given else None
    return None


def parsed(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="brief.py", description="Print the brief of a lane, local or cloud (requirement 349).")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("task", nargs="?")
    mode.add_argument("--report", action="store_true")
    parser.add_argument("--class", dest="task_class")
    parser.add_argument("--harness")
    parser.add_argument("--repo")
    parser.add_argument("--commit")
    parser.add_argument("--files", nargs="+")
    parser.add_argument("--claims", nargs="+")
    parser.add_argument("--ci-jobs", type=int)
    parser.add_argument("--memory", nargs="+", type=Path, required=True)
    parser.add_argument("--scratch", type=Path)
    parser.add_argument("--logs", type=Path)
    args = parser.parse_args(argv)
    if args.task is None:
        return args
    if None in (args.task_class, args.harness, args.repo, args.commit, args.files, args.claims):
        parser.error("a brief needs --class, --harness, --repo, --commit, --files and --claims")
    problem = scratch_problem(args)
    if problem:
        parser.error(problem)
    if not COMMIT.fullmatch(args.commit):
        parser.error("--commit takes the exact base commit, 7 to 40 lowercase hex digits")
    outside = [path for path in args.files if path.startswith("~") or PurePosixPath(path).is_absolute() or ".." in PurePosixPath(path).parts]
    if outside:
        parser.error(f"--files takes paths relative to the repository root, not {', '.join(outside)}")
    return args


def main(argv: list[str]) -> int:
    args = parsed(argv)
    try:
        lines = [str(rule.path) for rule in rules_of(args.memory) if not rule.tags] if args.report else brief(args)
    except Usage as error:
        print(f"brief: {error}", file=sys.stderr)
        return USAGE
    except Refused as error:
        print(f"brief: refused: {error}", file=sys.stderr)
        return REFUSED
    if lines:
        print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
