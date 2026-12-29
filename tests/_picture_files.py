"""Small real pictures, some with data about place, time and camera."""

from __future__ import annotations

import base64
import struct
import zlib

PLACE = b"GPS 52.5200 N 13.4050 E"
CAMERA = b"Camera model X100"
JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAAAAAAD/2wBDAA0JCgsKCA0LCgsODg0PEyAVExISEyccHhcgLikxMC4pLSwzOko+MzZGNywtQFdBRkxOUlNSMj5aYVpQYEpRUk//2wBDAQ4ODhMREyYVFSZP"
    "NS01T09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT0//wAARCAACAAMDASIAAhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAT/xAAUEAEAAAAA"
    "AAAAAAAAAAAAAAAA/8QAFQEBAQAAAAAAAAAAAAAAAAAABQb/xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oADAMBAAIRAxEAPwCAAQq3/9k="
)
WEBP = base64.b64decode("UklGRjoAAABXRUJQVlA4IC4AAADQAQCdASoDAAIAAgA0JaACdLoB+AADsAD+7ylH/pNnkGfIM/P3/+LO7pZ10AAA")
WEBP_WHOLE = base64.b64decode("UklGRh4AAABXRUJQVlA4TBEAAAAvAkAAAAdQsIIUuv+BiOh/AAA=")


def chunk(name: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body))


def png(width: int, height: int, colour: tuple[int, int, int], extra: bytes) -> bytes:
    """Args:
        width: its width in pixels.
        height: its height in pixels.
        colour: the red, green and blue of every pixel.
        extra: chunks set between its head and its content.
    """
    rows = zlib.compress((b"\0" + bytes(colour) * width) * height, 9)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + extra + chunk(b"IDAT", rows) + chunk(b"IEND", b"")


def told_png(width: int, height: int, colour: tuple[int, int, int]) -> bytes:
    """Returns:
        A PNG whose texts, Exif data and tail tell the place and the camera.
    """
    return png(width, height, colour, chunk(b"tEXt", b"Comment\0" + PLACE) + chunk(b"eXIf", b"MM\0*" + CAMERA) + chunk(b"pHYs", struct.pack(">IIB", 2835, 2835, 1))) + PLACE


def exif(turn: int) -> bytes:
    """Args:
        turn: how the camera was turned, 1 to 8.

    Returns:
        An Exif segment with the camera, the turn and the place.
    """
    block = b"II*\0" + struct.pack("<IHHHIIHHIHHI", 8, 2, 0x010F, 2, len(CAMERA), 38, 0x0112, 3, 1, turn, 0, 0) + CAMERA + PLACE
    body = b"Exif\0\0" + block
    return b"\xff\xe1" + struct.pack(">H", len(body) + 2) + body


def told_jpeg(turn: int) -> bytes:
    """Args:
        turn: as exif() takes it.

    Returns:
        A JPEG of 3 by 2 pixels with Exif data, XMP data, a comment and a
        tail that tell the place and the camera.
    """
    xmp = b"http://ns.adobe.com/xap/1.0/\0" + PLACE
    segments = b"".join(mark + struct.pack(">H", len(body) + 2) + body for mark, body in ((b"\xff\xe1", xmp), (b"\xff\xfe", CAMERA), (b"\xff\xe2", b"MPF\0" + PLACE)))
    return JPEG[:2] + exif(turn) + segments + JPEG[2:] + PLACE


def previewed_jpeg() -> bytes:
    """Returns:
        A JPEG of 3 by 2 pixels whose JFIF segment holds a preview and whose
        Adobe segment has a tail, both with the place in it.
    """
    preview = PLACE.ljust(27)
    parts = ((b"\xff\xe0", JPEG[6:18] + b"\x03\x03" + preview), (b"\xff\xee", b"Adobe\0d\0\0\0\0\1" + PLACE))
    return JPEG[:2] + b"".join(mark + struct.pack(">H", len(body) + 2) + body for mark, body in parts) + JPEG[20:]


def told_webp() -> bytes:
    """Returns:
        A WebP of 3 by 2 pixels in the extended form with Exif and XMP data.
    """
    head = b"VP8X" + struct.pack("<I", 10) + bytes((0x0C, 0, 0, 0)) + (2).to_bytes(3, "little") + (1).to_bytes(3, "little")
    told = b"".join(name + struct.pack("<I", len(body)) + body + b"\0" * (len(body) % 2) for name, body in ((b"EXIF", CAMERA), (b"XMP ", PLACE)))
    inner = b"WEBP" + head + WEBP[12:] + told
    return b"RIFF" + struct.pack("<I", len(inner)) + inner


def profiled_png() -> bytes:
    """Returns:
        A PNG whose colour profile is named after the place.
    """
    return png(4, 4, (1, 2, 3), chunk(b"iCCP", PLACE + b"\0\0" + zlib.compress(b"profile")))


def moving_webp(inner: bytes) -> bytes:
    """Args:
        inner: chunks set behind the picture of its one frame.
    """
    frame = bytes(16) + WEBP[12:] + inner
    body = b"WEBP" + b"".join(name + struct.pack("<I", len(part)) + part for name, part in ((b"VP8X", bytes((2, 0, 0, 0, 2, 0, 0, 1, 0, 0))), (b"ANIM", bytes(6)), (b"ANMF", frame)))
    return b"RIFF" + struct.pack("<I", len(body)) + body
