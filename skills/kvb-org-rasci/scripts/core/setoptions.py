from __future__ import annotations

import argparse
import re

KINDS = (
    "requirement", "implementation", "review", "test", "gate", "deploy", "release",
    "documentation", "security", "audit", "research", "analysis",
)
REPO = re.compile(r"[^\x00-\x20\x7f-\x9f/]{1,100}(?:/[^\x00-\x20\x7f-\x9f/]{1,100}){2}")


def repo_id(value: str) -> str:
    """Returns:
        value, the planet id <host>/<owner>/<repository> of the galaxy (394)
        the task is for, without a . or .. part.

    Raises:
        argparse.ArgumentTypeError for any other value.
    """
    if not REPO.fullmatch(value) or {".", ".."} & set(value.split("/")):
        raise argparse.ArgumentTypeError(f"invalid repo {value!r}; use the planet id <host>/<owner>/<repository>")
    return value


def set_parser(parser: argparse.ArgumentParser, texts: tuple, lists: tuple, statuses: tuple) -> argparse.ArgumentParser:
    """Args:
        parser: the `set` subparser of rasci.py.
        texts: its plain text options.
        lists: its list options, each with a --drop- twin.
        statuses: the --status choices.

    Returns:
        parser with every `set` option. --kind and --for-repo start with
        letters no other option starts with: argparse takes any unique
        prefix, so a new option sharing one (--repo with --ref) would make
        an older shortest prefix such as --re ambiguous.
    """
    parser.add_argument("task")
    for field in (*texts, "start", "end"):
        parser.add_argument(f"--{field}")
    parser.add_argument("--prio", type=int)
    parser.add_argument("--unpin", action="store_true")
    for flag in lists:
        for name in (flag, f"drop-{flag}"):
            parser.add_argument(f"--{name}", action="append", default=[])
    parser.add_argument("--status", choices=statuses)
    parser.add_argument("--kind", choices=KINDS)
    parser.add_argument("--for-repo", dest="repo", type=repo_id)
    return parser
