from __future__ import annotations

import hashlib
import json
import subprocess
import unittest

import staged_diff
from hub_support import HUB, REPO_ROOT
from test_hub_tab_flyout import DOM_STUB

TEMPLATES = HUB / "templates"
PROBE = (REPO_ROOT / "tests" / "fixtures" / "imagediff" / "page.js").read_text(encoding="utf-8")
REASONS = DOM_STUB + (REPO_ROOT / "tests" / "fixtures" / "imagediff" / "reasons.js").read_text(encoding="utf-8")
NEW, OLD, LIES = (hashlib.sha256(word).hexdigest() for word in (b"new", b"old", b"lies"))
OID = {"old": "a" * 40, "new": "b" * 40}
ROUTE = "/api/diffs/review/0123456789abcdef/images"


def entry(path: str, status: str, note: str) -> dict:
    return {"path": path, "status": status, "note": note}


FILES = {
    "changed": entry("logo.png", "B", staged_diff.binary_note(3, NEW, "M")),
    "added": entry("logo.png", "B", staged_diff.binary_note(3, NEW, "A")),
    "deleted": entry("logo.png", "B", staged_diff.binary_note(3, OLD, "D")),
    "drawing": entry("a.SVG", "M", ""),
    "masked": entry("a.svg", "M", "masked"),
    "text": entry("a.py", "M", ""),
    "strange": entry("logo.png", "B", "content withheld"),
}


def shown(side: str, sha256: str) -> dict:
    return {"oid": OID[side], "bytes": 3, "sha256": sha256, "type": "image/png", "width": 6, "height": 4, "moving": False}


SIDES = {
    "changed": {"old": shown("old", OLD), "new": shown("new", LIES)},
    "added": {"old": None, "new": shown("new", NEW)},
    "deleted": {"old": shown("old", LIES), "new": None},
    "drawing": {"old": shown("old", OLD), "new": shown("new", NEW)},
    "strange": {"old": {"oid": OID["old"], "bytes": 9, "reason": "too large"}, "new": shown("new", NEW)},
}


class TestImageDiffPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES), json.dumps({"files": FILES, "sides": SIDES})], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode:
            raise AssertionError(done.stderr[-4000:])
        cls.found = json.loads(done.stdout)

    def test_the_hub_is_asked_for_opaque_files_and_unmasked_drawings_alone(self):
        self.assertEqual({name for name, asks in self.found["asks"].items() if asks}, {"changed", "added", "deleted", "drawing", "strange"})

    def test_the_still_image_of_a_drawing_that_names_a_huge_size_stays_small(self):
        self.assertEqual(self.found["still"], [[6, 4], [1600, 1], [1, 1]])

    def test_the_signed_note_names_the_side_its_size_and_its_checksum(self):
        self.assertEqual(self.found["signed"], {"changed": {"side": "new", "bytes": 3, "sha256": NEW}, "added": {"side": "new", "bytes": 3, "sha256": NEW}, "deleted": {"side": "old", "bytes": 3, "sha256": OLD},
                                                "drawing": None, "masked": None, "text": None, "strange": None})

    def test_a_picture_is_held_against_the_signed_checksum_whatever_the_hub_says(self):
        checked = {name: {one["side"]: (one["picture"]["sha256"], one["covered"]) for one in sides if one["picture"]} for name, sides in self.found["drawn"].items()}
        self.assertEqual(checked, {"changed": {"old": (OLD, False), "new": (NEW, True)}, "added": {"new": (NEW, True)}, "deleted": {"old": (OLD, True)},
                                   "drawing": {"old": (OLD, True), "new": (NEW, True)}, "strange": {"new": (NEW, True)}})

    def test_each_side_names_its_label_its_route_and_why_it_is_not_shown(self):
        old, new = self.found["drawn"]["changed"]
        self.assertEqual((old["label"], new["label"], old["picture"]["src"], new["picture"]["src"], new["picture"]["text"]), ("Before", "After", f"{ROUTE}/{OID['old']}", f"{ROUTE}/{OID['new']}", "After: logo.png"))
        left = self.found["drawn"]["strange"][0]
        self.assertEqual((left["picture"], left["reason"], left["bytes"], left["oid"], left["sha256"]), (None, "too large", 9, OID["old"], ""))

    def test_only_two_pictures_can_lie_over_each_other(self):
        self.assertEqual(self.found["comparable"], {"changed": True, "added": False, "deleted": False, "drawing": True, "strange": False})

    def test_each_file_keeps_its_own_view_and_the_place_of_its_slider(self):
        self.assertEqual(self.found["views"], [{"view": "pair", "at": 50}, {"view": "swipe", "at": 50}, {"view": "swipe", "at": 70}, {"view": "pair", "at": 50}])

    def test_the_view_buttons_keep_the_keys_that_press_and_leave_them_and_give_the_deck_the_others(self):
        self.assertEqual(self.found["keys"], [True, True, True, False, False, False, False])

    def test_the_picture_key_opens_a_sent_picture_first_and_else_goes_to_the_views_of_a_changed_one(self):
        self.assertEqual(self.found["focus"], [True, False, True, ["view", "large"]])

    def test_the_list_is_asked_once_per_card_and_digest_and_again_after_a_failure(self):
        self.assertEqual(self.found["once"], [{"a.png": {}}, {"a.png": {}}, {"b.png": {}}, [ROUTE, ROUTE]])
        self.assertEqual(self.found["failed"], [None, None, {"c.png": {}}, 3])
        self.assertEqual(self.found["gone"], [{}, {}, [ROUTE.replace("review", "ask")]])

    def test_a_file_without_a_picture_says_why_only_when_its_name_promises_one_and_a_failed_list_claims_nothing(self):
        done = subprocess.run(["node", "-e", REASONS, str(TEMPLATES)], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr[-4000:])
        found = json.loads(done.stdout)
        unheld, unread = "Not shown: this card holds no picture of the file.", "Not shown: the hub did not hand over the list of pictures, so this card may hold one. Reload the page to ask again."
        self.assertEqual(found, {"empty": {"picture": [unheld], "font": [], "drawing": []}, "unasked": {"picture": [unheld], "font": [], "drawing": []},
                                 "failed": {"picture": [unread], "font": [], "drawing": [unread]}, "offline": {"picture": [unread], "font": [], "drawing": [unread]}})


if __name__ == "__main__":
    unittest.main()
