#!/usr/bin/env python3
"""
Args:
    --repo DIR: a checkout of the project; `gh` finds the GitHub repository
        through its remotes.
    --folder DIR: the folder of the requirement documents, relative to the
        checkout. Needed when no folder or several folders of the project
        are called `requirements`.

Returns:
    On stdout `number:`, the highest number of the checkout, of every branch
    a pull request goes to and of every open pull request, plus one, in the
    form the documents of the project use (417, REQ-0417); `none` and the
    reason for a project without numbers. Then the folder, the branches and
    pull requests it read, and the numbers each pull request adds.
    On stderr a warning when GitHub did not answer: the number then counts
    only what was read before, at least the checkout.

Exit codes:
    0 a number or none; 2 usage error: DIR is no checkout, or several folders
    are called `requirements` and --folder is missing.
"""

from __future__ import annotations

import argparse
import itertools
import json
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from urllib.parse import quote

PAGE = 100
SECONDS = 30
NAME = re.compile(r"(?P<prefix>(?:[A-Za-z]+[-_])?)(?!(?:19|20)\d\d-\d+\b)(?P<digits>\d{1,6})(?=[-_ .])")
INDEX = {"readme.md", "index.md"}


class Refused(Exception):
    pass


class Unnumbered(Exception):
    pass


class Silent(Exception):
    pass


class Missing(Silent):
    pass


@dataclass
class Read:
    """Attributes:
        names: the file names of all requirement documents seen.
        branches: the names of the branches read.
        pulls: per open pull request read, the names that neither the
            checkout nor a branch holds.
    """

    names: set[str]
    branches: list[str] = field(default_factory=list)
    pulls: dict[int, set[str]] = field(default_factory=dict)


def git(folder: Path, *words: str) -> str:
    done = subprocess.run(["git", "-C", str(folder), *words], capture_output=True, text=True, check=False)
    if done.returncode:
        raise Refused(f"{folder} is no git checkout: {done.stderr.strip()}")
    return done.stdout


