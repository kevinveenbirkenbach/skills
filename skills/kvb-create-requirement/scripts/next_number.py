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
    `number:` the highest number of the checkout, of the default branch, of
    every branch a pull request of the project itself goes to and of every
    open pull request, plus one, in the form of the documents (417,
    REQ-0417); `none` and a `reason:` for a project without numbers.
    `taken:` a number that a document only this checkout holds shares with
    another document, and the branch or pull request that holds that one. A
    document of the same name with other content is another one too; the own
    branch and pull request never count.
    `repository:`, `branches read:`, `pull requests read:`, `folder:`.
    `#N adds:` the numbers a pull request brings.
    `#N left out:` numbers of a pull request from another repository that lie
    more than JUMP beyond the branches. They do not count, since anybody can
    open such a pull request with any number.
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
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from urllib.parse import quote

PAGE = 100
SECONDS = 90
JUMP = 100
NAME = re.compile(r"(?P<prefix>(?:[A-Za-z]+[-_])?)(?!(?:19|20)[0-9][0-9]-[0-9]+\b)(?P<digits>[0-9]{1,6})(?=[-_ .])")
INDEX = {"readme.md", "index.md"}


Held = dict[str, set[str]]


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

    def numbers(self, names: Iterable[str]) -> list[int]:
        return sorted({int(match["digits"]) for match in map(NAME.match, names) if match and match["prefix"] == self.prefix})

    def text(self, held: list[int]) -> str:
        return ", ".join(f"{self.prefix}{number:0{self.width}d}" for number in held)


@dataclass
class Found:
    """Attributes:
        checkout: the file names of the requirement documents in the checkout,
            each with the ids git gives the contents it has there.
        repository: OWNER/NAME on GitHub, "" until GitHub named it.
        branches, pulls: the same per branch and open pull request.
        goal: the branch the pull request of the checked-out branch goes to,
            None without one.
        mine: the checked-out branch and the pull requests from it, nothing
            without a goal.
        bases: per pull request the branch it goes to.
        lanes: the branches whose own pull request was read, without the goal
            and the default branch.
        foreign: the pull requests that come from another repository.
    """

    checkout: Held
    repository: str = ""
    branches: dict[str, Held] = field(default_factory=dict)
    pulls: dict[str, Held] = field(default_factory=dict)
    goal: str | None = None
    mine: set[str] = field(default_factory=set)
    bases: dict[str, str] = field(default_factory=dict)
    lanes: set[str] = field(default_factory=set)
    foreign: set[str] = field(default_factory=set)

    def base(self) -> set[str]:
        return set().union(*self.branches.values())

    def own(self) -> set[str]:
        """Returns:
            What the goal lacks. Without a goal what every branch lacks, since
            nobody knows then where the checkout goes to.
        """
        return self.checkout.keys() - (self.base() if self.goal is None else self.branches[self.goal])

    def merged(self, branches: set[str]) -> Held:
        """Returns:
            The documents of these branches, each with all its contents.
        """
        found: Held = defaultdict(set)
        for name, contents in itertools.chain(*(self.branches[branch].items() for branch in branches)):
            found[name] |= contents
        return found

    def yielding(self) -> set[str]:
        """Returns:
            The project's pull requests into the checked-out branch: they see
            that branch and give way to it. None without a pull request of its
            own, since its documents may not be pushed yet.
        """
        return {place for place, goal in self.bases.items() if goal in self.mine} - self.foreign


