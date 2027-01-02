from __future__ import annotations

import base64
import hashlib
import importlib
import json
import secrets
import struct
import time
import unittest.mock
import zlib

import _image_files as pictures
from _match_support import MatchCase, git, runner, staged_diff
from _picture_files import chunk, png
from hub_support import ASK, signing
from kvb_orchestrator import diffimages, foldreasons
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.pictures import PIXEL_LIMIT

imageparts = importlib.import_module("imageparts")
imagesides = importlib.import_module("imagesides")
permission_hook = importlib.import_module("permission_hook")
hub_limits = importlib.import_module("hub_limits")
staged_tree = importlib.import_module("staged_tree")
trusting = importlib.import_module("trusting")
RED, BLUE = png(6, 4, (200, 30, 30), b""), png(6, 4, (30, 60, 200), b"")
SHADES = {"png": BLUE, "jpg": pictures.JPEG[:-2] + b"\xff\xfe\x00\x03a\xff\xd9", "gif": pictures.GIF_MOVING, "webp": pictures.WEBP_MOVING, "bmp": pictures.BMP + b"\0", "ico": pictures.ICO + b"\0"}


def wide_png(width: int, height: int) -> bytes:
    head = chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    return b"\x89PNG\r\n\x1a\n" + head + chunk(b"IDAT", zlib.compress(b"\0")) + chunk(b"IEND", b"")


def side(data: bytes) -> dict:
    return {"oid": imageparts.blob_id(data, 40), "size": len(data), "data": base64.b64encode(data).decode("ascii")}


def binary(path: str, data: bytes, status: str) -> dict:
    note = staged_diff.binary_note(len(data), hashlib.sha256(data).hexdigest(), status)
    return {"path": path, "status": "B", "mode": "100644", "additions": 0, "deletions": 0, "patch": "", "note": note}


class TestMeasured(unittest.TestCase):
    def test_every_format_a_browser_shows_is_known_by_its_content_with_its_size(self):
        for kind, (data, content_type, size) in pictures.SHOWN.items():
            with self.subTest(kind=kind):
                self.assertEqual(diffimages.measured(data), {"type": content_type, "width": size[0], "height": size[1], "moving": False})

    def test_a_picture_with_more_than_one_frame_is_named_as_moving(self):
        for data in (pictures.GIF_MOVING, pictures.WEBP_MOVING):
            self.assertTrue(diffimages.measured(data)["moving"], data[:12])

    def test_a_moving_picture_is_known_however_far_behind_its_facts_the_frames_stand(self):
        still, second = pictures.GIF[:-1], pictures.GIF[pictures.GIF.index(b",") : -1]
        head, rest = RED[:33], RED[33:]
        profile = chunk(b"iCCP", b"p\0\0" + zlib.compress(secrets.token_bytes(6000)))
        self.assertTrue(diffimages.measured(still + second + b";")["moving"])
        self.assertTrue(diffimages.measured(head + profile + chunk(b"acTL", struct.pack(">II", 2, 0)) + rest)["moving"])
        self.assertFalse(diffimages.measured(head + profile + rest)["moving"])

    def test_an_old_bitmap_has_the_size_its_short_header_names(self):
        old = b"BM" + struct.pack("<IHHI", 326, 0, 0, 26) + struct.pack("<IHHHH", 12, 10, 10, 1, 24) + bytes(320)
        found = diffimages.measured(old)
        self.assertEqual((found["width"], found["height"]), (10, 10))

    def test_the_largest_size_a_picture_names_anywhere_counts(self):
        at = pictures.GIF.index(b",")
        frame, far = (pictures.GIF[:at] + b"," + struct.pack("<HHHH", *box) + pictures.GIF[at + 9 :] for box in ((0, 0, 15_000, 15_000), (15_000, 15_000, 6, 4)))
        entry = struct.Struct("<BBBBHHII")
        bitmap = struct.pack("<IiiHHIIiiII", 40, 9_000, 18_000, 1, 32, 0, 0, 0, 0, 0, 0)
        large = b"\x89PNG\r\n\x1a\n" + struct.pack(">I4sII", 13, b"IHDR", 255, 4_000_000)
        cases = {
            "gif": frame, "gif far away": far,
            "icon": struct.pack("<HHH", 0, 1, 2) + entry.pack(0, 1, 0, 0, 1, 32, 40, 38) + entry.pack(255, 9, 0, 0, 1, 32, 24, 78) + struct.pack("<Iii", 40, 256, 2).ljust(40, b"\0") + large,
            "icon bitmap": struct.pack("<HHH", 0, 1, 1) + entry.pack(16, 16, 0, 0, 1, 32, 40, 22) + bitmap,
        }
        for name, data in cases.items():
            with self.subTest(name=name):
                self.assertIn(str(PIXEL_LIMIT), str(diffimages.measured(data).get("reason")))

    def test_what_a_browser_does_not_show_gets_a_reason_and_no_type(self):
        cases = {pictures.TIFF: "no picture a browser shows", pictures.HEIC: "no picture a browser shows", pictures.AVIF: "AVIF", pictures.AVIF_MOVING: "AVIF", b"<html>": "no picture a browser shows",
                 RED[:40]: "broken", pictures.GIF[:7]: "broken", wide_png(10_001, 5_000): str(PIXEL_LIMIT)}
        for data, reason in cases.items():
            with self.subTest(reason=reason, head=data[:8]):
                found = diffimages.measured(data)
                self.assertEqual(set(found), {"reason"})
                self.assertIn(reason, found["reason"])

    def test_an_icon_that_names_a_small_size_is_measured_by_the_picture_it_holds(self):
        inner = wide_png(10_001, 5_000)
        icon = struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", 16, 16, 0, 0, 1, 32, len(inner), 22) + inner
        self.assertIn(str(PIXEL_LIMIT), diffimages.measured(icon)["reason"])


