"""Requirement 483 in the hub: pictures are copied, refused, signed and removed."""

from __future__ import annotations

import hashlib
import json
import os
import unittest.mock
from pathlib import Path

import _picture_files as files
from hub_support import OPTIONS, signing
from kvb_orchestrator import batches, pictures, sharedfiles
from test_hub_card_pages import PICK, UNKNOWN, CardPagesCase

RED, BLUE, GREEN = (208, 64, 32), (32, 96, 208), (32, 160, 64)
WORDS = "The hub in the evening"
QUESTION = "Which sky fits?"


class PicturesCase(CardPagesCase):
    def picture(self, name: str, data: bytes) -> str:
        path = self.pages / name
        path.write_bytes(data)
        return str(path)

    def ask_with(self, shown: list, per_option: list[list]) -> dict:
        """Args:
            shown: the pictures of the card.
            per_option: those of each of OPTIONS.

        Returns:
            The answer of decision_request.
        """
        options = [{**option, "pictures": found} for option, found in zip(OPTIONS, per_option, strict=True)]
        return self.tool("decision_request", {"question": QUESTION, "options": options, "agent": "Skills", "recommended": PICK, "pictures": shown})

    def sent(self, shown: list, per_option: list[list]) -> str:
        result = self.ask_with(shown, per_option)
        self.assertFalse(result["isError"], result)
        return result["structuredContent"]["id"]

    def three(self) -> str:
        """Returns:
            The id of a decision with one picture on the card and one per
            option, the second a photo that tells its place.
        """
        found = [{"path": self.picture(name, data), "text": text} for name, data, text in (
            ("sky.png", files.png(120, 80, RED, b""), WORDS), ("a.jpg", files.told_jpeg(1), "Merged"), ("b.webp", files.WEBP, "Not merged"))]
        return self.sent(found[:1], [found[1:2], found[2:]])


