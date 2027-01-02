"""The pictures of a page before and after a change, and whether they are of that state."""

from __future__ import annotations

import hashlib
import subprocess
from collections.abc import Iterable
from pathlib import Path

from look import camera, council

VIEWS = ("wide-light", "wide-dark", "narrow-light", "narrow-dark")
STATES = ("before", "after")
FOLDER = Path("build") / "design"
SETS = "sets"
PNG = b"\x89PNG\r\n\x1a\n"
OUT, PAGES = "DESIGN_OUT", "DESIGN_PAGES"


class Missing(Exception):
    """Args:
        message: which picture is not there, or not one of this state.
    """


def views(folder: Path) -> list[Path]:
    """Returns:
        The pictures of one page, in the order of VIEWS.

    Raises:
        Missing: one or more are not there, or one is no PNG picture.
    """
    paths = [folder / f"{view}.png" for view in VIEWS]
    gone = [path.name for path in paths if not path.is_file()]
    if gone:
        raise Missing(f"no picture {', '.join(gone)} in {folder}")
    for path in paths:
        with path.open("rb") as picture:
            if picture.read(len(PNG)) != PNG:
                raise Missing(f"{path} is no PNG picture")
    return paths


def total(folder: Path) -> str:
    """Returns:
        The sum of the pictures of one page, the name its marks are kept by.
    """
    sums = (hashlib.sha256(path.read_bytes()).hexdigest() for path in views(folder))
    return hashlib.sha256("\n".join(sums).encode()).hexdigest()


def note(root: Path) -> str:
    return f"taken-{hashlib.sha256(str(root.resolve()).encode()).hexdigest()}"


def taken(root: Path) -> dict[str, list[str]]:
    """Returns:
        Per page the state take() saw and the total() of its pictures. It is
        kept outside the repository, so no change can bring its own pictures.
    """
    kept = council.kept(note(root))
    return {} if kept is None else kept


def room(repo: Path, name: str, below: Iterable[str]) -> Path:
    """Args:
        repo: the repository.
        name: one of STATES or SETS.
        below: each folder wanted in it.

    Returns:
        FOLDER/<name> with these folders; Git leaves it out.

    Raises:
        Missing: a link in the repository leads to another place, be it
            another page or a file of somebody else.
    """
    repo = repo.resolve()
    root = repo / FOLDER / name
    led = next((root / one for one in below if (root / one).resolve() != root / one), None)
    if led is not None:
        raise Missing(f"a link leads {led} to another place: remove it first")
    for one in below:
        (root / one).mkdir(parents=True, exist_ok=True)
    root.mkdir(parents=True, exist_ok=True)
    (root / ".gitignore").unlink(missing_ok=True)
    (root / ".gitignore").write_text("*\n", encoding="utf-8")
    return root


def unnamed(digest: str, folder: Path, repo: Path) -> list[Path]:
    """Args:
        digest: the total() of the pictures in folder.
        folder: what a reader must not learn: the page, before or after.
        repo: the repository the copies lie in.

    Returns:
        A copy of each picture in a folder that tells nothing; it may be the
        folder itself, so each one is read before any is taken away.
    """
    shown = {path.name: path.read_bytes() for path in views(folder)}
    target = room(repo, SETS, [digest]) / digest
    for name, picture in shown.items():
        (target / name).unlink(missing_ok=True)
        (target / name).write_bytes(picture)
    return [target / name for name in shown]


def given_up(root: Path, page: str, state: str) -> bool:
    """Returns:
        Whether the camera ran for this state of the page and took nothing.
    """
    seen = taken(root)
    return page in seen and seen[page] == [state, None]


def of(root: Path, page: str, state: str) -> Path:
    """Args:
        root: the folder of STATES[0] or STATES[1].
        state: pages.Site.state() of the page.

    Returns:
        The folder with the pictures of the page.

    Raises:
        Missing: nobody took them, or they show another state of the page.
    """
    folder, seen = root / page, taken(root)
    now = [state, total(folder)]
    if page not in seen or seen[page] != now:
        raise Missing(f"the pictures in {folder} are not the ones taken of this state of {page}")
    return folder


def readable(pages: Iterable[str]) -> None:
    for page in pages:
        if not page.isprintable():
            raise Missing(f"{page}: the camera gets one page per line and cannot read this name; rename the file")


def take(command: list[str], where: Path, repo: Path, name: str, states: dict[str, str]) -> str | None:
    """Args:
        command: the browser test of the project; it writes VIEWS for each
            page of PAGES into the folder OUT/<page>, and gets these two and
            camera.surroundings() as its whole environment.
        where: the working tree it runs in.
        repo: the repository, whose FOLDER/<name> OUT names.
        name: one of STATES.
        states: per page to take pictures.of() its state.

    Returns:
        What the command left out of the state before, whose pages are then
        given_up(); None when it took each picture.

    Raises:
        Missing: the command left something out of the state after, or a link
            in the repository leads the pictures to another place.
    """
    readable(states)
    root = room(repo, name, states)
    for page in states:
        for view in VIEWS:
            (root / page / f"{view}.png").unlink(missing_ok=True)
    try:
        ended = subprocess.run(command, cwd=where, env={**camera.surroundings(), OUT: str(root), PAGES: "\n".join(states)}, check=False).returncode
    except OSError as error:
        ended = error
    lost = f"{command[0]} ended with {ended} and took no pictures" if ended else None
    sums = {}
    for page, state in states.items():
        try:
            sums[page] = [state, None if ended else total(root / page)]
        except Missing as missing:
            sums[page], lost = [state, None], str(missing)
    if lost and name == STATES[-1]:
        raise Missing(lost)
    with council.alone(note(root)):
        council.keep(note(root), {**taken(root), **sums})
    return lost
