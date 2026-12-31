"""What the repository under work asks for: its version of Quality and its install target."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from loading import Refused, listed
from makefile import Makefile

NAMED = re.compile(r"(?:infinito-nexus/quality|kvb[-_.]quality)(?![\w-])([^\s\"'`]*)", re.IGNORECASE)
COMMIT = re.compile(r"(?:[@/]|rev=)([0-9a-f]{40})(?![0-9a-f])")
RELEASE = re.compile(r"(?:[@/:]|==)v?(\d+(?:\.\d+)+)(?![\w.-])")
PLACES = (".github/**/*", "*compose*.y*ml")
TARGETS = ("install-python-dev", "install")


def root(place: Path) -> Path:
    """Returns:
        The top of the checkout around place.

    Raises:
        Refused: there is none.
    """
    done = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=place, capture_output=True, text=True, check=False)
    if done.returncode:
        raise Refused(f"{place} is in no git repository; go into a checkout and call it there")
    return Path(done.stdout.strip())


def named(reference: str) -> str | None:
    """Args:
        reference: what follows the name of Quality up to the next blank.

    Returns:
        The release it stands for, None when that cannot be read off it.
    """
    commit, version = COMMIT.search(reference), RELEASE.search(reference)
    if commit:
        return next((known for known, entry in listed()["quality"]["releases"].items() if entry == commit.group(1)), None)
    return version.group(1) if version else None


def mentions(repo: Path) -> list[tuple[str, str | None]]:
    """Returns:
        Each line that names Quality, in the files below .github and in the
        compose files of the top folder, with the release it stands for.
    """
    paths = sorted({path for pattern in PLACES for path in repo.glob(pattern) if path.is_file()})
    lines = [line.strip() for path in paths for line in path.read_text(encoding="utf-8", errors="replace").splitlines()]
    return [(line, named(reference)) for line in lines for reference in NAMED.findall(line)]


def pinned(repo: Path) -> str | None:
    """Returns:
        The release of Quality the repository names, None when it does not
        name Quality at all.

    Raises:
        Refused: it names several, or Quality somewhere without a known one.
    """
    found = mentions(repo)
    releases = {version for _line, version in found}
    if None in releases or len(releases) > 1:
        unread = [line for line, version in found if version is None]
        raise Refused("\n  ".join(("which quality the repository wants cannot be told from these lines, so say it, cloud-ready quality VERSION:", *dict.fromkeys(unread or dict(found)))))
    return releases.pop() if releases else None


def install(repo: Path, was_read: bool) -> int:
    """Args:
        was_read: run the target after its recipe was printed.

    Returns:
        The exit code of the install target, 0 without a target.

    Raises:
        Refused: the recipe was only printed.
    """
    makefile = Makefile(repo)
    target = next((name for name in TARGETS if name in makefile.rules), None)
    if not target:
        print(f"cloud-ready: no target {' or '.join(TARGETS)} was found in {repo}")
        return 0
    lines = makefile.recipe(target, set())
    print(f"cloud-ready: make {target} in {repo}:", *makefile.values(lines), *lines, "cloud-ready: this was read without make, which can run more than these lines", sep="\n", flush=True)
    if not was_read:
        raise Refused("nothing ran: read the Makefile and the files it names, then call cloud-ready install --read")
    return subprocess.run(["make", target], cwd=repo, check=False).returncode
