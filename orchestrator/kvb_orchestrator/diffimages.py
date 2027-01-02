"""
Returns:
    valid_images: the changed pictures a request carries beside its diff,
        checked against the note of each one's diff entry.
    listed: what the page draws of the pictures of an item, per path.
    Drawing: the hub's two reads of them, the list and one picture by its
        blob id.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import math
import re
import struct
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

from . import drawings
from .diffs import (
    IMAGES_SUFFIX,
    OBJECT_ID,
    store_shipped,
    stored_files,
)
from .errors import Conflict, Missing, Oversized, ToolError
from .picturebytes import cleaned
from .pictures import PIXEL_LIMIT
from .records import read_json, write_atomic
from .signed import imageparts, limits

NOTE = re.compile(r"binary (added|deleted|changed), ([0-9]+) bytes, sha256 ([0-9a-f]{64})")
SIGNED_SIDE = {"added": "new", "deleted": "old", "changed": "new"}
MISSING_SIDE = {"added": {"old"}, "deleted": {"new"}, "changed": set()}
SIDE_KEYS = {"oid", "size", "data"}
EXTENSION, FRAME = b"\x21", b"\x2c"
OLD_BITMAP = 12
BROKEN = "the picture is broken: it ends before its size"
UNKNOWN = "its content is no picture a browser shows"
TOO_MANY = "its {} x {} pixels are over the {} a card shows"
TOO_LARGE = "its {} bytes are over the {} a card shows"
UNSURE = {"image/avif": "an AVIF can hold a larger picture than it names, so a card does not draw one"}
UNFIT = "its {} bytes did not fit beside the diff of this card"


def sniffed(data: bytes) -> str:
    """Returns:
        The content type of the picture data holds by its first bytes,
        whatever its name says; "" for anything else.
    """
    for kind, content_type in imageparts.TYPES.items():
        if any(all(data[at : at + len(magic)] == magic for at, magic in parts) for parts in limits.OPAQUE[kind]):
            return content_type
    return ""


def edge(byte: int) -> int:
    """Returns:
        The width or height one byte of an icon's list names, whose 0 is 256.
    """
    return byte if byte else 256


def largest(sizes: Iterable[tuple[int, int]]) -> tuple[int, int]:
    return max(sizes, key=math.prod)


def icon_sizes(data: bytes) -> Iterator[tuple[int, int]]:
    """Returns:
        Per picture of an icon the size its list names and the one it names
        itself, as a PNG or as a bitmap with the mask below it.
    """
    for index in range(struct.unpack_from("<H", data, 4)[0]):
        yield tuple(map(edge, struct.unpack_from("<BB", data, 6 + 16 * index)))
        start = struct.unpack_from("<I", data, 18 + 16 * index)[0]
        inner = data[start : start + 24]
        if inner.startswith(b"\x89PNG"):
            yield struct.unpack_from(">II", inner, 16)
        else:
            width, height = struct.unpack_from("<ii", inner, 4)
            yield abs(width), abs(height) // 2


def bitmap_size(data: bytes) -> tuple[int, int]:
    if struct.unpack_from("<I", data, 14)[0] == OLD_BITMAP:
        return struct.unpack_from("<HH", data, 18)
    width, height = struct.unpack_from("<ii", data, 18)
    return abs(width), abs(height)


def colours(packed: int) -> int:
    """Returns:
        The bytes of the colour table a GIF names in packed, 0 for none.
    """
    return 3 << (packed & 7) + 1 if packed & 0x80 else 0


def gif_frames(data: bytes) -> Iterator[tuple[int, int]]:
    """Returns:
        Per frame how far it reaches from the corner of the picture, up to
        the end of the GIF or of what is there of it.
    """
    at = 13 + colours(data[10])
    while data[at : at + 1] in {EXTENSION, FRAME}:
        if data[at : at + 1] == FRAME:
            left, top, width, height, packed = struct.unpack_from("<HHHHB", data, at + 1)
            yield left + width, top + height
            at += 11 + colours(packed)
        else:
            at += 2
        while data[at : at + 1] > b"\0":
            at += 1 + data[at]
        at += 1


def gif_size(data: bytes) -> tuple[int, int]:
    """Returns:
        The size a browser gives the picture: of its screen, or of a frame
        that reaches beyond it.
    """
    return tuple(map(max, zip(struct.unpack_from("<HH", data, 6), *gif_frames(data), strict=True)))


def png_moves(data: bytes) -> bool:
    """Returns:
        Whether a PNG names more than one frame before its picture.
    """
    at, name = 8, b""
    while name not in {b"IDAT", b"acTL"}:
        size, name = struct.unpack_from(">I4s", data, at)
        at += 12 + size
    return name == b"acTL"


def cleaned_size(data: bytes) -> tuple[int, int]:
    found = cleaned(data, "the picture")
    return found.width, found.height


SIZES: dict[str, Callable[[bytes], tuple[int, int]]] = {
    "image/png": cleaned_size,
    "image/jpeg": cleaned_size,
    "image/webp": cleaned_size,
    "image/gif": gif_size,
    "image/bmp": bitmap_size,
    "image/x-icon": lambda data: largest(icon_sizes(data)),
}
MOVES: dict[str, Callable[[bytes], bool]] = {
    "image/gif": lambda data: sum(1 for _ in gif_frames(data)) > 1,
    "image/png": png_moves,
    "image/webp": lambda data: data[12:16] == b"VP8X" and data[20] & 2 > 0,
}


def measured(data: bytes) -> dict:
    """Returns:
        {type, width, height, moving} of a picture; {reason} of content that
        is none, is broken or has more than PIXEL_LIMIT pixels.
    """
    content_type = sniffed(data)
    if not content_type:
        return {"reason": UNKNOWN}
    if content_type in UNSURE:
        return {"reason": UNSURE[content_type]}
    try:
        width, height = SIZES[content_type](data)
        moving = content_type in MOVES and MOVES[content_type](data)
    except ToolError as error:
        return {"reason": str(error)}
    except (ValueError, IndexError, struct.error):
        return {"reason": BROKEN}
    if width * height > PIXEL_LIMIT:
        return {"reason": TOO_MANY.format(width, height, PIXEL_LIMIT)}
    return {"type": content_type, "width": width, "height": height, "moving": moving}


def described(side: object) -> bool:
    return isinstance(side, dict) and {"oid", "size"} <= set(side) <= SIDE_KEYS and isinstance(side["oid"], str) and OBJECT_ID.fullmatch(side["oid"]) is not None


def sent_bytes(path: str, side: dict) -> bytes:
    """Returns:
        The picture a side carries, as long as it says.
    """
    try:
        data = base64.b64decode(side["data"], validate=True)
    except (TypeError, binascii.Error, ValueError):
        raise ToolError(f"the picture {path} is no base64") from None
    if len(data) != side["size"] or len(data) > imageparts.IMAGE_LIMIT:
        raise ToolError(f"the picture {path} must hold its size, at most {imageparts.IMAGE_LIMIT} bytes")
    return data


def side_checked(path: str, side: object, signed: tuple[int, str] | None) -> dict:
    """Args:
        side: {"oid", "size"}, with "data" when it travelled.
        signed: the size and sha256 the diff entry's note names for it, None
            for the old side of a changed picture, which no note names.
    """
    if not described(side):
        raise ToolError(f"every side of the picture {path} must be null or an object with oid and size, and data when it is sent")
    if type(side["size"]) is not int or side["size"] < 0 or (signed is not None and side["size"] != signed[0]):
        raise ToolError(f"the picture {path} has another size than its diff entry names")
    if "data" not in side:
        return {"oid": side["oid"], "size": side["size"]}
    data = sent_bytes(path, side)
    if imageparts.blob_id(data, len(side["oid"])) != side["oid"] or (signed is not None and hashlib.sha256(data).hexdigest() != signed[1]):
        raise ToolError(f"the picture {path} is not the one its diff entry names")
    return dict(side)


def in_both(path: str, sides: object, missing: set[str]) -> dict:
    """Args:
        missing: the sides that do not exist by the diff.

    Returns:
        sides, an old and a new one, null exactly for the missing.
    """
    if not isinstance(sides, dict) or set(sides) != set(imageparts.SIDES) or {name for name, side in sides.items() if side is None} != missing:
        raise ToolError(f"the picture {path} must have an old and a new side, null exactly for the one that does not exist")
    return sides


def shown_in(diff: list[dict], files: dict[str, dict]) -> tuple[dict[str, re.Match], dict[str, dict]]:
    """Returns:
        Per opaque file of diff a browser shows the match of its note, and
        per SVG its whole text on both sides.
    """
    opaque = {entry["path"]: NOTE.fullmatch(entry["note"]) for entry in diff if entry["status"] == "B" and imageparts.shows(entry["path"])}
    return opaque, {entry["path"]: files[entry["path"]] for entry in diff if imageparts.drawing(entry) and entry["path"] in files}


def valid_images(value: object, diff: list[dict], files: dict[str, dict]) -> dict[str, dict]:
    """Args:
        value: the images field of a request (client/imageparts.py).
        diff: its checked diff, [] for a request without.
        files: its checked whole files, {} for none.

    Returns:
        value, every path an opaque file of diff a browser shows, whose
        sides are what the note of its entry says: a missing one null, the
        signed one of the named size and sha256; or an SVG whose sides are
        the text of files, which the signed digest covers.
    """
    opaque, texts = shown_in(diff, files)
    if not isinstance(value, dict) or not set(value) <= {*opaque, *texts}:
        raise ToolError("images must map the path of a picture of the diff to its old and new side")
    return {path: opaque_sides(path, sides, opaque[path]) if path in opaque else drawn_sides(path, sides, texts[path]) for path, sides in value.items()}


def taken_images(payload: dict, diff: list[dict] | None, files: dict[str, dict] | None) -> dict[str, dict]:
    """Args:
        payload: a request, whose images leave it here.
        diff, files: its checked diff and whole files, None without.

    Returns:
        valid_images() of them, {} for a request without.
    """
    return valid_images(payload.pop("images"), diff if diff else [], files if files else {}) if "images" in payload else {}


def opaque_sides(path: str, sides: object, note: re.Match) -> dict:
    """Args:
        note: the match of NOTE on the note of its diff entry.
    """
    change, size, sha256 = note.groups()
    return {name: None if side is None else side_checked(path, side, (int(size), sha256) if name == SIGNED_SIDE[change] else None) for name, side in in_both(path, sides, MISSING_SIDE[change]).items()}


def drawn_sides(path: str, sides: object, texts: dict[str, str | None]) -> dict:
    """Args:
        texts: the old and the new whole text of the SVG.
    """
    missing = {name for name, text in texts.items() if text is None}
    found = {name: None if side is None else side_checked(path, side, None) for name, side in in_both(path, sides, missing).items()}
    if not drawn_as(found, texts):
        raise ToolError(f"the picture {path} is not the text its diff shows")
    return found


def drawn_as(sides: dict, texts: dict[str, str | None]) -> bool:
    """Args:
        sides, texts: as drawn_sides() takes them.

    Returns:
        Whether every side that was sent is the text of that side.
    """
    return all(side is None or "data" not in side or imageparts.same_text(base64.b64decode(side["data"]), texts[name]) for name, side in sides.items())


def images_file(folder: Path, kind_name: str, item_id: str) -> Path:
    return folder / f"{item_id}{IMAGES_SUFFIX[kind_name]}"


def images_bytes(images: dict[str, dict]) -> bytes:
    return json.dumps({"images": images}).encode("ascii")


def store_images(folder: Path, kind_name: str, item_id: str, images: dict[str, dict]) -> None:
    if images:
        write_atomic(images_file(folder, kind_name, item_id), images_bytes(images))


def attached_images(images: dict[str, dict]) -> dict[str, bytes]:
    """Returns the file a new review keeps its pictures in, by its suffix, none for no picture."""
    return {IMAGES_SUFFIX["review"]: images_bytes(images)} if images else {}


def store_asked(folder: Path, ask_id: str, shipped: tuple[list[dict] | None, dict[str, str], dict[str, dict]], images: dict[str, dict]) -> None:
    store_shipped(folder, ask_id, shipped)
    store_images(folder, "ask", ask_id, images)


def stored_images(folder: Path, kind_name: str, item_id: str) -> dict[str, dict]:
    found = read_json(images_file(folder, kind_name, item_id))
    return found["images"] if isinstance(found, dict) and isinstance(found.get("images"), dict) else {}


def shown_side(path: str, side: dict | None) -> dict | None:
    """Returns:
        {oid, bytes} with {sha256, type, width, height, moving} of a side
        the hub serves, an SVG without its size (drawings.judged()), else
        with {reason}; None
        for one that does not exist.
    """
    if side is None:
        return None
    named = {"oid": side["oid"], "bytes": side["size"]}
    if "data" not in side:
        over = side["size"] > imageparts.IMAGE_LIMIT
        return {**named, "reason": TOO_LARGE.format(side["size"], imageparts.IMAGE_LIMIT) if over else UNFIT.format(side["size"])}
    data = base64.b64decode(side["data"])
    return {**named, "sha256": hashlib.sha256(data).hexdigest(), **(drawings.judged(data) if limits.extension(path) == imageparts.SVG else measured(data))}


def listed(images: dict[str, dict]) -> dict[str, dict]:
    return {path: {name: shown_side(path, side) for name, side in sides.items()} for path, sides in images.items()}


class Drawing:
    def images_kept(self, kind_name: str, item_id: str) -> dict[str, dict]:
        """Returns:
            The pictures the request of a pending review or ask sent, none
            for one that sent none.

        Raises:
            Missing for an unknown item, for an SVG that is not the text the
            item's digest covers and for an item no longer pending, whose
            pictures are then deleted.
        """
        try:
            record = self.open_record(kind_name, item_id)
        except Conflict:
            raise Missing(item_id) from None
        images = stored_images(self.reviews.pages, kind_name, item_id)
        if any(limits.extension(path) == imageparts.SVG for path in images):
            files = self.bound_files(kind_name, record, stored_files(self.reviews.pages, kind_name, item_id))
            if not all(path in files and drawn_as(images[path], files[path]) for path in images if limits.extension(path) == imageparts.SVG):
                raise Missing(item_id)
        return images

    def images_of(self, kind_name: str, item_id: str) -> dict:
        return {"images": listed(self.images_kept(kind_name, item_id))}

    def image_of(self, kind_name: str, item_id: str, oid: str) -> tuple[str, bytes]:
        """Args:
            oid: the blob id of one side of a picture of the item.

        Returns:
            (content type, bytes) of it, the type its content says.

        Raises:
            Missing for any other id and for content that is no picture;
            Oversized for a side that was too large to be sent.
        """
        found = next(((path, side) for path, sides in self.images_kept(kind_name, item_id).items() for side in sides.values() if side is not None and side["oid"] == oid), None)
        if found is None:
            raise Missing(oid)
        shown = shown_side(*found)
        if "data" not in found[1]:
            raise Oversized(shown["reason"])
        if "reason" in shown:
            raise Missing(oid)
        return shown["type"], base64.b64decode(found[1]["data"])
