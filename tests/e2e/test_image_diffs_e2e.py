from __future__ import annotations

import base64
import hashlib
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import _image_files as pictures
import staged_diff
import test_match_release_card_e2e as released
from _picture_files import JPEG, png
from hub_e2e_browser import needs_chromium, shots
from kvb_orchestrator.signed import imageparts

OUT = shots("hub-336-shots")
PROGRAMS = HERE.parent / "fixtures" / "imagediff"
RUNS = '<script>parent.postMessage("ran", "*"); document.title = "ran";</script>'
BEFORE = {**{kind: data for kind, (data, _, _) in pictures.SHOWN.items()}, "png": png(320, 200, (200, 30, 30), b"")}
AFTER = {"png": png(320, 200, (30, 60, 200), b""), "jpg": JPEG[:-2] + b"\xff\xfe\x00\x03a\xff\xd9", "gif": pictures.GIF_MOVING, "webp": pictures.WEBP_MOVING, "bmp": pictures.BMP + b"\0", "ico": pictures.ICO + b"\0"}
BROKEN = b"\x89PNG\r\n\x1a\n" + b"\0" * 20
FONT = b"wOF2" + bytes(40)
IMAGES, VIEW = ((PROGRAMS / name).read_text(encoding="utf-8").replace("PAGE_PARTS;", "@HELPERS@@CARD@@STEPS@").replace("PICTURE_PATHS", "@PATHS@") for name in ("deck.js", "view.js"))


def side(data: bytes) -> dict:
    return {"oid": imageparts.blob_id(data, 40), "size": len(data), "data": base64.b64encode(data).decode("ascii")}


def opaque(path: str, data: bytes, status: str) -> dict:
    return {"path": path, "status": "B", "mode": "100644", "additions": 0, "deletions": 0, "patch": "", "note": staged_diff.binary_note(len(data), hashlib.sha256(data).hexdigest(), status)}


class ImageDeck(released.ReleaseDeck):
    def setUp(self):
        super().setUp()
        old, new = (pictures.svg(colour).replace(b"</svg>", f"{RUNS}</svg>".encode()) for colour in ("crimson", "teal"))
        patch = "@@ -1 +1 @@\n" + "\n".join(f"{sign}{data.decode().rstrip()}" for sign, data in (("-", old), ("+", new)))
        diff = [*(opaque(f"changed.{kind}", data, "M") for kind, data in AFTER.items()), {"path": "drawn.svg", "status": "M", "mode": "100644", "additions": 1, "deletions": 1, "patch": patch, "note": ""},
                opaque("broken.png", BROKEN, "A"), opaque("font.woff2", FONT, "M")]
        images = {**{f"changed.{kind}": {"old": side(BEFORE[kind]), "new": side(data)} for kind, data in AFTER.items()}, "drawn.svg": {"old": side(old), "new": side(new)}, "broken.png": {"old": None, "new": side(BROKEN)}}
        arguments = {**self.arguments("feat: new pictures", "", self.page("feature-images.html", "<!doctype html><title>p</title>")), "worktree": "/repo/.worktrees/feature/images", "branch": "feature/images", "agent": "Stage",
                     "diff": sorted(diff, key=lambda entry: entry["path"]), "files": {"drawn.svg": {"old": old.decode().rstrip("\n"), "new": new.decode().rstrip("\n")}}, "images": images}
        result = self.tool("review_request", arguments)
        self.assertFalse(result["isError"], result)
        self.commit = result["structuredContent"]["id"]


@needs_chromium
class TestImageDiffs(ImageDeck):
    def both_sides(self, path: str, before: dict, after: dict) -> None:
        kind = path.rpartition(".")[2]
        drawn = [60, 40] if kind == "svg" else [320, 200] if kind == "png" else list(pictures.SHOWN[kind][2])
        moving = kind in {"gif", "webp"}
        self.assertEqual((before["label"], after["label"], before["local"], after["local"]), ("Before", "After", True, True), path)
        self.assertEqual((before["drawn"], after["drawn"]), (drawn, [6, 4] if kind == "webp" else drawn), path)
        self.assertIn(f"{drawn[0]} × {drawn[1]} px", before["size"], path)
        self.assertEqual((before["unsigned"], after["unsigned"]), (kind != "svg", False), path)
        self.assertEqual((before["still"], after["still"]), (0, int(moving)), path)

    def test_every_format_shows_before_and_after_and_the_three_views_work_by_keyboard(self):
        sizes = ((390, 844), (1440, 900))
        paths = [*(f"changed.{kind}" for kind in AFTER), "drawn.svg"]
        view = released.probe(VIEW, commit="")
        steps = [step for width, height in sizes for step in (
            {"width": width, "height": height, "url": f"{self.base}?{width}-images#tasks/match", "shot": str(OUT / f"chromium-{width}-images.png"), "probe": released.probe(IMAGES, commit=f"review:{self.commit}", paths=json.dumps(paths))},
            {"width": width, "height": height, "keys": ["z", "Tab", "Enter"], "probe": view, "shot": str(OUT / f"chromium-{width}-swipe.png")},
            {"width": width, "height": height, "tabTo": ".image-slider", "keys": ["ArrowRight"] * 5, "probe": view},
            {"width": width, "height": height, "keys": ["Shift+Tab", "Enter"], "probe": view, "shot": str(OUT / f"chromium-{width}-overlay.png")},
        )]
        OUT.mkdir(parents=True, exist_ok=True)
        data = self.drive(steps, None, init=released.INIT)
        (OUT / "chromium-images.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for at, (width, _) in enumerate(sizes):
            found, swipe, moved, overlay = data["results"][4 * at:4 * at + 4]
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                for path in paths:
                    self.both_sides(path, *found["sides"][path])
                self.assertIn("broken", found["facts"]["broken.png"]["text"])
                self.assertIn(hashlib.sha256(FONT).hexdigest(), found["facts"]["font.woff2"]["text"])
                self.assertEqual([facts["images"] for facts in found["facts"].values()], [0, 0])
                self.assertEqual((found["scripts"], found["ran"], found["wide"]), ([False, 0], [], False), found)
                self.assertEqual((swipe["view"], swipe["pressed"], swipe["same"], swipe["slider"][:2]), ("swipe", ["false", "true", "false"], True, ["50", "50 percent"]), swipe)
                self.assertEqual((moved["slider"][0], moved["clip"], moved["card"]), ("55", ["inset(0px 45% 0px 0px)", "inset(0px 0px 0px 55%)"], f"review:{self.commit}"), moved)
                self.assertEqual((overlay["view"], overlay["shade"], overlay["same"]), ("overlay", "0.55", True), overlay)


if __name__ == "__main__":
    unittest.main()
