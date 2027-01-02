"""Args:
    cwd: the working directory whose repository holds the change.
    tree: the reviewed tree.
    against: the commit the diff is taken against, none for an empty tree.
    diff, files: the review diff of that tree and its whole files
        (staged_diff).

Returns:
    changed_images: the pictures of diff, as imageparts.py describes them:
        its opaque files a browser shows, and its SVG files while they are
        the text files holds; none, and why on stderr, when they cannot be
        read. No digest covers them, so a card never waits for them: the hub
        holds the signed side of an opaque file against the sha256 its diff
        entry names and an SVG against the text the digest covers.
"""

from __future__ import annotations

import base64
import itertools
import sys
from pathlib import Path

import imageparts
import staged_diff
from plumbing import blob_sizes, blobs


def picture(entry: dict, files: dict[str, dict]) -> bool:
    if entry["status"] == "B":
        return imageparts.shows(entry["path"])
    return imageparts.drawing(entry) and entry["path"] in files


def changed_images(cwd: Path, tree: str, against: list[str], diff: list[dict], files: dict[str, dict]) -> dict[str, dict]:
    listed = [entry for entry in diff if picture(entry, files)]
    if not listed:
        return {}
    try:
        return read_images(cwd, staged_diff.sides(cwd, tree, None, against), listed, files)
    except (OSError, ValueError, staged_diff.DiffError) as error:
        print(f"imagesides: the card goes without its pictures: {error}; check the repository and send it again", file=sys.stderr)
        return {}


def pairs_of(sides: staged_diff.Sides, listed: list[dict]) -> dict[str, tuple]:
    """Args:
        sides, listed: as read_images() takes them.

    Returns:
        Per path its mode and blob id before and after, None for none; no
        path without either.
    """
    old, new, _ = sides
    pairs = ((entry["path"], (old.get(entry["from"] if "from" in entry else entry["path"]), new.get(entry["path"]))) for entry in listed)
    return {path: pair for path, pair in pairs if any(pair)}


def read_sides(cwd: Path, pairs: dict[str, tuple]) -> tuple[dict[str, int], dict[str, bytes]]:
    """Returns:
        The size of every blob of pairs, and the content of those within
        IMAGE_LIMIT.
    """
    sizes = blob_sizes(cwd, {side[1] for side in itertools.chain(*pairs.values()) if side is not None})
    return sizes, blobs(cwd, {oid for oid, size in sizes.items() if size <= imageparts.IMAGE_LIMIT})


def read_images(cwd: Path, sides: staged_diff.Sides, listed: list[dict], files: dict[str, dict]) -> dict[str, dict]:
    """Args:
        sides: staged_diff.sides() of the change.
        listed: the diff entries of its pictures.
        files: as changed_images() takes them.
    """
    pairs = pairs_of(sides, listed)
    sizes, read = read_sides(cwd, pairs)
    for path in [entry["path"] for entry in listed if imageparts.drawing(entry) and entry["path"] in pairs]:
        if not as_shown(pairs[path], read, files[path]):
            del pairs[path]
    return {path: {name: side_of(side, sizes, read) for name, side in zip(imageparts.SIDES, pair, strict=True)} for path, pair in pairs.items()}


def as_shown(pair: tuple, read: dict[str, bytes], text: dict[str, str | None]) -> bool:
    """Args:
        pair: the old and the new side of an SVG.
        text: its whole text on both sides.
    """
    return all(side is None or (side[1] in read and imageparts.same_text(read[side[1]], text[name])) for name, side in zip(imageparts.SIDES, pair, strict=True))


def side_of(side: tuple[str, str] | None, sizes: dict[str, int], read: dict[str, bytes]) -> dict | None:
    """Args:
        side: the mode and blob id of the picture before or after the change.
        sizes: the size of every blob.
        read: the content of those within IMAGE_LIMIT.
    """
    if side is None:
        return None
    oid = side[1]
    return {"oid": oid, "size": sizes[oid], **({"data": base64.b64encode(read[oid]).decode("ascii")} if oid in read else {})}