class TestValidImages(unittest.TestCase):
    def test_the_side_the_note_names_must_be_exactly_that_content(self):
        diff = [binary("logo.png", BLUE, "M")]
        self.assertEqual(set(diffimages.valid_images({"logo.png": {"old": side(RED), "new": side(BLUE)}}, diff, {})), {"logo.png"})
        for sides in ({"old": side(BLUE), "new": side(RED)}, {"old": None, "new": side(BLUE)}, {"old": side(RED), "new": None}, {"new": side(BLUE)},
                      {"old": side(RED), "new": {**side(BLUE), "oid": side(RED)["oid"]}}, {"old": {**side(RED), "size": 1}, "new": side(BLUE)},
                      {"old": {**side(RED), "data": "no base64!"}, "new": side(BLUE)}, {"old": side(RED), "new": {**side(BLUE), "path": "/etc/passwd"}},
                      {"old": side(RED), "new": {"oid": side(BLUE)["oid"], "size": 1}}):
            with self.subTest(sides=str(sides)[:80]), self.assertRaises(ToolError):
                diffimages.valid_images({"logo.png": sides}, diff, {})

    def test_an_old_side_that_is_not_what_its_id_names_is_refused(self):
        with self.assertRaises(ToolError):
            diffimages.valid_images({"logo.png": {"old": {**side(RED), "oid": "0" * 40}, "new": side(BLUE)}}, [binary("logo.png", BLUE, "M")], {})

    def test_a_deleted_picture_is_held_against_its_old_side_and_an_added_one_against_its_new(self):
        for status, sides in (("D", {"old": side(RED), "new": None}), ("A", {"old": None, "new": side(RED)})):
            with self.subTest(status=status):
                self.assertTrue(diffimages.valid_images({"a.png": sides}, [binary("a.png", RED, status)], {}))
                with self.assertRaises(ToolError):
                    diffimages.valid_images({"a.png": sides}, [binary("a.png", BLUE, status)], {})

    def test_only_a_picture_of_the_diff_is_taken(self):
        text = {"path": "logo.png", "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": "@@ -1 +1 @@\n+x", "note": ""}
        for diff in ([], None, [binary("other.png", BLUE, "M")], [text], [binary("logo.png", BLUE, "M") | {"path": "logo.ttf"}]):
            with self.subTest(diff=diff), self.assertRaises(ToolError):
                diffimages.taken_images({"images": {"logo.png": {"old": side(RED), "new": side(BLUE)}}}, diff, None)

    def test_an_svg_must_be_the_text_the_signature_covers(self):
        entry = {"path": "a.svg", "status": "M", "mode": "100644", "additions": 1, "deletions": 1, "patch": "@@ -1 +1 @@\n-x\n+y", "note": ""}
        old, new = pictures.svg("red"), pictures.svg("blue")
        files = {"a.svg": {"old": old.decode().rstrip("\n"), "new": new.decode().rstrip("\n")}}
        self.assertTrue(diffimages.valid_images({"a.svg": {"old": side(old), "new": side(new)}}, [entry], files))
        for sides, whole, note in (({"old": side(new), "new": side(new)}, files, ""), ({"old": side(old), "new": side(new)}, {}, ""), ({"old": side(old), "new": side(new)}, files, hub_limits.MASKED)):
            with self.subTest(note=note, whole=len(whole)), self.assertRaises(ToolError):
                diffimages.valid_images({"a.svg": sides}, [{**entry, "note": note}], whole)

    def test_a_new_svg_has_no_side_before_and_both_sides_are_named(self):
        entry = {"path": "a.svg", "status": "A", "mode": "100644", "additions": 1, "deletions": 0, "patch": "@@ -0,0 +1 @@\n+y", "note": ""}
        new, files = side(pictures.svg("blue")), {"a.svg": {"old": None, "new": pictures.svg("blue").decode().rstrip("\n")}}
        self.assertTrue(diffimages.valid_images({"a.svg": {"old": None, "new": new}}, [entry], files))
        unsent = {"oid": "0" * 40, "size": 5}
        for sides in ({"old": unsent, "new": new}, {"old": None, "new": None}, {"new": new}, ["old", "new"], None):
            with self.subTest(sides=sides), self.assertRaisesRegex(ToolError, "null exactly for the one that does not exist"):
                diffimages.valid_images({"a.svg": sides}, [entry], files)

    def test_a_side_over_the_cap_is_refused(self):
        large = RED + bytes(imageparts.IMAGE_LIMIT)
        with self.assertRaises(ToolError):
            diffimages.valid_images({"a.png": {"old": None, "new": side(large)}}, [binary("a.png", large, "A")], {})


