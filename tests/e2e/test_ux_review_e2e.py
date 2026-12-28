from __future__ import annotations

import json
import os
import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from kvb_orchestrator import github
from test_board_flow_e2e import SAMPLE

PROBES = HERE / "ux_review_probes.js"
LEAST = {"text": 4.5, "large": 3, "ring": 3, "target": 24}
DESK = (1366, 768)
PHONE = (390, 844)
LOW = (1366, 420)
THEMES = ("dark", "light")
BY_KEYBOARD = {"tabTo": "a, button, summary, input"}
KEYED = ("focus", "picked", "pinned", "prose", "demanded")
SKY_VIEWS = ("#tasks/operator", "#tasks/list", "#tasks/board", "#tasks/rasci", "#tasks/gantt", "#tasks/burn", "#tasks/graph", "#tasks/repos", "#rules/keys")
FILLED_VIEWS = ("#home", "#radio", "#rules/rules", "#tasks/operator")
TARGET_VIEWS = ("#home", "#tasks/operator", "#tasks/board")
FOCUS_VIEWS = ("#home", "#tasks/operator", "#tasks/board", "#tasks/burn", "#rules", "#rules/keys", "#rules/rules", "#radio", "#artifacts/tree")


def probe(name: str) -> str:
    """Args:
        name: a probe of ux_review_probes.js.

    Returns:
        The expression that runs it in the page, behind the kit's helpers.
    """
    return f"(async () => {{{base.HELPERS}{PROBES.read_text(encoding='utf-8')}return await uxReview({json.dumps(LEAST)}).{name}();}})()"


