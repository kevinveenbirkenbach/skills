from __future__ import annotations

import struct
import zlib
from collections.abc import Iterator
from typing import NamedTuple

from .errors import ToolError

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
PNG_KEPT = frozenset((b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"iCCP", b"cICP", b"sBIT", b"bKGD", b"hIST", b"pHYs", b"acTL", b"fcTL", b"fdAT"))
PROFILE_NAME = b"icc"
JPEG_MAGIC = b"\xff\xd8\xff"
JPEG_SIZES = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}
SCAN = 0xDA
EXIF = 0xE1
JPEG_KEPT = JPEG_SIZES | {0xC4, 0xCC, 0xDB, 0xDC, 0xDD, SCAN}
JPEG_LEADS = {0xE0: b"JFIF\0", 0xE2: b"ICC_PROFILE\0", 0xEE: b"Adobe"}
JPEG_FACTS = {0xE0: (12, b"\0\0"), 0xEE: (12, b"")}
RESTARTS = frozenset(range(0xD0, 0xD8))
LONE = RESTARTS | {0x00, 0x01, 0xD8}
EXIF_LEAD = b"Exif\0\0"
TURN_TAG = 0x0112
WEBP_KEPT = frozenset((b"VP8 ", b"VP8L", b"VP8X", b"ALPH", b"ANIM", b"ANMF", b"ICCP"))
FRAME_KEPT = frozenset((b"VP8 ", b"VP8L", b"ALPH"))
FRAME_HEAD = 16
WEBP_TOLD = 0x0C


class Picture(NamedTuple):
    type: str
    width: int
    height: int
    data: bytes


def unnamed_profile(chunk: bytes) -> bytes:
    """Args:
        chunk: an iCCP chunk of a PNG picture.

    Returns:
        The chunk with PROFILE_NAME in place of the name its writer gave the
        colour profile, a free text.
    """
    body = chunk[8:-4]
    named = b"iCCP" + PROFILE_NAME + body[body.index(b"\0") :]
    return struct.pack(">I", len(named) - 4) + named + struct.pack(">I", zlib.crc32(named))


def png(data: bytes) -> Picture:
    """Returns:
        The picture up to its IEND with PNG_KEPT chunks only, so its texts,
        its Exif data and what follows it are gone.
    """
    kept, at, name = [PNG_MAGIC], len(PNG_MAGIC), b""
    width, height = struct.unpack_from(">II", data, 16)
    while name != b"IEND":
        size, name = struct.unpack_from(">I4s", data, at)
        chunk = data[at : at + 12 + size]
        if len(chunk) != 12 + size or (len(kept) == 1) != (name == b"IHDR"):
            raise ValueError("a chunk is cut or out of place")
        if name in PNG_KEPT:
            kept.append(unnamed_profile(chunk) if name == b"iCCP" else chunk)
        at += len(chunk)
    return Picture("image/png", width, height, b"".join(kept))


def turned(exif: bytes) -> int:
    """Args:
        exif: the TIFF block of an Exif segment.

    Returns:
        How the camera was turned, 1 to 8, 1 for upright and for a block
        that does not say.
    """
    order = {b"II": "<", b"MM": ">"}.get(exif[:2])
    if order is None:
        return 1
    try:
        first = struct.unpack_from(f"{order}I", exif, 4)[0]
        for index in range(struct.unpack_from(f"{order}H", exif, first)[0]):
            tag, _, _, value = struct.unpack_from(f"{order}HHIH", exif, first + 2 + 12 * index)
            if tag == TURN_TAG:
                return value if 1 <= value <= 8 else 1
    except struct.error:
        return 1
    return 1


def turn_segment(turn: int) -> bytes:
    """Returns:
        An Exif segment that holds the turn and nothing else.
    """
    block = EXIF_LEAD + b"MM\0*" + struct.pack(">IHHHIHHI", 8, 1, TURN_TAG, 3, 1, turn, 0, 0)
    return b"\xff\xe1" + struct.pack(">H", len(block) + 2) + block


def scan_end(data: bytes, at: int) -> int:
    """Args:
        at: where the coded data of a scan starts.

    Returns:
        Where its next marker starts, past stuffed bytes and restarts.
    """
    while True:
        at = data.index(b"\xff", at)
        if data[at + 1] == 0 or data[at + 1] in RESTARTS:
            at += 2
        elif data[at + 1] == 0xFF:
            at += 1
        else:
            return at


def segments(data: bytes) -> Iterator[tuple[int, bytes, bytes]]:
    """Returns:
        (mark, segment, coded) of each segment up to the end mark, coded
        being the data of the scan it starts, b"" for any other.
    """
    at = 2
    while data[at : at + 2] != b"\xff\xd9":
        if data[at] != 0xFF:
            raise ValueError("a segment is out of place")
        mark = data[at + 1]
        if mark == 0xFF:
            at += 1
            continue
        if mark in LONE:
            raise ValueError("a mark without a segment is out of place")
        length = struct.unpack_from(">H", data, at + 2)[0]
        segment = data[at : at + 2 + length]
        if length < 2 or len(segment) != 2 + length:
            raise ValueError("a segment is cut")
        at += len(segment)
        end = scan_end(data, at) if mark == SCAN else at
        yield mark, segment, data[at:end]
        at = end