@dataclass
class GitHub:
    """Attributes:
        top: the checkout whose remotes name the repository.
        until: the time.monotonic() after which nothing is asked any more.
        cut: the branches and commits GitHub listed only a part of.
    """

    top: Path
    until: float
    cut: set[str] = field(default_factory=set)

    def ask(self, path: str) -> list | dict:
        """Args:
            path: the REST path below repos/.

        Raises:
            Missing: GitHub answered that this one path does not exist: 404,
                or 422 where a file stands in the place of the folder.
            Silent: `gh` is missing, fails or answers no JSON, or the time is
                up.
        """
        left = self.until - time.monotonic()
        try:
            done = subprocess.run(["gh", "api", f"repos/{path}"], cwd=self.top, capture_output=True, encoding="utf-8", timeout=max(left, 0), check=False)
            if done.returncode:
                kind = Missing if re.search(r"HTTP 4(04|22)\b", done.stderr) else Silent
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

    def documents(self, repository: str, ref: str, folder: str) -> Held:
        """Args:
            ref: a branch or commit; the repository knows the head commit of
                a fork too once its pull request is open.

        Returns:
            The documents below folder at ref, none where ref lacks it, only
            some where ref then stands in cut.
        """
        below = "" if folder == "." else folder
        try:
            tree = self.ask(f"{repository}/git/trees/{quote(f'{ref}:{below}', safe='')}?recursive=1")
        except Missing:
            return {}
        if tree["truncated"]:
            self.cut.add(ref)
        return documents((entry["path"], entry["sha"]) for entry in tree["tree"])


def git(folder: Path, *words: str) -> str:
    done = subprocess.run(["git", "-C", str(folder), *words], capture_output=True, encoding="utf-8", errors="replace", check=False)
    if done.returncode:
        raise Refused(f"{folder} is no git checkout: {done.stderr.strip()}")
    return done.stdout


def documents(files: Iterable[tuple[str, str]]) -> Held:
    """Args:
        files: each path with the id of its content.

    Returns:
        The file names of the Markdown documents among them, without the
        index of a folder.
    """
    found: Held = defaultdict(set)
    for path, content in files:
        name = PurePosixPath(path).name
        if name.endswith(".md") and name.lower() not in INDEX:
            found[name].add(content)
    return dict(found)


def lying(top: Path, paths: list[str]) -> Held:
    """Returns:
        The documents() among paths that lie on disk, for the index still
        lists a file somebody moved or deleted.
    """
    there = [path for path in paths if path.endswith(".md") and (top / path).is_file()]
    contents = git(top, "hash-object", "--", *there).split() if there else []
    return documents(zip(there, contents, strict=True))


def strange(pull: dict, repository: str) -> bool:
    source = pull["head"]["repo"]
    return source is None or source["full_name"] != repository


def partly(github: GitHub, pulls: list[dict], found: Found) -> list[str]:
    """Returns:
        The branches and commits of the project GitHub listed only a part of.
        A stranger can make a folder of any length, so theirs are left out.
    """
    return sorted(github.cut & {*found.branches, *(pull["head"]["sha"] for pull in pulls if not strange(pull, found.repository))})


def placed(pull: dict, mine: str, default: str, found: Found) -> str:
    """Args:
        mine: as in look().
        default: the default branch.
        found: takes where the pull request comes from and goes to.

    Returns:
        The name of the pull request.
    """
    place, lane = f"#{pull['number']}", pull["head"]["ref"]
    found.bases[place] = pull["base"]["ref"]
    if strange(pull, found.repository):
        found.foreign.add(place)
        return place
    if lane == mine:
        found.mine.add(place)
    found.lanes |= {lane} - {default, found.goal}
    return place


def look(github: GitHub, folder: str, mine: str, found: Found) -> None:
    """Args:
        github: asked for the pull requests of strangers last, so they cannot
            use up the time for those of the project, and for no branch only
            because a stranger chose it.
        mine: the branch that is checked out, "" for none.
        found: takes every branch and pull request as soon as it was read, so
            what is known stands when GitHub falls silent.

    Raises:
        Silent: GitHub did not answer to the end, listed only a part of the
            folder, or showed it nowhere: it answers 404 as well for what a
            token may not read.
    """
    project = github.ask("{owner}/{repo}")
    found.repository = name = project["full_name"]
    pulls = sorted(github.pulls(name), key=lambda pull: strange(pull, name))
    goals = [(pull["head"]["ref"], pull["base"]["ref"]) for pull in pulls if not strange(pull, name)]
    for branch in sorted({project["default_branch"], *(goal for _, goal in goals)}):
        found.branches[branch] = github.documents(name, branch, folder)
    found.goal = dict(goals).get(mine)
    if found.goal is not None:
        found.mine.add(mine)
    for pull in pulls:
        held = github.documents(name, pull["head"]["sha"], folder)
        found.pulls[placed(pull, mine, project["default_branch"], found)] = held
    if not any((*found.branches.values(), *found.pulls.values())):
        raise Silent(f"it shows {folder} on no branch and in no open pull request")
    if cut := partly(github, pulls, found):
        raise Silent(f"it lists only a part of {folder} at {cut}")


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