class TestHubPictures(PicturesCase):
    def test_the_card_names_each_picture_beside_its_option_and_the_hub_serves_the_clean_copy(self):
        decision_id = self.three()
        card = next(card for card in json.loads(self.get("/api/match")[2])["cards"] if card["ref"] == decision_id)
        self.assertEqual([(one["n"], one["option"], one["text"], one["type"], one["width"], one["height"]) for one in card["pictures"]],
                         [(1, "", WORDS, "image/png", 120, 80), (2, OPTIONS[0]["label"], "Merged", "image/jpeg", 3, 2), (3, OPTIONS[1]["label"], "Not merged", "image/webp", 3, 2)])
        self.assertFalse(any("pictures" in option for option in card["options"]))
        for one, data in zip(card["pictures"], (files.png(120, 80, RED, b""), files.JPEG, files.WEBP), strict=True):
            status, headers, body = self.get(one["src"])
            with self.subTest(n=one["n"]):
                self.assertEqual((status, headers["content-type"], headers["x-content-type-options"], body), (200, one["type"], "nosniff", data))
                self.assertEqual((hashlib.sha256(body).hexdigest(), len(body)), (one["sha256"], one["bytes"]))
        self.assertEqual([self.get(path)[0] for path in (f"/api/pictures/{decision_id}/4", f"/api/pictures/{decision_id}/0", f"/api/pictures/{UNKNOWN}/1")], [404, 404, 404])

    def test_a_card_without_pictures_is_as_before(self):
        self.decision(PICK)
        record = self.hub.decisions.listed()[-1]
        card = next(card for card in json.loads(self.get("/api/match")[2])["cards"] if card["ref"] == record["id"])
        self.assertEqual(("pictures" in record, "pictures" in card, record["documents_sha256"]), (False, False, ""))

    def refused(self, reason: str, shown: list, per_option: list[list]) -> None:
        before = len(self.hub.decisions.listed()), sorted(os.listdir(self.store))
        result = self.ask_with(shown, per_option)
        self.assertTrue(result["isError"], result)
        self.assertRegex(result["content"][0]["text"], reason)
        self.assertEqual((len(self.hub.decisions.listed()), sorted(os.listdir(self.store))), before)

    def test_a_bad_picture_refuses_the_whole_card_with_the_reason(self):
        good = {"path": self.picture("good.png", files.png(4, 4, RED, b"")), "text": WORDS}
        outside = self.outside / "secret.png"
        outside.write_bytes(files.png(4, 4, BLUE, b""))
        (self.pages / "link.png").symlink_to(outside)
        (self.pages / "way").symlink_to(self.outside)
        (self.pages / "folder.png").mkdir()
        (self.pages / "circle.png").symlink_to("circle.png")
        os.link(outside, self.pages / "twin.png")
        os.mkfifo(self.pages / "pipe.png")
        drawing = self.picture("logo.png", b"<svg xmlns='http://www.w3.org/2000/svg'/>")
        for reason, raw in (
            ("no PNG, JPEG or WebP picture by its content", {"path": drawing, "text": WORDS}),
            ("needs a text that says what it shows", {**good, "text": "  "}),
            ("missing|text", {"path": good["path"]}),
            ("must be a file under", {"path": str(outside), "text": WORDS}),
            ("must be a file under", {"path": str(self.pages / "link.png"), "text": WORDS}),
            ("must be a file under", {"path": str(self.pages / "way" / "secret.png"), "text": WORDS}),
            ("must be a file under", {"path": f"{self.pages}/../outside/secret.png", "text": WORDS}),
            ("must be a file under", {"path": "good.png", "text": WORDS}),
            ("must be a file under|symbolic links", {"path": str(self.pages / "circle.png"), "text": WORDS}),
            ("has a second hard link: send a copy", {"path": str(self.pages / "twin.png"), "text": WORDS}),
            ("is not a regular file", {"path": str(self.pages / "folder.png"), "text": WORDS}),
            ("not a regular file", {"path": str(self.pages / "pipe.png"), "text": WORDS}),
            ("No such file", {"path": str(self.pages / "none.png"), "text": WORDS}),
            ("must be a file under", {"path": f"{self.pages}/\ud800.png", "text": WORDS}),
            ("must hold no invisible", {"path": f"{self.pages}/\0.png", "text": WORDS}),
            ("at most 300|300 characters", {**good, "text": "x" * 301}),
            ("an object with path and text", "good.png"),
        ):
            with self.subTest(raw=str(raw)[-80:]):
                self.refused(reason, [], [[good], [raw]])
                self.refused(reason, [raw], [[], []])

    def test_a_refused_file_leaves_no_descriptor_open(self):
        (self.pages / "folder.png").mkdir()
        os.mkfifo(self.pages / "pipe.png")
        names = [str(self.pages / name) for name in ("folder.png", "pipe.png")]
        opened = []
        real = sharedfiles.opened_below

        def noted(folder: Path, parts: tuple[str, ...]) -> int:
            opened.append(real(folder, parts))
            return opened[-1]

        with unittest.mock.patch.object(sharedfiles, "opened_below", noted):
            for name in names:
                with self.assertRaisesRegex(sharedfiles.ToolError, "is not a regular file"):
                    sharedfiles.shared_bytes(self.pages, name, "picture", 10)
                with self.assertRaises(OSError):
                    os.fstat(opened[-1])

    def test_a_folder_swapped_for_a_link_while_the_hub_looks_shows_nothing_from_outside(self):
        inner = self.pages / "shots"
        inner.mkdir()
        sent = {"path": self.picture("shots/sky.png", files.png(4, 4, RED, b"")), "text": WORDS}
        (self.outside / "sky.png").write_bytes(files.png(4, 4, BLUE, b""))
        looked = sharedfiles.parts_below

        def swapped(folder: Path, name: str) -> tuple[str, ...]:
            parts = looked(folder, name)
            inner.rename(self.pages / "moved")
            inner.symlink_to(self.outside)
            return parts

        with unittest.mock.patch.object(sharedfiles, "parts_below", swapped):
            self.refused("Not a directory|symbolic links", [sent], [[], []])

    def test_a_link_in_the_place_of_the_shared_folder_leads_nowhere(self):
        (self.outside / "page.html").write_text("<p>outside</p>", encoding="utf-8")
        self.pages.rename(self.outside / "moved")
        self.pages.symlink_to(self.outside)
        with self.assertRaisesRegex(sharedfiles.ToolError, "Not a directory|symbolic links"):
            sharedfiles.shared_bytes(self.pages, str(self.pages / "page.html"), "page", 100)

    def test_a_photo_that_names_two_sizes_is_refused(self):
        at = files.JPEG.index(b"\xff\xc0")
        head = files.JPEG[at : at + 2 + int.from_bytes(files.JPEG[at + 2 : at + 4], "big")]
        self.refused("two sizes", [{"path": self.picture("two.jpg", files.JPEG[:at] + head + files.JPEG[at:]), "text": WORDS}], [[], []])

    def test_each_limit_holds_at_its_value_and_refuses_above_it(self):
        def padded(size: int) -> bytes:
            head, tail = files.png(4, 4, RED, b"")[:-12], files.png(4, 4, RED, b"")[-12:]
            return head + files.chunk(b"fdAT", b"\0" * (size - len(head) - len(tail) - 12)) + tail

        full = {"path": self.picture("full.png", padded(pictures.BYTES_LIMIT)), "text": WORDS}
        over = {"path": self.picture("over.png", padded(pictures.BYTES_LIMIT + 1)), "text": WORDS}
        self.sent([full], [[], []])
        self.refused(f"has {pictures.BYTES_LIMIT + 1} bytes, the limit is {pictures.BYTES_LIMIT}", [over], [[], []])
        small = {"path": self.picture("small.png", files.png(4, 4, RED, b"")), "text": WORDS}
        self.sent([small] * 4, [[small] * 4, [small] * 4])
        self.refused("at most 12 pictures, this one has 13", [small] * 5, [[small] * 4, [small] * 4])
        wide = {"path": self.picture("wide.png", files.png(1, 1, RED, b"")[:16] + (50_001).to_bytes(4, "big") + (1000).to_bytes(4, "big") + files.png(1, 1, RED, b"")[24:]), "text": WORDS}
        self.refused("50001 x 1000 pixels", [wide], [[], []])

    def test_a_file_replaced_after_sending_changes_no_card_and_the_signed_answer_holds_every_digest(self):
        decision_id = self.three()
        self.picture("sky.png", files.png(120, 80, BLUE, b""))
        Path(self.pages / "a.jpg").unlink()
        shown = self.hub.decisions.get(decision_id)["pictures"]
        self.assertEqual(self.get(f"/api/pictures/{decision_id}/1")[2], files.png(120, 80, RED, b""))
        batch = [self.entry("decision", decision_id, PICK, "")]
        with unittest.mock.patch.object(batches, "UNDO", 0.2):
            self.assertEqual(self.approve(batch, self.signed(batch, self.pin()))[0], 202)
            self.settle(lambda: self.choice(decision_id) == PICK)
        digest = signing.documents_digest({f"picture:{one['n']}": {"option": one["option"], "text": one["text"], "sha256": hashlib.sha256(self.get(f"/api/pictures/{decision_id}/{one['n']}")[2]).hexdigest()} for one in shown})
        item = signing.choice_item("Skills", decision_id, QUESTION, PICK, digest)
        message = self.hub.messages.listed()[-1]
        self.assertIn(signing.item_hash(item), message["proof"]["payload"]["items"])
        waited = self.tool("decision_wait", {"id": decision_id, "timeout_seconds": 0})["structuredContent"]
        self.assertTrue(self.tool("operator_message", {"id": waited["message"], "text": waited["answer"], "to": "Skills"})["structuredContent"]["match"])
        for changed in ({"sha256": "0" * 64}, {"text": "Another"}, {"option": PICK}):
            with self.subTest(changed=changed):
                other = signing.documents_digest(signing.pictures_shown([{**shown[0], **changed}, *shown[1:]]))
                self.assertNotEqual(other, digest)

    def test_a_copy_that_changed_in_the_store_is_never_served(self):
        decision_id = self.three()
        (self.store / f"{decision_id}.decision-picture-1").write_bytes(files.png(120, 80, BLUE, b""))
        self.assertEqual(self.get(f"/api/pictures/{decision_id}/1")[0], 404)

    def test_the_pictures_leave_with_their_card_and_the_card_says_so(self):
        decision_id, waiting = self.three(), self.three()
        self.hub.decisions.decide(decision_id, {"status": "decided", "choice": PICK})
        self.aged(self.hub.decisions, decision_id, 29)
        self.swept()
        card = self.opened("decision", decision_id)
        self.assertEqual(([one["n"] for one in card["pictures"]], card["page"]), ([1, 2, 3], ""))
        self.aged(self.hub.decisions, decision_id, 31)
        self.assertEqual(self.swept()["files"], 3)
        card = self.opened("decision", decision_id)
        self.assertEqual((card["pictures"], card["page"], card["answer"]), ([], "gone", PICK))
        self.assertEqual((self.get(f"/api/pictures/{decision_id}/1")[0], self.get(f"/api/pictures/{waiting}/1")[0]), (404, 200))

    def test_documents_and_pictures_stand_on_one_card(self):
        documents = [{"path": "docs/requirements/9-x.md", "text": "# 9\n"}]
        shown = [{"path": self.picture("sky.png", files.png(4, 4, GREEN, b"")), "text": WORDS}]
        result = self.tool("decision_request", {"question": QUESTION, "options": OPTIONS, "agent": "Skills", "recommended": PICK, "documents": documents, "pictures": shown})
        decision_id = result["structuredContent"]["id"]
        self.assertEqual(self.get(f"/api/files/decision/{decision_id}?path=docs%2Frequirements%2F9-x.md&side=new")[0], 200)


if __name__ == "__main__":
    unittest.main()