def plain_segment(mark: int, segment: bytes) -> bytes:
    """Args:
        mark: the mark of the segment.
        segment: the whole of it.

    Returns:
        The segment; one of JPEG_FACTS with its fixed fields only, so the
        small preview and whatever a writer put behind them are gone.
    """
    if mark not in JPEG_FACTS:
        return segment
    length, end = JPEG_FACTS[mark]
    body = segment[4 : 4 + length]
    if len(body) != length:
        raise ValueError("a segment is cut")
    return segment[:2] + struct.pack(">H", 2 + length + len(end)) + body + end


def names_facts(mark: int, body: bytes) -> bool:
    """Args:
        mark: the mark of a segment.
        body: its content.

    Returns:
        Whether the picture needs the segment to be drawn.
    """
    return mark in JPEG_KEPT or (mark in JPEG_LEADS and body.startswith(JPEG_LEADS[mark]))


def jpeg(data: bytes) -> Picture:
    """Returns:
        The picture up to its end mark without comments, Exif, XMP, maker
        segments and the preview; of the Exif data the turn alone stays, as
        the picture would lie on its side without it.
    """
    kept, turn, size = [], 1, None
    for mark, segment, coded in segments(data):
        body = segment[4:]
        if mark == EXIF and body.startswith(EXIF_LEAD):
            turn = turned(body[len(EXIF_LEAD) :])
        if names_facts(mark, body):
            kept.append(plain_segment(mark, segment) + coded)
        if mark in JPEG_SIZES:
            if size is not None:
                raise ValueError("it names two sizes")
            size = struct.unpack_from(">HH", body, 1)
    if size is None:
        raise ValueError("it names no size")
    height, width = size if turn < 5 else size[::-1]
    return Picture("image/jpeg", width, height, b"\xff\xd8" + (turn_segment(turn) if turn > 1 else b"") + b"".join(kept) + b"\xff\xd9")


def webp_size(name: bytes, body: bytes) -> tuple[int, int] | None:
    """Args:
        name: a chunk's name.
        body: its content.

    Returns:
        (width, height) of a chunk that names the size of the picture, None
        for any other.
    """
    if name == b"VP8X":
        return int.from_bytes(body[4:7], "little") + 1, int.from_bytes(body[7:10], "little") + 1
    if name == b"VP8 ":
        width, height = struct.unpack_from("<HH", body, 6)
        return width & 0x3FFF, height & 0x3FFF
    if name == b"VP8L":
        bits = struct.unpack_from("<I", body, 1)[0]
        return (bits & 0x3FFF) + 1, (bits >> 14 & 0x3FFF) + 1
    return None


def chunks(data: bytes) -> Iterator[tuple[bytes, bytes]]:
    """Args:
        data: the chunks of a WebP picture or of one of its frames.

    Returns:
        (name, content) of each.
    """
    at = 0
    while at < len(data):
        name, length = struct.unpack_from("<4sI", data, at)
        body = data[at + 8 : at + 8 + length]
        if len(body) != length:
            raise ValueError("a chunk is cut")
        yield name, body
        at += 8 + length + length % 2


def chunk_of(name: bytes, body: bytes) -> bytes:
    return name + struct.pack("<I", len(body)) + body + b"\0" * (len(body) % 2)


def webp_body(name: bytes, body: bytes) -> bytes:
    """Args:
        name: a chunk's name.
        body: its content.

    Returns:
        What stays of it: a VP8X without the marks of the Exif and XMP data
        that left, an ANMF frame with its FRAME_KEPT chunks only.
    """
    if name == b"VP8X":
        return bytes((body[0] & ~WEBP_TOLD,)) + body[1:]
    if name == b"ANMF":
        return body[:FRAME_HEAD] + b"".join(chunk_of(*part) for part in chunks(body[FRAME_HEAD:]) if part[0] in FRAME_KEPT)
    return body


def webp(data: bytes) -> Picture:
    """Returns:
        The picture with WEBP_KEPT chunks only, each as webp_body() leaves
        it.
    """
    end, kept, size = 8 + struct.unpack_from("<I", data, 4)[0], [], None
    if end > len(data):
        raise ValueError("it is cut")
    for name, body in chunks(data[12:end]):
        size = size or webp_size(name, body)
        if name in WEBP_KEPT:
            kept.append(chunk_of(name, webp_body(name, body)))
    if size is None:
        raise ValueError("it names no size")
    inner = b"WEBP" + b"".join(kept)
    return Picture("image/webp", *size, b"RIFF" + struct.pack("<I", len(inner)) + inner)


def cleaned(data: bytes, name: str) -> Picture:
    """Args:
        data: the content of a picture file.
        name: how a refusal names it.

    Returns:
        The PNG, JPEG or WebP picture its content holds, whatever the name
        says, without the data about place, time and camera.

    Raises:
        ToolError for any other content and for a broken picture.
    """
    read = png if data.startswith(PNG_MAGIC) else jpeg if data.startswith(JPEG_MAGIC) else webp if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else None
    if read is None:
        raise ToolError(f"{name} is no PNG, JPEG or WebP picture by its content")
    try:
        found = read(data)
    except (ValueError, IndexError, struct.error) as error:
        raise ToolError(f"{name} is a broken picture: {error}") from None
    if not found.width or not found.height:
        raise ToolError(f"{name} is a broken picture: it has no width or no height")
    return found