def form(names: Held) -> Form:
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


def reach(found: Found, shape: Form) -> dict[str, int]:
    """Returns:
        Per branch and pull request the highest number that counts. The
        checkout does not raise it, or every new number of the own document
        would let in the next hundred of a stranger.
    """
    limit = max(shape.numbers(found.base()), default=0) + JUMP
    return {place: limit if place in found.foreign else sys.maxsize for place in found.branches | found.pulls}


def another(found: Found, place: str, own: set[str]) -> set[str]:
    """Args:
        place: a branch or pull request.
        own: what Found.own() gives.

    Returns:
        The names of its documents that are none of the own ones: of the same
        name only those with other content. What a pull request has from the
        branch it goes to, or from one that is no lane, is left out.
    """
    held = (found.branches | found.pulls)[place]
    settled = found.branches.keys() - found.lanes | found.branches.keys() & {found.bases.get(place)}
    known = found.merged(set() if place in found.branches else settled)
    return {name for name, contents in held.items() if (contents - found.checkout[name] - known[name] if name in own else name not in known)}


def taken(found: Found, shape: Form) -> list[str]:
    """Returns:
        A line per number of an own document that another document carries on
        a branch or in a pull request that brings it. A lane is named by its
        pull request, since the numbers of those decide who gives way.
    """
    own, bounds = found.own(), reach(found, shape)
    unnamed = found.mine | found.lanes | found.yielding()
    others = {place: another(found, place, own) for place in bounds if place not in unnamed}
    lines = []
    for number in shape.numbers(own):
        places = [place for place, names in others.items() if number <= bounds[place] and number in shape.numbers(names)]
        if places:
            lines.append(f"taken: {shape.text([number])} by {', '.join(places)}")
    return lines


def brought(found: Found, shape: Form) -> tuple[dict[str, list[int]], dict[str, list[int]]]:
    """Returns:
        Per pull request the numbers it adds to the checkout and the branches,
        first those that count, then those left out.
    """
    bounds = reach(found, shape)
    added = {place: shape.numbers(held.keys() - found.checkout.keys() - found.base()) for place, held in found.pulls.items()}
    near = {place: [number for number in numbers if number <= bounds[place]] for place, numbers in added.items()}
    far = {place: [number for number in numbers if number > bounds[place]] for place, numbers in added.items()}
    return near, far


def shown(names: list[str]) -> str:
    return ", ".join(names) if names else "none"


def report(found: Found, shape: Form) -> list[str]:
    near, far = brought(found, shape)
    counted = [*shape.numbers(found.checkout.keys() | found.base()), *itertools.chain(*near.values())]
    return [
        f"number: {shape.text([max(counted) + 1])}",
        *taken(found, shape),
        f"repository: {shown([found.repository] if found.repository else [])}",
        f"branches read: {shown(list(found.branches))}",
        f"pull requests read: {shown(list(found.pulls))}",
        *(f"{place} adds: {shape.text(numbers)}" for place, numbers in near.items() if numbers),
        *(f"{place} left out: {shape.text(numbers)}" for place, numbers in far.items() if numbers),
    ]


def answer(repo: Path, given: str | None) -> list[str]:
    top = Path(git(repo, "rev-parse", "--show-toplevel").removesuffix("\n"))
    paths = git(top, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
    folder = home(paths, given)
    held = lying(top, [path for path in paths if PurePosixPath(folder) in PurePosixPath(path).parents])
    mine = git(top, "branch", "--show-current").removesuffix("\n")
    found = Found(held)
    shape = form(found.checkout)
    try:
        look(GitHub(top, time.monotonic() + SECONDS), folder, mine, found)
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
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