class TestFitted(unittest.TestCase):
    def test_what_does_not_fit_goes_without_its_content_and_then_not_at_all(self):
        images = {f"{name}.png": {"old": None, "new": side(RED + bytes(size))} for name, size in (("a", 10), ("b", 5000), ("c", 10))}
        room = imageparts.encoded_size(images) - 1000
        found = imageparts.fitted(images, room)
        self.assertEqual({path: "data" in sides["new"] for path, sides in found.items()}, {"a.png": True, "b.png": False, "c.png": True})
        self.assertLessEqual(imageparts.encoded_size(found), room)
        self.assertEqual(imageparts.fitted(images, 10), {})

    def test_pictures_that_fill_the_room_to_the_last_byte_all_go(self):
        images = {f"{name}.png": {"old": side(BLUE), "new": side(RED)} for name in ("a", "b", "\u00fc \"c\"")}
        room = imageparts.encoded_size(images)
        self.assertEqual(imageparts.fitted(images, room), images)
        self.assertNotEqual(imageparts.fitted(images, room - 1), images)

    def test_thousands_of_pictures_are_fitted_in_moments(self):
        images = {f"{at}.png": {"old": None, "new": side(RED)} for at in range(6000)}
        started = time.process_time()
        self.assertEqual(imageparts.fitted(images, hub_limits.DIFF_BODY_LIMIT), images)
        self.assertLess(time.process_time() - started, 5)

    def test_a_request_without_its_whole_files_takes_no_picture(self):
        images = {"a.png": {"old": None, "new": side(RED)}}
        self.assertEqual(imageparts.pictured({"files": {}}, images, 0), {"files": {}, "images": images})
        self.assertEqual(imageparts.pictured({"files_sha256": "ab"}, images, 0), {"files_sha256": "ab"})
        self.assertEqual(imageparts.pictured({"files": {}}, images, hub_limits.DIFF_BODY_LIMIT), {"files": {}})

    def test_a_path_the_change_does_not_hold_sends_nothing(self):
        held = ("100644", "0" * 40)
        self.assertEqual(imagesides.pairs_of(({}, {"a.png": held}, None), [{"path": "a.png"}, {"path": "b.png"}]), {"a.png": (None, held)})


