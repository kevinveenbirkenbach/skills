"""Requirement 483: PNG, JPEG and WebP by content, copied without place data."""

from __future__ import annotations

import struct
import unittest
import zlib

import _picture_files as files
from hub_support import HUB
from kvb_orchestrator import picturebytes
from kvb_orchestrator.errors import ToolError

RED = (208, 64, 32)
SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'


class TestPictureBytes(unittest.TestCase):
    def test_each_format_is_read_by_its_content_with_its_size(self):
        for data, kind, size in ((files.png(7, 5, RED, b""), "image/png", (7, 5)), (files.JPEG, "image/jpeg", (3, 2)), (files.WEBP, "image/webp", (3, 2)), (files.WEBP_WHOLE, "image/webp", (3, 2)), (files.told_webp(), "image/webp", (3, 2))):
            with self.subTest(kind=kind, size=size):
                found = picturebytes.cleaned(data, "a.png")
                self.assertEqual((found.type, (found.width, found.height)), (kind, size))

    def test_a_plain_picture_stays_as_it_is(self):
        for data in (files.png(7, 5, RED, b""), files.JPEG, files.WEBP, files.WEBP_WHOLE):
            with self.subTest(size=len(data)):
                self.assertEqual(picturebytes.cleaned(data, "a").data, data)

    def test_a_picture_of_the_harbour_is_read_whole(self):
        data = (HUB / "atlas" / "z0" / "crane.webp").read_bytes()
        found = picturebytes.cleaned(data, "crane.webp")
        self.assertEqual((found.type, found.data), ("image/webp", data))
        self.assertGreater(min(found.width, found.height), 16)

    def test_a_frame_and_the_name_of_a_colour_profile_tell_no_place_either(self):
        told = files.moving_webp(b"EXIF" + struct.pack("<I", 40) + files.PLACE.ljust(40)[:40])
        self.assertIn(files.PLACE[:20], told)
        self.assertEqual(picturebytes.cleaned(told, "a picture").data, files.moving_webp(b""))
        data = picturebytes.cleaned(files.profiled_png(), "a picture").data
        self.assertNotIn(files.PLACE, data)
        size, name = struct.unpack_from(">I4s", data, 33)
        body = data[41 : 41 + size]
        self.assertEqual((name, zlib.decompress(body[body.index(b"\0") + 2 :])), (b"iCCP", b"profile"))
        self.assertEqual(struct.unpack_from(">I", data, 41 + size)[0], zlib.crc32(data[37 : 41 + size]))

    def test_the_preview_and_the_tail_of_a_jpeg_segment_leave_and_its_colour_rule_stays(self):
        told = files.previewed_jpeg()
        self.assertEqual(told.count(files.PLACE), 2)
        rule = b"\xff\xee\x00\x0eAdobe\0d\0\0\0\0\1"
        self.assertEqual(picturebytes.cleaned(told, "a picture").data, files.JPEG[:20] + rule + files.JPEG[20:])

    def test_the_copy_tells_no_place_and_no_camera_and_keeps_the_picture(self):
        for told, plain in ((files.told_png(7, 5, RED), files.png(7, 5, RED, b"")), (files.told_jpeg(1), files.JPEG), (files.told_webp(), files.WEBP)):
            with self.subTest(size=len(told)):
                self.assertTrue(files.PLACE in told and files.CAMERA in told)
                data = picturebytes.cleaned(told, "a").data
                self.assertEqual((files.PLACE in data, files.CAMERA in data), (False, False))
                self.assertIn(plain[-20:], data)
        self.assertEqual(picturebytes.cleaned(files.told_jpeg(1), "a").data, files.JPEG)
        self.assertIn(b"pHYs", picturebytes.cleaned(files.told_png(7, 5, RED), "a").data)
        self.assertEqual(picturebytes.cleaned(files.told_webp(), "a").data[20], 0)

    def test_a_turned_photo_keeps_its_turn_and_nothing_else_of_its_exif_data(self):
        for turn, size in ((1, (3, 2)), (3, (3, 2)), (6, (2, 3)), (8, (2, 3)), (9, (3, 2))):
            with self.subTest(turn=turn):
                found = picturebytes.cleaned(files.told_jpeg(turn), "a")
                self.assertEqual((found.width, found.height), size)
                self.assertEqual(b"Exif" in found.data, turn in (3, 6, 8))
                self.assertEqual(picturebytes.cleaned(found.data, "a"), found)

    def test_a_renamed_drawing_and_any_other_content_is_refused(self):
        for data in (SVG, b"", b"GIF89a" + b"\0" * 20, b"%PDF-1.7", b"RIFF\0\0\0\0WAVEfmt ", b"\x89PNG"):
            with self.subTest(data=data[:8]), self.assertRaisesRegex(ToolError, r"logo\.png is no PNG, JPEG or WebP"):
                picturebytes.cleaned(data, "logo.png")

    def test_a_jpeg_with_a_mark_no_reader_reads_alike_is_refused(self):
        at = files.JPEG.index(b"\xff", 3)
        for mark in (0x00, 0x01, 0xD0, 0xD7, 0xD8):
            hidden = bytes((0xFF, mark, 0, 4, 9, 9))
            with self.subTest(mark=mark):
                self.assertEqual(picturebytes.cleaned(files.JPEG[:at] + b"\xff\xfe" + hidden[2:] + files.JPEG[at:], "a.jpg").data, files.JPEG)
                with self.assertRaises(ToolError):
                    picturebytes.cleaned(files.JPEG[:at] + hidden + files.JPEG[at:], "a.jpg")

    def test_a_broken_picture_is_refused_and_never_answers_without_an_end(self):
        whole = {"png": files.png(7, 5, RED, b""), "jpeg": files.JPEG, "webp": files.WEBP}
        for name, data in whole.items():
            for cut in range(12, len(data)):
                with self.subTest(name=name, cut=cut), self.assertRaises(ToolError):
                    picturebytes.cleaned(data[:cut], name)
        empty = files.png(0, 5, RED, b"")
        with self.assertRaisesRegex(ToolError, "no width"):
            picturebytes.cleaned(empty, "a")
        late = whole["png"][:8] + files.chunk(b"tEXt", b"a\0b") + whole["png"][8:]
        with self.assertRaisesRegex(ToolError, "broken picture"):
            picturebytes.cleaned(late, "a")

    def test_the_camera_block_is_read_in_both_byte_orders(self):
        for order, mark in (("<", b"II*\0"), (">", b"MM\0*")):
            block = mark + struct.pack(f"{order}IHHHIHH", 8, 1, 0x0112, 3, 1, 6, 0)
            with self.subTest(order=order):
                self.assertEqual(picturebytes.turned(block), 6)
        for block in (b"", b"II*\0", b"MM\0*" + struct.pack(">I", 900), b"XX*\0" + b"\0" * 20):
            with self.subTest(block=block[:4]):
                self.assertEqual(picturebytes.turned(block), 1)


if __name__ == "__main__":
    unittest.main()
