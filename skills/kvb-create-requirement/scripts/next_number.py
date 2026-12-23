#!/usr/bin/env python3
"""
Args:
    --repo DIR: a checkout of the project; `gh` finds the GitHub repository
        through its remotes, or takes the one GH_REPO names.
    --folder DIR: the folder of the requirement documents, relative to the
        top of the checkout. Needed when no folder or several folders of the
        project are called `requirements`.

Returns:
    On stdout, one fact per line:
    `number:` the highest number of the checkout, of every branch a pull
    request goes to and of every open pull request, plus one, in the form of
    the documents (417, REQ-0417); `none` and a `reason:` for a project
    without numbers.
    `taken:` a number that a document only this checkout holds shares with
    another document, and the branch or pull request that holds that one.
    `repository:`, `branches read:`, `pull requests read:`, `folder:`.
    `#N adds:` the numbers a pull request brings.
    `#N left out:` numbers of a pull request from another repository that lie
    more than JUMP beyond the checkout and the branches. They do not count,
    since anybody can open such a pull request with any number.
    On stderr `warning:` when GitHub did not answer to the end: the number
    then counts only what was read before, at least the checkout.

Exit codes:
    0 a number or none; 2 the call cannot be answered: no checkout, several
    folders called `requirements`, a --folder without documents, or two
    equally common forms of a number.
"""

from __future__ import annotations

import argparse
import itertools
import json
import re
import subprocess
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from urllib.parse import quote

PAGE = 100
SECONDS = 90
JUMP = 100
NAME = re.compile(r"(?P<prefix>(?:[A-Za-z]+[-_])?)(?!(?:19|20)[0-9][0-9]-[0-9]+\b)(?P<digits>[0-9]{1,6})(?=[-_ .])")
INDEX = {"readme.md", "index.md"}


class Refused(Exception):
    pass


class Unnumbered(Exception):
    pass


class Silent(Exception):
    pass


class Missing(Silent):
    pass


@dataclass(frozen=True)
class Form:
    """Attributes:
        prefix: the text before a number, "" for a bare one.
        width: how many digits the highest number of the checkout has.
    """

    prefix: str
    width: int

    def numbers(self, names: set[str]) -> list[int]:
        return sorted({int(match["digits"]) for match in map(NAME.match, names) if match and match["prefix"] == self.prefix})

    def text(self, held: list[int]) -> str:
        return ", ".join(f"{self.prefix}{number:0{self.width}d}" for number in held)


@dataclass
class Found:
    """Attributes:
        checkout: the file names of the requirement documents in the checkout.
        repository: OWNER/NAME on GitHub, "" until GitHub named it.
        branches, pulls: the same names per branch and open pull request.
        foreign: the pull requests that come from another repository.
    """

    checkout: set[str]
    repository: str = ""
    branches: dict[str, set[str]] = field(default_factory=dict)
    pulls: dict[str, set[str]] = field(default_factory=dict)
    foreign: set[str] = field(default_factory=set)

    def standing(self) -> set[str]:
        return self.checkout.union(*self.branches.values())


@dataclass
class GitHub:
    """Attributes:
        top: the checkout whose remotes name the repository.
        until: the time.monotonic() after which nothing is asked any more.
    """

    top: Path
    until: float

    def ask(self, path: str) -> list | dict:
        """Args:
            path: the REST path below repos/.

        Raises:
            Missing: GitHub answered 404.
            Silent: `gh` is missing, fails or answers no JSON, or the time is
                up.
        """
        left = self.until - time.monotonic()
        try:
            done = subprocess.run(["gh", "api", f"repos/{path}"], cwd=self.top, capture_output=True, text=True, timeout=max(left, 0), check=False)
            if done.returncode:
                kind = Missing if "HTTP 404" in done.stderr else Silent
                raise kind(f"{path}: {done.stderr.strip()}")
            return json.loads(done.stdout)
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            raise Silent(f"{path}: {error}") from error

    def pulls(self, repository: str) -> list[dict]:
        """Returns:
            Every open pull request. The pages are counted here because
            `gh api --paginate` can end after the first one without an error.
        """
        found: list[dict] = []
        for page in itertools.count(1):
            batch = self.ask(f"{repository}/pulls?state=open&per_page={PAGE}&page={page}")
            found += batch
            if len(batch) < PAGE:
                return found

    def documents(self, repository: str, ref: str, folder: str) -> set[str]:
        """Args:
            ref: a branch or commit; the repository knows the head commit of
                a fork too once its pull request is open.

        Returns:
            The documents below folder at ref, none where ref lacks it.
        """
        try:
            tree = self.ask(f"{repository}/git/trees/{quote(f'{ref}:{folder}', safe='')}?recursive=1")
        except Missing:
            return set()
        return documents([entry["path"] for entry in tree["tree"]])


def git(folder: Path, *words: str) -> str:
    done = subprocess.run(["git", "-C", str(folder), *words], capture_output=True, encoding="utf-8", errors="replace", check=False)
    if done.returncode:
        raise Refused(f"{folder} is no git checkout: {done.stderr.strip()}")
    return done.stdout


def documents(paths: list[str]) -> set[str]:
    """Returns:
        The file names of the Markdown documents among paths, without the
        index of a folder.
    """
    names = {PurePosixPath(path).name for path in paths}
    return {name for name in names if name.endswith(".md") and name.lower() not in INDEX}


