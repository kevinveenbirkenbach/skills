"""Read what the commits of a release hold, for drafts.py."""

from __future__ import annotations

import re
import subprocess
from collections.abc import Iterator
from pathlib import Path

PLACE = re.compile(r"(?:([^:]+):)?([^:]+):(\d+)(?:-(\d+))?")
COMMIT = re.compile(r"[0-9a-f]{7,64}")
BLAMED = re.compile(r"^([0-9a-f]{40,64}) \d", re.MULTILINE)
COMMITTED = re.compile(r"\0([0-9a-f]{7,64})\n([^\0]*)\0")
LANES = ("agent/", "chore/", "claude/", "cloud/", "documentation/", "feature/", "fix/", "update/")


def git(repo: Path, *words: str) -> str:
    """Raises:
        LookupError: git refused the call.
    """
    done = subprocess.run(["git", "-C", str(repo), *words], capture_output=True, check=False)
    said = (done.stderr if done.returncode else done.stdout).decode("utf-8", "replace")
    if done.returncode:
        raise LookupError(said.strip())
    return said


def started(repo: Path, base: str) -> str:
    """Returns:
        The commit of --base.

    Raises:
        LookupError: it is no branch of a remote, or one an agent writes, on
            which the agent's own words would prove themselves.
    """
    branch = base.partition("/")[2]
    if branch.startswith(LANES) or branch == git(repo, "branch", "--show-current").strip():
        raise LookupError(f"--base {base} is a branch an agent writes, name the one your pull request goes to")
    try:
        return git(repo, "show-ref", "--verify", "--hash", f"refs/remotes/{base}").strip()
    except LookupError as error:
        raise LookupError(f"--base {base} is no branch of a remote, such as origin/main, that was fetched here") from error


def located(repo: Path, name: str) -> tuple[str, str]:
    """Returns:
        The commit a place names, and what its tag says.

    Raises:
        LookupError: it is no commit or tag HEAD goes back to.
    """
    ref = f"refs/tags/{name}"
    tagged = git(repo, "for-each-ref", "--format=%(refname:short) %(creatordate:short) %(contents:subject)%0a%(contents:body)", ref)
    if not tagged and not COMMIT.fullmatch(name):
        raise LookupError(f"{name} is no commit or tag")
    commit = git(repo, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref if tagged else name}^{{commit}}").strip()
    git(repo, "merge-base", "--is-ancestor", commit, "HEAD")
    return commit, tagged


def standing(repo: Path, place: str) -> tuple[str, set[str]]:
    """Returns:
        The committed text at a place of the brief, and the commits it is from.

    Raises:
        LookupError: nothing stands there.
    """
    line = PLACE.fullmatch(place)
    if not line:
        commit, tagged = located(repo, place)
        return tagged or git(repo, "show", "-s", "--format=%cs%n%B", commit), {commit}
    when = located(repo, line[1])[0] if line[1] else "HEAD"
    first = int(line[3])
    last = int(line[4]) if line[4] else first
    rows = git(repo, "cat-file", "blob", f"{when}:{line[2]}").removesuffix("\n").split("\n")
    if not 1 <= first <= last <= len(rows):
        raise LookupError(f"no such line in {line[2]}")
    blame = git(repo, "blame", "--porcelain", f"-L{first},{last}", when, "--", line[2])
    return "\n".join(rows[first - 1:last]), set(BLAMED.findall(blame))


def added(patch: str) -> Iterator[str]:
    """Returns:
        The file names of a patch and the lines it adds, without its signs:
        a merge puts one before a line for each parent. An @ stands for every
        other line, so that two changes apart never read as one.
    """
    parents = 0
    for line in patch.split("\n"):
        if line.startswith("diff "):
            parents = 0
            yield line
        elif line.startswith("@@"):
            parents = len(line) - len(line.lstrip("@")) - 1
            yield "@"
        else:
            yield line[parents:] if parents and line.startswith("+" * parents) else "@"


def brought(repo: Path, since: str) -> Iterator[tuple[str, str]]:
    """Returns:
        The short id of each commit since that one, with its message, the
        names of its files and the lines it adds.
    """
    # Exception: a merge shows no patch without --cc, and color.ui=always puts a code before each +.
    log = git(repo, "-c", "core.quotePath=false", "log", "--cc", "--text", "--no-color", "--unified=0", "--format=%x00%h%n%B%x00", "HEAD", f"^{since}")
    commits = COMMITTED.split(log)[1:]
    for name, words, patch in zip(commits[::3], commits[1::3], commits[2::3], strict=True):
        yield name, "\n".join([words, *added(patch)])