class TestImagesOnACard(MatchCase):
    def setUp(self):
        super().setUp()
        self.claim("s1", "Skills session")
        self.repo = self.work / "demo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "feature/match")
        for kind, (data, _, _) in pictures.SHOWN.items():
            (self.repo / f"changed.{kind}").write_bytes(data)
        (self.repo / "gone.png").write_bytes(RED)
        (self.repo / "drawn.svg").write_bytes(pictures.svg("red"))
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")

    def change(self, files: dict[str, bytes | None]) -> None:
        for name, data in files.items():
            if data is None:
                (self.repo / name).unlink()
            else:
                (self.repo / name).write_bytes(data)
        git(self.repo, "add", "-A")

    def listed(self, kind: str, item_id: str) -> dict:
        status, _, body = self.get(f"/api/diffs/{kind}/{item_id}/images")
        self.assertEqual(status, 200, body)
        return json.loads(body)["images"]

    def test_every_format_travels_with_the_review_and_is_served_by_its_blob_id(self):
        self.change({**{f"changed.{kind}": data for kind, data in SHADES.items()}, "gone.png": None, "fresh.gif": pictures.GIF, "drawn.svg": pictures.svg("blue")})
        review = self.add(self.repo)
        found = self.listed("review", review)
        self.assertEqual(set(found), {*(f"changed.{kind}" for kind in SHADES), "gone.png", "fresh.gif", "drawn.svg"})
        self.assertEqual([name for name in ("old", "new") if found["gone.png"][name] is None] + [name for name in ("old", "new") if found["fresh.gif"][name] is None], ["new", "old"])
        for kind, (before, content_type, _) in {**pictures.SHOWN, "svg": (pictures.svg("red"), "image/svg+xml", None)}.items():
            path, after = ("drawn.svg", pictures.svg("blue")) if kind == "svg" else (f"changed.{kind}", SHADES[kind])
            for name, data in (("old", before), ("new", after)):
                with self.subTest(kind=kind, side=name):
                    self.assertEqual((found[path][name]["oid"], found[path][name]["sha256"], found[path][name]["bytes"]), (imageparts.blob_id(data, 40), hashlib.sha256(data).hexdigest(), len(data)))
                    status, headers, body = self.get(f"/api/diffs/review/{review}/images/{found[path][name]['oid']}")
                    self.assertEqual((status, body, headers["content-type"], headers["x-content-type-options"]), (200, data, content_type, "nosniff"))
                    self.assertIn("default-src 'none'", headers["content-security-policy"])

    def test_only_a_blob_of_this_card_is_served(self):
        self.change({"changed.png": BLUE})
        review = self.add(self.repo)
        shown = git(self.repo, "rev-parse", ":changed.png").strip()
        self.assertEqual(self.get(f"/api/diffs/review/{review}/images/{shown}")[0], 200)
        text = git(self.repo, "rev-parse", ":drawn.svg").strip()
        for route in (f"review/{review}/images/{text}", f"review/{review}/images/{'0' * 40}", f"review/{review}/images/{shown[:12]}", f"review/{'0' * 16}/images/{shown}", f"ask/{review}/images/{shown}",
                      f"review/{'0' * 16}/images", f"review/{review}/images/..%2F{shown}"):
            with self.subTest(route=route):
                self.assertEqual(self.get(f"/api/diffs/{route}")[0], 404)

    def test_a_picture_over_the_cap_is_refused_with_its_size(self):
        large = RED + bytes(imageparts.IMAGE_LIMIT)
        self.change({"changed.png": large})
        review = self.add(self.repo)
        sides = self.listed("review", review)["changed.png"]
        self.assertEqual((set(sides["new"]), sides["old"]["type"]), ({"oid", "bytes", "reason"}, "image/png"))
        self.assertIn(str(len(large)), sides["new"]["reason"])
        status, _, body = self.get(f"/api/diffs/review/{review}/images/{sides['new']['oid']}")
        self.assertEqual((status, str(len(large)).encode() in body), (413, True))

    def test_what_a_browser_does_not_show_is_not_served(self):
        self.change({"changed.png": RED[:40]})
        review = self.add(self.repo)
        broken = self.listed("review", review)["changed.png"]["new"]
        self.assertIn("broken", broken["reason"])
        self.assertEqual(self.get(f"/api/diffs/review/{review}/images/{broken['oid']}")[0], 404)

    def test_the_signed_digest_and_the_commit_check_know_nothing_of_the_pictures(self):
        self.change({"changed.png": BLUE, "drawn.svg": pictures.svg("blue")})
        with_pictures = self.httpd.hub.reviews.get(self.add(self.repo))
        self.assertEqual(set(self.listed("review", with_pictures["id"])), {"changed.png", "drawn.svg"})
        with unittest.mock.patch.object(imagesides, "changed_images", return_value={}):
            without = self.httpd.hub.reviews.get(self.add(self.repo))
        self.assertEqual(self.listed("review", without["id"]), {})
        for record in (with_pictures, without):
            with unittest.mock.patch.object(staged_diff, "CACHE", self.work / "rules-cache.json"):
                diff, sealed, files = staged_diff.commit_tree_review(self.repo, record["tree"], [record["parent"]], self.rules)
            digest = signing.review_digest(diff, sealed, files, record["salt"], record["rules_sha256"], record["message"], record["parent"], "", "")
            self.assertEqual(record["diff_sha256"], digest)

    def test_the_pictures_leave_the_hub_once_the_card_is_decided(self):
        self.change({"changed.png": BLUE})
        review = self.add(self.repo)
        oid = self.listed("review", review)["changed.png"]["new"]["oid"]
        kept = self.state / "pages" / f"{review}.review-images.json"
        self.assertTrue(kept.is_file())
        self.assertEqual(self.call("POST", f"/reviews/{review}/reject", b"", self.guard(self.host))[0], 200)
        self.assertFalse(kept.exists())
        for route in ("images", f"images/{oid}"):
            self.assertEqual(self.get(f"/api/diffs/review/{review}/{route}")[0], 404)

    def test_a_masked_svg_and_one_with_a_hidden_character_send_no_picture(self):
        self.change({"drawn.svg": pictures.svg("blue"), "hidden.svg": pictures.svg("red").replace(b"<rect", b"\x1b<rect"), "plain.svg": pictures.svg("green")})
        self.assertEqual(set(self.listed("review", self.add(self.repo))), {"drawn.svg", "plain.svg"})
        tree, head = git(self.repo, "write-tree").strip(), git(self.repo, "rev-parse", "HEAD").strip()
        with unittest.mock.patch.object(staged_diff, "CACHE", self.work / "rules-cache.json"):
            diff, _, files = staged_diff.commit_tree_review(self.repo, tree, [head], self.rules)
        masked = [{**entry, "note": hub_limits.MASKED if entry["path"] == "drawn.svg" else entry["note"]} for entry in diff]
        self.assertEqual(set(imagesides.changed_images(self.repo, tree, [head], masked, files)), {"plain.svg"})
        self.assertEqual(imagesides.changed_images(self.repo, tree, [head], diff, {}), {})

    def test_a_moved_picture_shows_what_it_was_before(self):
        git(self.repo, "mv", "changed.bmp", "kept.bmp")
        tree, head = git(self.repo, "write-tree").strip(), git(self.repo, "rev-parse", "HEAD").strip()
        moved = {**binary("kept.bmp", pictures.BMP, "M"), "from": "changed.bmp"}
        sides = imagesides.changed_images(self.repo, tree, [head], [moved], {})["kept.bmp"]
        self.assertEqual(sides, {"old": side(pictures.BMP), "new": side(pictures.BMP)})

    def test_an_svg_that_draws_itself_over_and_over_shows_its_text_and_is_not_served(self):
        self.change({"drawn.svg": b'<svg xmlns="http://www.w3.org/2000/svg"><g id="a"><use href="#a"/></g></svg>\n'})
        review = self.add(self.repo)
        new = self.listed("review", review)["drawn.svg"]["new"]
        self.assertIn("only its text shows", new["reason"])
        self.assertEqual(self.get(f"/api/diffs/review/{review}/images/{new['oid']}")[0], 404)

    def test_an_svg_that_no_longer_is_the_signed_text_is_not_served(self):
        self.change({"drawn.svg": pictures.svg("blue")})
        review = self.add(self.repo)
        kept = self.state / "pages" / f"{review}.review-images.json"
        images = json.loads(kept.read_text(encoding="utf-8"))
        images["images"]["drawn.svg"]["new"] = side(pictures.svg("green"))
        kept.write_text(json.dumps(images), encoding="utf-8")
        self.assertEqual(self.get(f"/api/diffs/review/{review}/images")[0], 404)

    def test_a_card_whose_pictures_cannot_be_read_goes_without_them(self):
        self.change({"changed.png": BLUE})
        with unittest.mock.patch.object(imagesides, "blob_sizes", side_effect=staged_diff.DiffError("gone")):
            review = self.add(self.repo)
        self.assertEqual(self.listed("review", review), {})
        self.assertEqual([entry["path"] for entry in json.loads(self.get(f"/api/diffs/review/{review}")[2])["diff"]], ["changed.png"])

    def asked(self) -> tuple[dict, dict]:
        """Returns:
            The question of a commit in the repository and what its card shows, bound as the permission hook binds it.
        """
        ask = {**ASK, "command": "git commit -m x", "cwd": str(self.repo)}
        with unittest.mock.patch.object(staged_diff, "CACHE", self.work / "rules-cache.json"):
            shown = permission_hook.commit_shown(ask, self.rules)[1]
        return ask, permission_hook.bound_shown(shown, secrets.token_hex(32), staged_diff.rules_digest(self.rules))

    def test_the_ask_of_a_commit_shows_its_pictures(self):
        self.change({"changed.png": BLUE, "drawn.svg": pictures.svg("blue")})
        ask, bound = self.asked()
        ask_id, digest = permission_hook.create(f"http://{self.host}", ask, 60.0, bound, {})
        self.assertEqual({path: sides["new"]["type"] for path, sides in self.listed("ask", ask_id).items()}, {"changed.png": "image/png", "drawn.svg": "image/svg+xml"})
        self.assertEqual(digest, self.httpd.hub.asks.get(ask_id)["diff_sha256"])
        self.assertEqual(self.call("POST", f"/api/asks/{ask_id}/deny", b"", self.guard(self.host))[0], 200)
        self.assertEqual(self.get(f"/api/diffs/ask/{ask_id}/images")[0], 404)

    def test_an_ask_sent_again_is_the_card_with_its_pictures_and_another_picture_gets_its_own(self):
        green, cards = png(6, 4, (30, 160, 60), b""), []
        for data, times in ((BLUE, 2), (green, 1)):
            self.change({"changed.png": data})
            ask, bound = self.asked()
            cards += [permission_hook.create(f"http://{self.host}", ask, 60.0, bound, {"sent": "0" * 32})[0] for _ in range(times)]
        self.assertEqual((cards[0] == cards[1], cards[1] == cards[2]), (True, False))
        self.assertEqual([self.listed("ask", card)["changed.png"]["new"]["oid"] for card in cards[1:]], [imageparts.blob_id(data, 40) for data in (BLUE, green)])

    def test_an_ask_sends_only_the_pictures_its_limit_has_room_for(self):
        large = png(6, 4, (30, 60, 200), secrets.token_bytes(4000))
        self.change({"changed.png": large})
        ask, bound = self.asked()
        with unittest.mock.patch.object(permission_hook.hub_limits, "DIFF_BODY_LIMIT", 4000):
            ask_id, _ = permission_hook.create(f"http://{self.host}", ask, 60.0, bound, {})
        self.assertIn(f"{len(large)} bytes", self.listed("ask", ask_id)["changed.png"]["new"]["reason"])

    def test_the_resolution_of_a_merge_sends_no_picture(self):
        self.change({"changed.png": BLUE})
        tree, head = git(self.repo, "write-tree").strip(), git(self.repo, "rev-parse", "HEAD").strip()
        with unittest.mock.patch.object(staged_diff, "CACHE", self.work / "rules-cache.json"):
            diff, _, files = staged_diff.commit_tree_review(self.repo, tree, [head], self.rules)
        review = {"tree": tree, "diff": diff, "files": files}
        self.assertEqual(set(trusting.with_images(self.repo, head, "", review)["images"]), {"changed.png"})
        self.assertEqual(trusting.with_images(self.repo, f"{head} {head}", staged_tree.RESOLUTION, review), review)

    def test_a_review_the_runner_previews_shows_its_pictures(self):
        self.change({"changed.png": BLUE})
        review = self.add(self.repo)
        for suffix in ("diff", "images"):
            (self.httpd.hub.reviews.pages / f"{review}.review-{suffix}.json").unlink()
        self.httpd.hub.reviews.change(review, {"diff_sha256": "", "diff_files": None})
        row = next(row for row in self.httpd.hub.preview_rows()["reviews"] if row["id"] == review)
        with unittest.mock.patch.object(staged_diff, "CACHE", self.work / "rules-cache.json"):
            shown = runner.review_preview(row, self.rules)
        self.assertEqual(set(shown["images"]), {"changed.png"})
        status, _, body = self.post_json("/api/runner/previews", shown, self.client())
        self.assertEqual(status, 200, body)
        self.assertEqual(set(self.httpd.hub.images_of("review", review)["images"]), {"changed.png"})

    def test_a_picture_is_no_binary_fold_and_a_font_stays_one(self):
        reasons = {path: foldreasons.diff_reason(binary(path, BLUE, "M")) for path in ("a.png", "a.ICO", "a.tiff", "a.heic", "a.woff2")}
        self.assertEqual(reasons, {"a.png": "", "a.ICO": "", "a.tiff": "binary", "a.heic": "binary", "a.woff2": "binary"})


if __name__ == "__main__":
    unittest.main()