@unittest.skipUnless(shutil.which("chromium") or "CHROMIUM" in os.environ, "no Chromium")
class TestUxReview(base.OrchestratorE2ECase):
    def theme(self, name: str) -> None:
        hub = self.httpd.hub
        hub.settings.put({**hub.settings.get(), "theme": name}, hub.settings.get())

    def walked(self, steps: list[dict]) -> list:
        """Args:
            steps: the steps of cdp.mjs, without what they all share.

        Returns:
            What the probe of each step returned.
        """
        data = self.drive([{"wait": 0, "shot": None, **step} for step in steps], None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        return data["results"]

    def walk(self, name: str, views: tuple[str, ...], size: tuple[int, int], source: str) -> dict[str, dict]:
        """Args:
            name: what the run is called in its addresses.
            views: the screens to open, as hashes.
            size: the viewport, width and height.
            source: the probe each screen runs; one of KEYED starts with a control reached by Tab.

        Returns:
            Per screen what its probe returned.
        """
        width, height = size
        steps = [{"width": width, "height": height, "url": f"{self.base}?{name}-{index}{view}", "probe": probe(source), **(BY_KEYBOARD if source in KEYED else {})} for index, view in enumerate(views)]
        return dict(zip(views, self.walked(steps), strict=True))

    def sound(self, view: str, found: dict[str, object]) -> None:
        """Args:
            view: the hash of the screen; its own area holds something the probe measured, but a Home without pins holds none.
            found: what a probe saw there: whether the screen came up, how much it measured and what failed.
        """
        self.assertTrue(found["shown"], found)
        self.assertGreaterEqual(found["measured"], 1, found)
        if "inside" in found and view != "#home":
            self.assertGreaterEqual(found["inside"], 1, found)
        self.assertEqual(found["weak"], [], found)

    def test_text_keeps_its_contrast_on_every_sky(self):
        for theme in THEMES:
            self.theme(theme)
            for size in (DESK, PHONE):
                for view, found in self.walk(f"sky-{theme}-{size[0]}", SKY_VIEWS, size, "sky").items():
                    with self.subTest(theme=theme, width=size[0], view=view):
                        self.sound(view, found)

    def test_github_items_alone_lie_on_the_plate_too(self):
        (self.council / "rasci.json").write_text("{}", encoding="utf-8")
        (self.council / "queue.json").write_text(json.dumps({"seq": 3, "entries": []}), encoding="utf-8")
        folder = self.kept / github.GITHUB
        folder.mkdir(parents=True, exist_ok=True)
        (folder / github.GITHUB_FILE).write_text(json.dumps(SAMPLE), encoding="utf-8")
        for theme in THEMES:
            self.theme(theme)
            for view, found in self.walk(f"github-{theme}", ("#tasks/list", "#tasks/gantt"), DESK, "sky").items():
                with self.subTest(theme=theme, view=view):
                    self.sound(view, found)

    def test_filled_controls_keep_their_words_readable(self):
        for theme in THEMES:
            self.theme(theme)
            for view, found in self.walk(f"filled-{theme}", FILLED_VIEWS, DESK, "filled").items():
                with self.subTest(theme=theme, view=view):
                    self.sound(view, found)

    def test_held_push_to_talk_keeps_its_words_readable(self):
        for theme in THEMES:
            self.theme(theme)
            found = self.walk(f"held-{theme}", ("#radio",), DESK, "held")["#radio"]
            with self.subTest(theme=theme):
                self.sound("#radio", found)

    def test_banner_button_stays_readable_under_the_pointer(self):
        width, height = DESK
        for theme in THEMES:
            self.theme(theme)
            home = {"width": width, "height": height, "url": f"{self.base}?hover-{theme}#home", "probe": probe("spot")}
            [spot] = self.walked([home])
            [_, found] = self.walked([home, {"width": width, "height": height, "hover": spot, "probe": probe("hovered")}])
            with self.subTest(theme=theme):
                self.assertEqual(found, {"hovered": 1, "weak": []})

    def test_small_controls_keep_room_to_hit(self):
        for size in (DESK, PHONE):
            for view, found in self.walk(f"targets-{size[0]}", TARGET_VIEWS, size, "targets").items():
                with self.subTest(width=size[0], view=view):
                    self.sound(view, found)

    def test_page_dots_show_on_what_they_lie_on(self):
        for theme in THEMES:
            self.theme(theme)
            found = self.walk(f"dots-{theme}", ("#tasks/board",), LOW, "dots")["#tasks/board"]
            with self.subTest(theme=theme):
                self.assertGreaterEqual(found["dots"], 2, found)
                self.assertEqual(found["weak"], [], found)

    def test_focus_ring_shows_on_panel_banner_and_sky(self):
        for theme in THEMES:
            self.theme(theme)
            for size in (DESK, PHONE):
                for view, found in self.walk(f"focus-{theme}-{size[0]}", FOCUS_VIEWS, size, "focus").items():
                    with self.subTest(theme=theme, width=size[0], view=view):
                        self.sound(view, found)

    def test_pinned_tile_of_home_shows_its_ring_on_the_sky(self):
        for theme in THEMES:
            self.theme(theme)
            found = self.walk(f"pinned-{theme}", ("#home",), DESK, "pinned")["#home"]
            with self.subTest(theme=theme):
                self.assertEqual(found, {"shown": True, "measured": 2, "weak": []})

    def test_filled_button_of_the_phone_toolbar_shows_its_ring(self):
        for theme in THEMES:
            self.theme(theme)
            found = self.walk(f"picked-{theme}", ("#tasks/list",), PHONE, "picked")["#tasks/list"]
            with self.subTest(theme=theme):
                self.sound("#tasks/list", found)

    def test_focused_link_leaves_the_words_around_it(self):
        for kind, found in self.walk("prose", ("#home",), DESK, "prose")["#home"].items():
            with self.subTest(kind=kind):
                self.assertTrue(found["focused"] and found["ring"], found)
                self.assertGreaterEqual(found["lines"], 2, found)
                self.assertEqual(found["covered"], 0, found)

    def test_controls_on_demand_mark_their_focus(self):
        for theme in THEMES:
            self.theme(theme)
            found = self.walk(f"demanded-{theme}", ("#home",), DESK, "demanded")["#home"]
            with self.subTest(theme=theme):
                self.assertEqual(found, {"measured": 11, "banded": [], "weak": []})
