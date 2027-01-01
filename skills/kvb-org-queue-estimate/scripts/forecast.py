#!/usr/bin/env python3
"""Say from measured numbers how long tasks take, what they cost and when a budget is used up.

Args:
    FILE: a JSON object; forecast.md of the skill describes its fields.
    task FILE --kind K --repository R: minutes, tokens and percent of the
        budget of one task.
    list FILE: when the planned tasks end, how full the budget is then, when
        it is used up, both for the next 24 hours and until the refill, each
        task, release and click by itself, and one note per cause to warn of.
    goal FILE: how many planned tasks fit until the budget stands at the
        goal, and when its other use has to stop so that all of them fit.
    learn FILE: store in FILE itself the error of every forecast whose
        result is known and the range of each release that has none or has
        left it, and print how many forecasts held.
    --json: the answer as JSON instead of text.

Exit codes:
    0 answered, also with "not enough data"; 2 usage error or an input that
    breaks a rule, named by its place and never by its value.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import NoReturn

from forecasting.answers import fitting, one, whole
from forecasting.input import (
    ABOUT,
    KIND,
    NAME,
    Refused,
    facts,
    fixed_values,
    kind_of,
    word,
)
from forecasting.items import promises
from forecasting.learn import learned, record
from forecasting.plan import Plan
from forecasting.text import text


def refuse_constant(_: str) -> None:
    raise Refused("the input holds a number JSON does not know")


def load(path: Path) -> tuple[bytes, dict]:
    """Returns:
        The file as it is and parsed.
    """
    try:
        found = path.read_bytes()
        return found, json.loads(found.decode("utf-8"), parse_constant=refuse_constant)
    except OSError as failed:
        raise Refused(f"the input cannot be read: {failed.strerror}") from None
    except (ValueError, RecursionError) as broken:
        raise broken if isinstance(broken, Refused) else Refused("the input is no JSON in UTF-8") from None


def store(path: Path, before: bytes, found: dict) -> None:
    """Args:
        path: the file to replace in one step; it keeps its mode.
        before: what the file held when it was read.
        found: what it holds from now on.

    Raises:
        Refused: somebody else has changed the file since.
    """
    real = path.resolve()
    handle, name = tempfile.mkstemp(dir=real.parent, prefix=f".{real.name}.")
    try:
        with open(handle, "w", encoding="utf-8") as new:
            new.write(json.dumps(found, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
        os.chmod(name, real.stat().st_mode & 0o777)
        if real.read_bytes() != before:
            raise Refused("the input has changed while learn ran; nothing is stored, run learn again")
        os.replace(name, real)
    except BaseException:
        os.unlink(name)
        raise


def learn(path: Path, fixed: dict) -> dict:
    """Returns:
        How many errors were stored, which releases have a new range on
        record, and what record() says.
    """
    before, raw = load(path)
    known = facts(raw, fixed)
    new, old = learned(known, fixed), known.promised
    raw = {**raw, "errors": [*(raw.get("errors") or []), *new]}
    ranges = promises(Plan(facts(raw, fixed), fixed))
    if new or ranges != (raw.get("promised") or []):
        raw = {**raw, "promised": ranges}
        known = facts(raw, fixed)
        try:
            store(path, before, raw)
        except OSError as failed:
            raise Refused(f"the input cannot be written: {failed.strerror}") from None
    return {"stored": len(new), "ranges": [one.id for one in known.promised if one not in old], **record(known.errors, fixed)}


def answer(args: argparse.Namespace) -> dict:
    fixed = fixed_values()
    if args.question == "learn":
        return learn(args.file, fixed)
    known = facts(load(args.file)[1], fixed)
    if args.question == "task":
        return one(known, kind_of(args.kind, "--kind"), word(args.repository, "--repository", NAME), fixed)
    if args.question == "list":
        return whole(known, fixed)
    if known.goal is None:
        raise Refused("the input lacks goal")
    return fitting(known, fixed)


def printed(found: dict) -> str:
    if "stored" not in found:
        return text(found)
    lines = [f"{found['stored']} errors stored", *(f"release {name} has a new range on record" for name in found["ranges"])]
    lines += [f"{name}: {row['held_of_100']} of 100 forecasts held, {row['errors']} errors, factor {row['factor']}" for name, row in found.items() if name in ABOUT and row["errors"]]
    return "\n".join(lines)


class Parser(argparse.ArgumentParser):
    def error(self, _: str) -> NoReturn:
        self.exit(2, f"{self.format_usage()}forecast: the call does not fit this usage\n")


def main() -> int:
    parser = Parser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="question", required=True)
    for name in ("task", "list", "goal", "learn"):
        question = sub.add_parser(name)
        question.add_argument("file", type=Path)
        question.add_argument("--json", action="store_true")
        if name == "task":
            question.add_argument("--kind", required=True, help=KIND.pattern)
            question.add_argument("--repository", required=True, help=NAME.pattern)
    args = parser.parse_args()
    try:
        found = answer(args)
    except Refused as refused:
        print(f"forecast: {refused}; forecast.md says what the input needs", file=sys.stderr)
        return 2
    print(json.dumps(found, indent=2, ensure_ascii=False) if args.json else printed(found))
    return 0


if __name__ == "__main__":
    sys.exit(main())
