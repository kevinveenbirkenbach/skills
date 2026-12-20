"""Returns:
    pairs(): the deleted and added paths of a preview that git finds renamed.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

GITLINK = "160000"


def raw_line(path: str, side: tuple[str, str], added: bool) -> bytes:
    mode, oid = side
    zero = "0" * len(oid)
    head = f":000000 {mode} {zero} {oid} A" if added else f":{mode} 000000 {oid} {zero} D"
    return f"{head}\0".encode("ascii") + path.encode("utf-8", "surrogateescape") + b"\0"


def usable(side: tuple[str, str], contents: dict[str, bytes | None]) -> bool:
    return side[0] != GITLINK and contents.get(side[1], b"") is not None


def only(side: dict, other: dict, contents: dict[str, bytes | None]) -> list[str]:
    return sorted(path for path in side if path not in other and usable(side[path], contents))


def found_pairs(out: bytes) -> dict[str, str]:
    """Returns:
        Each rename record of git diff-pairs -z --raw output as new path to
        old path, an edited one only between equal file names, so no
        secret rule of one name masks the removed lines of another.
    """
    fields, found, at = out.split(b"\0"), {}, 0
    while at < len(fields) and fields[at]:
        status = fields[at].rsplit(b" ", 1)[-1].decode("ascii")
        if status.startswith("R"):
            old, new = (field.decode("utf-8", "surrogateescape") for field in fields[at + 1:at + 3])
            if status == "R100" or Path(old).name == Path(new).name:
                found[new] = old
            at += 1
        at += 2
    return found


def pairs(found_sides: tuple[dict, dict, dict[str, bytes | None]], git: tuple[Callable[[list[str], bytes], bytes], type[Exception]], limit: int) -> dict[str, str]:
    """Args:
        found_sides: the old and new path maps of collected() and its
            contents, None for each object the sandbox denies.
        git: the hardened git runner, taking the arguments and stdin and
            returning stdout, and the error it raises when git fails.
        limit: the rename limit, git's -l.

    Returns:
        found_pairs() of git diff-pairs -M over the paths only one side
        has, gitlinks and denied objects left out; {} when there are none
        or this git cannot pair them, so the preview lists them as deleted
        and added.
    """
    old, new, contents = found_sides
    run, failure = git
    gone, born = only(old, new, contents), only(new, old, contents)
    if not gone or not born:
        return {}
    raw = b"".join([*(raw_line(path, old[path], False) for path in gone), *(raw_line(path, new[path], True) for path in born)])
    try:
        return found_pairs(run(["diff-pairs", "-z", "-M", f"-l{limit}", "--raw", "--no-abbrev"], raw))
    except failure:
        return {}


def moved(found: dict, source: str) -> dict:
    """Args:
        found: the diff entry of a changed path.
        source: the shown path its old side comes from, its own path when
            it did not move.

    Returns:
        found as status R with from, its old path, a binary one staying B;
        found itself when it did not move.
    """
    if source == found["path"]:
        return found
    return {**found, "status": "B" if found["status"] == "B" else "R", "from": source}
