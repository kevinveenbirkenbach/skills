from __future__ import annotations

import json
import time
import unittest

import _probe_files as probe_files
import hub_e2e_kit as base
import queue_kit
from hub_case import HubCase
from hub_e2e_browser import needs_chromium, shots
from test_queue_profiles import BACKGROUND, named

SIZES = ((1920, 1080), (1366, 900), (900, 800), (390, 844))
WHOLE = 1366
PAGES = [
    ("Admission", ["band"]),
    ("Pause and swap", ["pause"]),
    ("Strategy", ["strategy", "order"]),
    ("Profiles", ["profiles", "priority"]),
    ("Priority ladder", ["ladder"]),
    ("Kinds and overrides", ["table", "overrides"]),
    ("Agent feedback", []),
    ("Advanced", []),
]
PROFILES = list(named(BACKGROUND).values())
LONG = "one more line " * 200


def drawn(profile: dict) -> tuple[str, str, str]:
    ring = profile["ring"]
    red, green, blue = bytes.fromhex(ring["colour"].removeprefix("#"))
    return profile["name"], f"rgb({red}, {green}, {blue})", f"{ring['width']}px"



def by_dot(found: dict, what: str) -> dict:
    return {page["dot"]: page[what] for page in found["pages"] if page[what]}


def ring_lines(found: dict) -> dict:
    seen = {ring["profile"]: ring["dashes"] for rings in by_dot(found, "rings").values() for ring in rings}
    return {profile["ring"]["style"]: seen[profile["name"]] for profile in PROFILES}


@needs_chromium
class TestQueueControlsPages(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        self.out = shots("hub-334-shots")
        self.out.mkdir(parents=True, exist_ok=True)
        learned = queue_kit.install(self, time.time()).parent / "learned.json"
        learned.write_text(json.dumps({**json.loads(learned.read_text(encoding="utf-8")), "priority_profiles": PROFILES}), encoding="utf-8")

    def check_rings(self, found: dict) -> None:
        rings = {dot: sorted((ring["profile"], ring["colour"], ring["width"]) for ring in seen) for dot, seen in by_dot(found, "rings").items()}
        self.assertEqual(rings, {"Profiles": sorted(map(drawn, PROFILES))})
        lines = ring_lines(found)
        self.assertEqual((set(lines), lines["solid"], len(set(lines.values()))), ({"solid", "dashed", "dotted"}, "none", 3), lines)

    def test_every_page_of_the_queue_controls_shows_its_group_and_no_section_of_it_scrolls_at_four_widths(self):
        source = probe_files.source("queue_controls_pages")
        probe = f"(async () => {{{base.HELPERS}return ({source})({json.dumps({'long': LONG})}, {{all, name, painted, queuePage, screenShown, text, until}});}})()"
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?{width}-pages#tasks/queue", "probe": probe, "shot": str(self.out / f"chromium-{width}-controls-pages.png")} for width, height in SIZES]
        for (width, _), found in zip(SIZES, self.drive(steps, None)["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual([(page["dot"], page["groups"]) for page in found["pages"]], PAGES)
                self.assertEqual(by_dot(found, "scrolling"), {})
                if width >= WHOLE:
                    self.assertEqual(by_dot(found, "around"), {})
                self.check_rings(found)
                self.assertEqual(found["control"], ["div.planted"])


if __name__ == "__main__":
    unittest.main()
