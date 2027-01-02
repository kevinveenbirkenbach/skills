#!/usr/bin/env python3
"""Have a fresh reader mark the pages a change touches, by their pictures alone.

Args:
    pages: name each touched page and what it still needs.
    take: take the pictures of --state before or after with the browser test
        of the project, its camera: the command behind --, else the one
        .design.json of the repository names as {"camera": [words]}. It reads
        the pages from DESIGN_PAGES, one per line, and writes wide-light.png,
        wide-dark.png, narrow-light.png and narrow-dark.png of each into
        DESIGN_OUT/<page>. Its environment is these two, PATH, HOME, LANG and
        TMPDIR. When it fails before the change, the pages count as new.
    --own: you or your agents wrote this change and you read it; take runs
        nothing without it, nor for a commit that neither the default branch
        of origin holds nor somebody made in this clone.
    brief: print what a fresh reader gets, or that none is needed.
    record: keep the answer of a reader, the JSON file --marks.
    check: print the findings and the problem as JSON, for kvb-code-review.
    issue: print the text of an issue on the old faults.
    calibrate: compare the marks with pages the operator judged, the JSON
        file --judged: a list of {"name", "folder", "judged": "praised" or
        "refused"}, the folder holding the four pictures.
    --repo: the repository.
    --base: the commit the change starts from.
    --head: the commit it ends at, by default the staged change.

Exit codes:
    0 done, for calibrate every mark fits, 1 a picture or an answer is missing
    or refused, or a mark does not fit, 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
REVIEW = SCRIPTS.parents[1] / "kvb-code-review" / "scripts"
sys.path = [str(SCRIPTS), *sys.path, str(REVIEW)]

import review_scope
from look import calibration, camera, marks, pictures
from look.change import FOREIGN, TOO_LARGE, UNKNOWN, Change, camera_of, one_line, report

DIGEST = re.compile(r"[0-9a-f]{64}")


def based(args: argparse.Namespace) -> None:
    if args.base is None:
        raise marks.Refused(f"{args.cmd} needs --base, where the change starts")


def change_of(args: argparse.Namespace) -> Change:
    based(args)
    return Change(args.repo, args.base, args.head)


def cmd_pages(args: argparse.Namespace) -> None:
    change = change_of(args)
    for page in change.pages:
        try:
            seen = change.look(page)
            said = "needs a reader" if seen.faults is None else "; ".join(fault.message for fault in seen.faults) if seen.faults else "fine"
        except pictures.Missing as missing:
            said = str(missing)
        print(one_line(f"{page} ({', '.join(change.touched[page])}): {said}"))
    for path in change.unknown:
        print(one_line(f"{path}: {UNKNOWN}"))
    for path in change.large():
        print(one_line(f"{path} {TOO_LARGE}"))
    if not change.pages:
        print("no page to look at")


def cmd_take(args: argparse.Namespace) -> None:
    if args.state is None:
        raise marks.Refused("take needs --state before or after")
    if not args.own:
        raise marks.Refused("take runs a program of this repository on this computer: add --own, which says that you or your agents wrote this change and that you read it")
    change = change_of(args)
    stranger = camera.foreign(args.repo, *(review_scope.commit(args.repo, end) for end in (args.head if args.head else "HEAD", args.base)))
    if stranger is not None:
        raise marks.Refused(f"commit {stranger[:12]} is {FOREIGN}: look at the page in the preview on GitHub, or read the change and take it into a commit of your own")
    command = args.command if args.command else camera_of(args.repo, change.ends)
    if command is None:
        raise marks.Refused(f"this repository names no camera: name the command that takes the pictures in {camera.FILE}, or give it behind --")
    wanted, lost = change.states(args.state), None
    if wanted:
        with change.stands(args.state, command) as tree:
            lost = pictures.take(command, tree, args.repo, args.state, wanted)
    print(f"new, no picture before: {lost}" if lost else f"took {len(wanted) * len(pictures.VIEWS)} pictures of {len(wanted)} pages {args.state} the change")


def cmd_brief(args: argparse.Namespace) -> None:
    wanted = calibration.unread(args.judged) if args.judged else change_of(args).unread()
    if not wanted:
        print("no reader needed")
        return
    print(marks.READER.read_text(encoding="utf-8"))
    for digest, folder in wanted.items():
        print("\n".join([f"## Pictures {digest}", "", *(f"- {path}" for path in pictures.unnamed(digest, folder, args.repo)), ""]))


def cmd_record(args: argparse.Namespace) -> None:
    if args.marks is None:
        raise marks.Refused("record needs --marks, the answer of the reader")
    answers = json.loads(args.marks.read_text(encoding="utf-8"))
    if not isinstance(answers, dict) or not all(DIGEST.fullmatch(digest) for digest in answers):
        raise marks.Refused("an answer names each set of pictures by its sum, as the brief does")
    for answer in answers.values():
        marks.checked(answer)
    for digest, answer in answers.items():
        marks.keep(digest, answer)
        print(f"{digest}: total {marks.number(marks.weighed(marks.readings(digest))['total'])}{', a second reader has to look' if marks.wanting(marks.readings(digest)) else ''}")


def cmd_check(args: argparse.Namespace) -> None:
    based(args)
    print(json.dumps(report(args.repo, args.base, args.head), indent=1))


def cmd_issue(args: argparse.Namespace) -> None:
    print(change_of(args).issue())


def cmd_calibrate(args: argparse.Namespace) -> None:
    if args.judged is None:
        raise marks.Refused("calibrate needs --judged, the pages the operator praised or refused")
    rows = calibration.compared(args.judged)
    print(calibration.table(rows))
    if not all(row.fits for row in rows):
        raise marks.Refused("the marks do not fit the judgement of the operator yet; change reader.md, never the limits, and read again")


def parsed(argv: list[str]) -> argparse.Namespace:
    own, command = (argv[:argv.index("--")], argv[argv.index("--") + 1:]) if "--" in argv else (argv, [])
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("cmd", choices=COMMANDS)
    parser.add_argument("--repo", type=Path, required=True)
    for name in ("--base", "--head"):
        parser.add_argument(name)
    parser.add_argument("--state", choices=pictures.STATES)
    parser.add_argument("--own", action="store_true")
    for name in ("--marks", "--judged"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args(own)
    args.repo, args.command = args.repo.resolve(), command
    return args


COMMANDS = {"pages": cmd_pages, "take": cmd_take, "brief": cmd_brief, "record": cmd_record, "check": cmd_check, "issue": cmd_issue, "calibrate": cmd_calibrate}


def main(argv: list[str]) -> int:
    args = parsed(argv)
    try:
        COMMANDS[args.cmd](args)
    except (marks.Refused, pictures.Missing, review_scope.ScopeError, OSError, ValueError) as error:
        print(f"design: {args.cmd} stopped, fix this first: {one_line(str(error))}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