def look(github: GitHub, folder: str, found: Found) -> None:
    """Args:
        found: takes every branch and pull request as soon as it was read, so
            what is known stands when GitHub falls silent.

    Raises:
        Silent: GitHub did not answer to the end, or showed the folder
            nowhere: it answers 404 as well for what a token may not read.
    """
    project = github.ask("{owner}/{repo}")
    found.repository = name = project["full_name"]
    pulls = github.pulls(name)
    for branch in sorted({project["default_branch"], *(pull["base"]["ref"] for pull in pulls)}):
        found.branches[branch] = github.documents(name, branch, folder)
    for pull in pulls:
        place = f"#{pull['number']}"
        found.pulls[place] = github.documents(name, pull["head"]["sha"], folder)
        if (pull["head"]["repo"] or {}).get("full_name") != name:
            found.foreign.add(place)
    if not any((*found.branches.values(), *found.pulls.values())):
        raise Silent(f"it shows {folder} on no branch and in no open pull request")


def home(paths: list[str], given: str | None) -> str:
    """Args:
        paths: every file of the checkout.
        given: --folder.

    Returns:
        The folder of the requirement documents.

    Raises:
        Refused: several folders qualify, or none of paths lies in given.
        Unnumbered: no folder qualifies.
    """
    parents = {parent for path in paths if path.endswith(".md") for parent in PurePosixPath(path).parents}
    if given is not None:
        if PurePosixPath(given) not in parents:
            raise Refused(f"--folder {given!r} holds no Markdown document; name it relative to the top of the checkout")
        return str(PurePosixPath(given))
    found = sorted(str(parent) for parent in parents if parent.name.lower() == "requirements")
    if len(found) > 1:
        raise Refused(f"several folders are called requirements, name one with --folder: {found}")
    if not found:
        raise Unnumbered("no folder is called requirements; name another one with --folder")
    return found[0]


def form(names: set[str]) -> Form:
    """Raises:
        Unnumbered: less than half of the documents carry a number.
        Refused: two prefixes are equally common.
    """
    found = [match for match in map(NAME.match, names) if match]
    if not names or 2 * len(found) < len(names):
        raise Unnumbered(f"{len(found)} of {len(names)} documents carry a number")
    (prefix, most), *others = Counter(match["prefix"] for match in found).most_common(2)
    if others and others[0][1] == most:
        raise Refused(f"two forms of a number are equally common, count by hand: {sorted((prefix, others[0][0]))}")
    _, width = max((int(match["digits"]), len(match["digits"])) for match in found if match["prefix"] == prefix)
    return Form(prefix, width)


def taken(found: Found, shape: Form) -> list[str]:
    """Returns:
        A line per number of a document that only the checkout holds, when
        another document carries it on a branch or in a pull request.
    """
    fresh = shape.numbers(found.checkout.difference(*found.branches.values()))
    others = {place: shape.numbers(names - found.checkout) for place, names in (found.branches | found.pulls).items()}
    clashes = {number: [place for place, held in others.items() if number in held] for number in fresh}
    return [f"taken: {shape.text([number])} by {', '.join(places)}" for number, places in clashes.items() if places]


def brought(found: Found, shape: Form) -> tuple[dict[str, list[int]], dict[str, list[int]]]:
    """Returns:
        Per pull request the numbers it adds to the checkout and the branches,
        first those that count, then those left out.
    """
    standing = found.standing()
    limit = max(shape.numbers(standing)) + JUMP
    near, far = {}, {}
    for place, names in found.pulls.items():
        added = shape.numbers(names - standing)
        bound = limit if place in found.foreign else sys.maxsize
        near[place] = [number for number in added if number <= bound]
        far[place] = [number for number in added if number > bound]
    return near, far


def report(found: Found, shape: Form) -> list[str]:
    near, far = brought(found, shape)
    counted = [*shape.numbers(found.standing()), *itertools.chain(*near.values())]
    return [
        f"number: {shape.text([max(counted) + 1])}",
        *taken(found, shape),
        f"repository: {found.repository or 'none'}",
        f"branches read: {', '.join(found.branches) or 'none'}",
        f"pull requests read: {', '.join(found.pulls) or 'none'}",
        *(f"{place} adds: {shape.text(numbers)}" for place, numbers in near.items() if numbers),
        *(f"{place} left out: {shape.text(numbers)}" for place, numbers in far.items() if numbers),
    ]


def answer(repo: Path, given: str | None) -> list[str]:
    top = Path(git(repo, "rev-parse", "--show-toplevel").removesuffix("\n"))
    paths = git(top, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
    folder = home(paths, given)
    found = Found(documents([path for path in paths if PurePosixPath(folder) in PurePosixPath(path).parents]))
    shape = form(found.checkout)
    try:
        look(GitHub(top, time.monotonic() + SECONDS), folder, found)
    except Silent as error:
        print(f"warning: GitHub did not answer to the end, another document may hold this number: {error}", file=sys.stderr)
    return [*report(found, shape), f"folder: {folder}"]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Print the next free number of a requirement document.")
    parser.add_argument("--repo", required=True, type=Path, help="a checkout of the project")
    parser.add_argument("--folder", help="the folder of the requirement documents, relative to the top of the checkout")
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
