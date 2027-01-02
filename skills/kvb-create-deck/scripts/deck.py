#!/usr/bin/env python3
"""Build a comic deck that explains a change in two languages, as one HTML file.

Args:
    content: the content file (YAML); content.md beside SKILL.md names its keys.
    --out: folder the deck goes to, as <name of the content file>.html.
    --pull: number of the pull request the deck explains; its diff, the marks
        of its commits, its review stamp and its runs are read and, once the
        deck is built, kept in <out>/record.
    --repo: a clone whose origin is the repository of --pull, by default here.
    --record: such a folder in place of --pull, for a deck without a network.
    --pictures: folder of the pictures, each named <sha256>.<kind>; without it
        every picture is a plain area.

Output:
    One line: the file, its slides and the roles whose picture is missing.

Exit codes:
    0 built, 1 no deck: a translation, a line of the diff, a value or a slide a
    link names is missing, or the deck holds sign-in or personal data, 2 usage
    error.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
import tempfile
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
sys.path.append(str(SKILL.parent / "kvb-check-leaks" / "scripts"))

import public_text
from comic import content, marks, pictures, record
from comic.page import Deck, heard
from comic.text import visible

FRAME = SKILL / "content" / "frame.yml"
DRAWN = re.compile(r"url\(\"data:[^\"]*\"\)")
POLICY = re.compile(r'<meta http-equiv="Content-Security-Policy"[^>]*>')
RECORD = "record"


def framed() -> tuple[dict, dict]:
    """Returns:
        Per language the words every deck has, and per role its picture.
    """
    found = content.read(FRAME)
    content.both(found, FRAME.name)
    lacking = sorted(set(marks.KEYS) - set(found[content.LANGUAGES[0]]["metrics"]))
    if lacking:
        raise content.Stop(f"{FRAME.name}: no words for the mark {lacking[0]}")
    return found, found["pictures"]


def recorded(args: argparse.Namespace, fresh: Path) -> Path | None:
    """Args:
        fresh: an empty folder that takes what is read of the pull request.
    """
    if args.pull is None:
        return args.record
    record.write(Path.cwd() if args.repo is None else args.repo.resolve(), args.pull, fresh)
    return fresh


def private(told: dict[str, str]) -> None:
    """Args:
        told: per place its text.

    Raises:
        Stop: one of them holds what no public text may, by its place and
            never by its value.
    """
    for place, text in told.items():
        found = public_text.leaks(text)
        if found:
            raise content.Stop(f"{place} holds private data: {'; '.join(found)}")


def drawn_up(deck: Deck) -> str:
    """Returns:
        The finished file, searched with what the record says, as it is and
        as a reader sees it; the bytes of its pictures and the sums in its
        policy are no text.
    """
    if deck.facts is not None:
        private({"the record": "\n".join(content.texts([deck.facts["commits"], deck.facts["runs"]]))})
    page = deck.page()
    private({**heard(page), "the finished page": POLICY.sub("", DRAWN.sub('""', page), count=1)})
    return page


def cleared(args: argparse.Namespace, target: Path) -> None:
    """Takes away an earlier deck and its diff, so a refused build leaves neither."""
    target.unlink(missing_ok=True)
    if args.pull is not None:
        for name in (record.FACTS, record.CHANGE):
            (args.out / RECORD / name).unlink(missing_ok=True)


def built(args: argparse.Namespace) -> str:
    target = args.out / f"{args.content.stem}.html"
    cleared(args, target)
    found = content.read(args.content)
    private(content.written(found))
    told = content.load(found, args.content)
    frame, named = framed()
    roles = sorted({slide["picture"] for slide in told["slides"] if "picture" in slide})
    drawn = pictures.styles(named[told["theme"]], roles, args.pictures)
    with tempfile.TemporaryDirectory() as fresh:
        folder = recorded(args, Path(fresh))
        page = drawn_up(Deck(told, frame, drawn, None if folder is None else record.read(folder)))
        args.out.mkdir(parents=True, exist_ok=True)
        if args.pull is not None:
            shutil.copytree(folder, args.out / RECORD, dirs_exist_ok=True)
    target.write_text(page, encoding="utf-8")
    plain = [role for role in roles if role not in drawn]
    return f"{target}: {len(told['slides'])} slides{f', no picture for {chr(44).join(plain)}' if plain else ''}"


def parsed(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("content", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    change = parser.add_mutually_exclusive_group()
    change.add_argument("--pull", type=int)
    change.add_argument("--record", type=Path)
    parser.add_argument("--repo", type=Path)
    parser.add_argument("--pictures", type=Path)
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    try:
        print(visible(built(parsed(argv))))
    except content.Stop as stop:
        print(f"deck: no deck, fix this and build again: {visible(str(stop))}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