def api(top: Path, path: str) -> list | dict:
    """Args:
        top: the checkout whose remotes name the repository.
        path: the REST path below repos/OWNER/NAME, with its leading slash.

    Raises:
        Missing: GitHub answered 404.
        Silent: `gh` is missing, fails, hangs or answers no JSON.
    """
    argv = ["gh", "api", f"repos/{{owner}}/{{repo}}{path}"]
    try:
        done = subprocess.run(argv, cwd=top, capture_output=True, text=True, timeout=SECONDS, check=False)
        if done.returncode:
            kind = Missing if "HTTP 404" in done.stderr else Silent
            raise kind(f"{path}: {done.stderr.strip()}")
        return json.loads(done.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        raise Silent(f"{path}: {error}") from error


def open_pulls(top: Path) -> list[dict]:
    """Returns:
        Every open pull request. The pages are counted here because
        `gh api --paginate` can end after the first one without an error.
    """
    found: list[dict] = []
    for page in itertools.count(1):
        batch = api(top, f"/pulls?state=open&per_page={PAGE}&page={page}")
        found += batch
        if len(batch) < PAGE:
            return found


def documents(paths: list[str]) -> set[str]:
    """Returns:
        The file names of the Markdown documents among paths, without the
        index of a folder.
    """
    names = {PurePosixPath(path).name for path in paths}
    return {name for name in names if name.endswith(".md") and name.lower() not in INDEX}


def on_github(top: Path, ref: str, folder: str) -> set[str]:
    """Args:
        ref: a branch or commit of the repository; the head commit of a fork
            is known there too once its pull request is open.

    Returns:
        The documents below folder at ref, none where ref lacks the folder.
    """
    try:
        tree = api(top, f"/git/trees/{quote(f'{ref}:{folder}', safe='')}?recursive=1")
    except Missing:
        return set()
    return documents([entry["path"] for entry in tree["tree"]])


def look(top: Path, folder: str, read: Read) -> None:
    """Args:
        read: takes every branch and pull request as soon as it was read, so
            what is known stands when GitHub falls silent.

    Raises:
        Silent: GitHub did not answer to the end, or showed the folder
            nowhere: it answers 404 as well for what a token may not read.
    """
    pulls, shown = open_pulls(top), set()
    for branch in sorted({api(top, "")["default_branch"], *(pull["base"]["ref"] for pull in pulls)}):
        shown |= on_github(top, branch, folder)
        read.names |= shown
        read.branches.append(branch)
    standing = frozenset(read.names)
    for pull in pulls:
        names = on_github(top, pull["head"]["sha"], folder)
        shown |= names
        read.names |= names
        read.pulls[pull["number"]] = names - standing
    if not shown:
        raise Silent(f"it shows {folder} on no branch and in no open pull request")


def home(paths: list[str], given: str | None) -> str:
    """Args:
        paths: every file of the checkout.
        given: --folder.

    Returns:
        The folder of the requirement documents.

    Raises:
        Refused: several folders qualify.
        Unnumbered: no folder qualifies.
    """
    if given is not None:
        return PurePosixPath(given).as_posix()
    parents = {parent for path in paths if path.endswith(".md") for parent in PurePosixPath(path).parents}
    found = sorted(str(parent) for parent in parents if parent.name.lower() == "requirements")
    if len(found) > 1:
        raise Refused(f"several folders are called requirements, name one with --folder: {', '.join(found)}")
    if not found:
        raise Unnumbered("no folder is called requirements; name another one with --folder")
    return found[0]


def form(names: set[str]) -> str:
    """Returns:
        The text the documents carry before their number, "" for a bare one.

    Raises:
        Unnumbered: less than half of the documents carry a number.
    """
    prefixes = Counter(match["prefix"] for match in map(NAME.match, names) if match)
    if not names or 2 * prefixes.total() < len(names):
        raise Unnumbered(f"{prefixes.total()} of {len(names)} documents carry a number")
    return prefixes.most_common(1)[0][0]


def digits(names: set[str], prefix: str) -> list[str]:
    """Returns:
        The numbers names carry behind prefix, as written, lowest first.
    """
    found = {match["digits"] for match in map(NAME.match, names) if match and match["prefix"] == prefix}
    return sorted(found, key=int)


def report(read: Read, prefix: str) -> list[str]:
    """Returns:
        The lines about the number and what it was counted from.
    """
    highest = digits(read.names, prefix)[-1]
    added = [(number, digits(names, prefix)) for number, names in read.pulls.items()]
    return [
        f"number: {prefix}{int(highest) + 1:0{len(highest)}d}",
        f"branches read: {', '.join(read.branches) or 'none'}",
        f"pull requests read: {', '.join(f'#{number}' for number in read.pulls) or 'none'}",
        *(f"#{number} adds {', '.join(prefix + one for one in numbers)}" for number, numbers in added if numbers),
    ]


def answer(repo: Path, given: str | None) -> list[str]:
    top = Path(git(repo, "rev-parse", "--show-toplevel").removesuffix("\n"))
    paths = git(top, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
    folder = home(paths, given)
    read = Read(documents([path for path in paths if path.startswith(f"{folder}/")]))
    prefix = form(read.names)
    try:
        look(top, folder, read)
    except Silent as error:
        print(f"warning: GitHub did not answer to the end, another pull request may hold this number: {error}", file=sys.stderr)
    return [*report(read, prefix), f"folder: {folder}"]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Print the next free number of a requirement document.")
    parser.add_argument("--repo", required=True, type=Path, help="a checkout of the project")
    parser.add_argument("--folder", help="the folder of the requirement documents, relative to the checkout")
    args = parser.parse_args(argv)
    try:
        print("\n".join(answer(args.repo, args.folder)))
    except Unnumbered as reason:
        print(f"number: none\nreason: {reason}")
    except Refused as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
