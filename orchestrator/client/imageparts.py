"""Args:
    path: the path of a changed file.
    images: per path the old and the new side of a changed picture, each None
        where it does not exist, else {"oid", "size", "data"}: its git blob
        id, its bytes in number and as base64; without data when it is too
        large to travel.

Returns:
    TYPES: the content type of each picture format a browser shows, by the
        extension of its files; SVG is a text file and stands apart.
    SVG_TYPE: the content type of an SVG.
    IMAGE_LIMIT: the most bytes one side of a changed picture may hold.
    shows: whether a browser shows the opaque file as a picture, by its name.
    blob_id: the id git gives content.
    drawing: whether a changed file is an SVG that ships unmasked.
    same_text: whether the content of an SVG is the text its card shows.
    apart: a request and the pictures it held.
    fitted: the pictures that fit the room a request has left.
    pictured: a request with those pictures.
"""

from __future__ import annotations

import hashlib
import json

import hub_limits

IMAGE_LIMIT = 2 << 20
TYPES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "webp": "image/webp",
    "avif": "image/avif",
    "bmp": "image/bmp",
    "ico": "image/x-icon",
}
SVG = "svg"
SVG_TYPE = "image/svg+xml"
SIDES = ("old", "new")
HASHES = {40: hashlib.sha1, 64: hashlib.sha256}


def shows(path: str) -> bool:
    return hub_limits.extension(path) in TYPES


def drawing(entry: dict) -> bool:
    """Args:
        entry: a diff entry.
    """
    return entry["status"] != "B" and not entry["note"] and hub_limits.extension(entry["path"]) == SVG


def same_text(data: bytes, shown: str | None) -> bool:
    """Args:
        shown: the whole text of that side in the File mode, which writes
            out control characters and leaves out the last line break.
    """
    return shown is not None and data in (shown.encode("utf-8"), f"{shown}\n".encode())


def blob_id(data: bytes, length: int) -> str:
    """Args:
        length: how many hex digits an object id of the repository has.
    """
    return HASHES[length](b"blob %d\0" % len(data) + data).hexdigest()


def encoded_size(images: dict) -> int:
    return len(json.dumps({"images": images}).encode("ascii"))


def without_data(sides: dict) -> dict:
    return {name: None if side is None else {key: value for key, value in side.items() if key != "data"} for name, side in sides.items()}


def apart(shown: dict) -> tuple[dict, dict[str, dict] | None]:
    """Returns:
        shown without its images, and those images, None without.
    """
    return {key: value for key, value in shown.items() if key != "images"}, shown.get("images")


def fitted(images: dict[str, dict], room: int) -> dict[str, dict]:
    """Args:
        room: the bytes of JSON-encoded text the request has left.

    Returns:
        The pictures in the order of their paths while they fit: one that
        does not goes without its data, so its card names its size, and
        without even that it is left out.
    """
    kept: dict[str, dict] = {}
    empty = encoded_size({})
    left = room - empty
    for path in sorted(images):
        for sides in (images[path], without_data(images[path])):
            added = encoded_size({path: sides}) - empty + len(", " if kept else "")
            if added <= left:
                kept[path] = sides
                left -= added
                break
    return kept


def pictured(request: dict, images: dict[str, dict] | None, size: int) -> dict:
    """Args:
        request: what goes to the hub, with files for its whole files.
        images: the pictures of its change, None or {} for none.
        size: the bytes the request has as it is sent.

    Returns:
        request with the pictures the hub's body limit leaves room for;
        request itself when none fits or it goes without its whole files.
    """
    kept = fitted(images, hub_limits.DIFF_BODY_LIMIT - size) if images and "files" in request else {}
    return {**request, "images": kept} if kept else request
